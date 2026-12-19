import os
import re
import json
import random
import string
import subprocess
import html
import shutil
import base64
import uuid
import requests
try:
    import yt_dlp
except:
    yt_dlp = None
from flask import Flask, request, jsonify
from urllib.parse import quote

app = Flask(__name__)

TOKEN = os.environ.get("BOT_TOKEN", "")
API = f"https://api.telegram.org/bot{TOKEN}" if TOKEN else ""
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or 0)
UPSTASH_URL = os.environ.get("UPSTASH_REDIS_REST_URL", "")
UPSTASH_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "")
WELCOME_PHOTO = "https://picsum.photos/800/400?random=phantombox"

# ---------- Simple DB (Upstash if set, else /tmp json) ----------

class DB:
    def __init__(self):
        self.file = "/tmp/phantom_db.json"
        self.data = {"users": {}, "stats": {"downloads": 0, "commands": 0, "songs": 0}, "banned": [], "premium": []}
        self.load()

    def load(self):
        # Try Upstash
        if UPSTASH_URL and UPSTASH_TOKEN:
            try:
                r = requests.get(f"{UPSTASH_URL}/get/phantom_db", headers={"Authorization": f"Bearer {UPSTASH_TOKEN}"}, timeout=5)
                j = r.json()
                val = j.get("result")
                if val:
                    self.data = json.loads(val)
                    return
            except:
                pass
        # Fallback file
        try:
            if os.path.exists(self.file):
                with open(self.file, "r") as f:
                    self.data = json.load(f)
        except:
            pass

    def save(self):
        if UPSTASH_URL and UPSTASH_TOKEN:
            try:
                requests.post(f"{UPSTASH_URL}/set/phantom_db", headers={"Authorization": f"Bearer {UPSTASH_TOKEN}", "Content-Type": "application/json"}, data=json.dumps(self.data), timeout=5)
                return
            except:
                pass
        try:
            with open(self.file, "w") as f:
                json.dump(self.data, f)
        except:
            pass

    def add_user(self, user):
        uid = str(user.get("id"))
        if uid not in self.data["users"]:
            self.data["users"][uid] = {"name": user.get("first_name", ""), "username": user.get("username", ""), "downloads": 0}
            self.save()
        else:
            self.data["users"][uid]["name"] = user.get("first_name", "")
            self.data["users"][uid]["username"] = user.get("username", "")

    def inc(self, key):
        self.data["stats"][key] = self.data["stats"].get(key, 0) + 1
        self.save()

    def is_banned(self, uid):
        return str(uid) in self.data.get("banned", [])

    def ban(self, uid):
        if str(uid) not in self.data["banned"]:
            self.data["banned"].append(str(uid))
            self.save()

    def unban(self, uid):
        if str(uid) in self.data["banned"]:
            self.data["banned"].remove(str(uid))
            self.save()

    def is_premium(self, uid):
        return str(uid) in self.data.get("premium", [])

    def add_premium(self, uid):
        if str(uid) not in self.data["premium"]:
            self.data["premium"].append(str(uid))
            self.save()

    def remove_premium(self, uid):
        if str(uid) in self.data["premium"]:
            self.data["premium"].remove(str(uid))
            self.save()

db = DB()

# ---------- Telegram helpers ----------

def tg(method, data=None, files=None):
    if not TOKEN:
        return None
    try:
        if files:
            return requests.post(f"{API}/{method}", data=data, files=files, timeout=30).json()
        return requests.post(f"{API}/{method}", json=data, timeout=30).json()
    except Exception as e:
        print("TG error:", e)
        return None

def send_message(chat_id, text, reply_markup=None):
    data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        data["reply_markup"] = reply_markup
    return tg("sendMessage", data)

def send_photo_url(chat_id, photo_url, caption="", reply_markup=None):
    data = {"chat_id": chat_id, "photo": photo_url, "caption": caption, "parse_mode": "HTML"}
    if reply_markup:
        data["reply_markup"] = reply_markup
    return tg("sendPhoto", data)

def send_video_url(chat_id, video_url, caption=""):
    return tg("sendVideo", {"chat_id": chat_id, "video": video_url, "caption": caption, "supports_streaming": True, "parse_mode": "HTML"})

def send_audio_url(chat_id, audio_url, caption=""):
    return tg("sendAudio", {"chat_id": chat_id, "audio": audio_url, "caption": caption, "parse_mode": "HTML"})

def send_sticker(chat_id, sticker_id):
    return tg("sendSticker", {"chat_id": chat_id, "sticker": sticker_id})

def main_keyboard():
    return {"inline_keyboard": [
        [{"text": "⬇️ Download", "callback_data": "menu_dl"}, {"text": "🎵 Music", "callback_data": "menu_music"}],
        [{"text": "🧰 Tools", "callback_data": "menu_tools"}, {"text": "ℹ️ Info", "callback_data": "menu_info"}],
        [{"text": "👑 Premium / Stats", "callback_data": "menu_premium"}]
    ]}

HELP_TEXT = """<b>🧰 PHANTOM BOX V2 - Full Bot</b>

<b>⬇️ Downloaders:</b>
/dl &lt;link&gt; - Download video + quality picker
/dl720 /dl360 /dl1080 &lt;link&gt; - Direct quality
/mp3 &lt;link&gt; - Audio only
/song &lt;name&gt; - Search song
/ig &lt;username&gt; - IG profile + DP
<i>Just paste any link, e go download am</i>

<b>🧰 Tools:</b>
/qr &lt;text&gt; - QR code
/short &lt;link&gt; [alias] - Shorten link
/weather &lt;city&gt; - Weather
/calc 2+2*5 - Calculator
/pass 16 - Password
/tts [lang] &lt;text&gt; - Voice, e.g /tts fr Hello
/translate [lang] &lt;text&gt; - Translate, e.g /translate fr Hello
/sticker - Reply to photo to make sticker
/toimg - Reply to sticker to make photo
/apk &lt;app&gt; - Search app

<b>ℹ️ Info:</b>
/start - Menu + welcome
/help - This menu
/id - Your ID
/info - Your profile
/stats - Bot stats

<b>👑 Admin:</b>
/broadcast, /ban, /unban, /premium, /unpremium, /users
"""

# ---------- Tools ----------

def make_qr_url(text):
    return f"https://api.qrserver.com/v1/create-qr-code/?size=512x512&data={quote(text)}"

def short_link(url, alias=None):
    # Try is.gd first, with custom alias if given
    try:
        if alias:
            r = requests.get(f"https://is.gd/create.php?format=simple&url={quote(url)}&shorturl={quote(alias)}", timeout=8)
        else:
            r = requests.get(f"https://is.gd/create.php?format=simple&url={quote(url)}", timeout=8)
        if r.status_code == 200 and r.text.startswith("http"):
            return r.text.strip()
    except:
        pass
    # Fallback tinyurl
    try:
        r = requests.get(f"https://tinyurl.com/api-create.php?url={quote(url)}", timeout=8)
        if r.status_code == 200 and r.text.startswith("http"):
            return r.text.strip()
    except:
        pass
    return None

def get_weather(city):
    try:
        r = requests.get(f"https://wttr.in/{quote(city)}?format=j1", timeout=10).json()
        cur = r["current_condition"][0]
        area = r["nearest_area"][0]["areaName"][0]["value"]
        return f"🌤 <b>{area}</b>\nTemp: {cur['temp_C']}°C | Feels: {cur['FeelsLikeC']}°C\n{cur['weatherDesc'][0]['value']}\nHumidity: {cur['humidity']}% | Wind: {cur['windspeedKmph']} km/h"
    except:
        return "Could not fetch weather. Try another city."

def safe_calc(expr):
    expr = expr.strip()
    if not re.match(r"^[0-9+\-*/().% ]+$", expr):
        return None
    try:
        return str(eval(expr, {"__builtins__": {}}))
    except:
        return None

def translate_text(text, target="en"):
    try:
        r = requests.get(f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={target}&dt=t&q={quote(text)}", timeout=10)
        j = r.json()
        out = "".join([x[0] for x in j[0]])
        detected = j[2] if len(j) > 2 else "auto"
        return out, detected
    except:
        return None, None

def get_song(query):
    try:
        r = requests.get("https://itunes.apple.com/search", params={"term": query, "media": "music", "limit": 1}, timeout=10).json()
        if r.get("results"):
            s = r["results"][0]
            return {"title": s.get("trackName"), "artist": s.get("artistName"), "album": s.get("collectionName"), "preview": s.get("previewUrl"), "art": s.get("artworkUrl100", "").replace("100x100", "600x600"), "link": s.get("trackViewUrl")}
    except:
        pass
    return None

def get_ig_info(username):
    username = username.strip().lstrip("@")
    # Try Instagram web profile info
    try:
        headers = {"User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest"}
        r = requests.get(f"https://www.instagram.com/api/v1/users/web_profile_info/?username={username}", headers=headers, timeout=10)
        if r.status_code == 200:
            j = r.json()
            u = j["data"]["user"]
            return {"username": u.get("username"), "full": u.get("full_name"), "bio": u.get("biography"), "followers": u.get("edge_followed_by", {}).get("count"), "following": u.get("edge_follow", {}).get("count"), "posts": u.get("edge_owner_to_timeline_media", {}).get("count"), "pic": u.get("profile_pic_url_hd") or u.get("profile_pic_url"), "private": u.get("is_private")}
    except Exception as e:
        print("IG error:", e)
    return None

# ---------- Downloader - FIXED for Vercel ----------

def get_cookies_path():
    b64 = os.environ.get("COOKIES_B64", "")
    raw = os.environ.get("COOKIES_TXT", "")
    if b64:
        try:
            data = base64.b64decode(b64)
            pth = "/tmp/cookies.txt"
            with open(pth, "wb") as f:
                f.write(data)
            return pth
        except:
            pass
    if raw:
        pth = "/tmp/cookies.txt"
        with open(pth, "w") as f:
            f.write(raw)
        return pth
    if os.path.exists("/tmp/cookies.txt"):
        return "/tmp/cookies.txt"
    return None


def esc(x):
    return html.escape(str(x or ""), quote=False)

def normalize_media_url(u):
    """TikWM sometimes returns a relative path like /video/media/play/...mp4"""
    if not u or not isinstance(u, str):
        return ""
    u = u.strip()
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return "https://www.tikwm.com" + u
    return u

def extract_first_url(text):
    m = re.search(r"https?://[^\s<>\"']+", text or "")
    if not m:
        return ""
    return m.group(0).rstrip(").,!?\"'")

def get_ffmpeg_location():
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None

def try_cobalt(url):
    # Last fallback only. Current Cobalt API: POST / with videoQuality max.
    try:
        r = requests.post(
            "https://api.cobalt.tools/",
            json={"url": url, "videoQuality": "max", "downloadMode": "auto"},
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            timeout=15,
        )
        j = r.json()
        print("cobalt status:", j.get("status"))
        if j.get("url"):
            return j.get("url"), j.get("filename", "video")
        if j.get("status") == "picker" and j.get("picker"):
            first = j["picker"][0]
            if first.get("url"):
                return first.get("url"), "video"
    except Exception as e:
        print("cobalt error:", e)
    return None, None

def download_bytes_to_tmp(url, name, max_mb=49):
    url = normalize_media_url(url)
    if not url.startswith("http"):
        print("download bytes: bad url", url)
        return None
    path = f"/tmp/{name}"
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
            "Referer": "https://www.tiktok.com/",
        }
        with requests.get(url, headers=headers, timeout=(10, 30), stream=True) as r:
            print("media download status:", r.status_code, r.headers.get("content-type"), r.headers.get("content-length"))
            if r.status_code != 200:
                return None
            ctype = (r.headers.get("content-type") or "").lower()
            if "text/html" in ctype or "application/json" in ctype:
                print("media download: got html/json, not media")
                return None
            total = 0
            with open(path, "wb") as f:
                for chunk in r.iter_content(chunk_size=262144):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_mb * 1024 * 1024:
                        print("media download: too big", total)
                        f.close()
                        try:
                            os.remove(path)
                        except Exception:
                            pass
                        return None
                    f.write(chunk)
            if total < 512:
                try:
                    os.remove(path)
                except Exception:
                    pass
                return None
            return path
    except Exception as e:
        print("download bytes error:", e)
        return None

def send_photo_file(chat_id, file_path, caption=""):
    try:
        with open(file_path, "rb") as f:
            files = {"photo": (os.path.basename(file_path), f, "image/jpeg")}
            data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
            r = requests.post(f"{API}/sendPhoto", data=data, files=files, timeout=30)
            return r.json()
    except Exception as e:
        print("sendPhoto file error:", e)
        return None

def send_document_file(chat_id, file_path, caption=""):
    try:
        with open(file_path, "rb") as f:
            files = {"document": (os.path.basename(file_path), f, "video/mp4")}
            data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
            r = requests.post(f"{API}/sendDocument", data=data, files=files, timeout=60)
            return r.json()
    except Exception as e:
        print("sendDocument file error:", e)
        return None

def handle_tiktok(chat_id, url, quality="best"):
    """TikTok video / photo / live photo. Pasted link and /dl always try HD first."""
    data = None
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
    # hd=1 is what makes TikWM return hdplay. POST form first, GET as backup.
    for attempt in ("post", "get"):
        try:
            if attempt == "post":
                r = requests.post("https://www.tikwm.com/api/", data={"url": url, "hd": "1"}, headers=headers, timeout=15)
            else:
                r = requests.get("https://www.tikwm.com/api/", params={"url": url, "hd": "1"}, headers=headers, timeout=15)
            j = r.json()
            print(f"tikwm {attempt} code:", j.get("code"), "msg:", j.get("msg"))
            if j.get("code") == 0 and j.get("data"):
                data = j["data"]
                break
        except Exception as e:
            print(f"tikwm {attempt} error:", e)
    if not data:
        return False
    title = esc((data.get("title") or "TikTok")[:80])
    author = ""
    if isinstance(data.get("author"), dict):
        author = esc(data["author"].get("nickname") or "")
    caption = f"<b>{title}</b>\nBy: {author}" if author else f"<b>{title}</b>"
    images = data.get("images") or []
    if images:
        print(f"TikTok photo post, {len(images)} images")
        send_message(chat_id, f"🖼️ Photo post found ({len(images)} photos), downloading...")
        sent = 0
        for i, img in enumerate(images[:10]):
            img_url = ""
            live_url = ""
            if isinstance(img, dict):
                img_url = img.get("url") or img.get("image") or img.get("photo") or ""
                live_url = img.get("live_photo") or img.get("video") or img.get("mp4") or ""
            else:
                img_url = img
            img_url = normalize_media_url(img_url)
            live_url = normalize_media_url(live_url)
            if live_url:
                fpath = download_bytes_to_tmp(live_url, f"tiktok_live_{i}.mp4")
                if fpath:
                    res = send_video_file(chat_id, fpath, caption if i == 0 else "")
                    try:
                        os.remove(fpath)
                    except Exception:
                        pass
                    if res and res.get("ok"):
                        sent += 1
                        continue
            if img_url:
                if img_url.split("?")[0].lower().endswith((".mp4", ".mov")):
                    fpath = download_bytes_to_tmp(img_url, f"tiktok_live_{i}.mp4")
                    if fpath:
                        res = send_video_file(chat_id, fpath, caption if i == 0 else "")
                        try:
                            os.remove(fpath)
                        except Exception:
                            pass
                        if res and res.get("ok"):
                            sent += 1
                            continue
                fpath = download_bytes_to_tmp(img_url, f"tiktok_photo_{i}.jpg")
                if fpath:
                    res = send_photo_file(chat_id, fpath, caption if i == 0 else "")
                    try:
                        os.remove(fpath)
                    except Exception:
                        pass
                    if res and res.get("ok"):
                        sent += 1
        if sent > 0:
            music = data.get("music")
            if isinstance(music, dict):
                music = music.get("play_url") or music.get("url")
            music = normalize_media_url(music) if isinstance(music, str) else ""
            if music.startswith("http"):
                try:
                    send_audio_url(chat_id, music, "TikTok Sound")
                except Exception:
                    pass
            return True
        return False
    want_hd = str(quality) not in ("360", "480")
    if want_hd:
        candidates = [
            (data.get("hdplay"), data.get("hd_size"), "HD"),
            (data.get("play"), data.get("size"), "SD"),
            (data.get("wmplay"), data.get("wm_size"), "SD with watermark"),
        ]
    else:
        candidates = [
            (data.get("play"), data.get("size"), "SD"),
            (data.get("hdplay"), data.get("hd_size"), "HD"),
            (data.get("wmplay"), data.get("wm_size"), "SD with watermark"),
        ]
    seen = set()
    for raw_url, raw_size, label in candidates:
        video_url = normalize_media_url(raw_url)
        if not video_url or video_url in seen:
            continue
        seen.add(video_url)
        try:
            vsize = int(raw_size or 0)
        except Exception:
            vsize = 0
        print(f"tiktok candidate {label} size={vsize}")
        if vsize > 49 * 1024 * 1024:
            print(f"tiktok {label} too big for Telegram bot upload, trying next quality")
            continue
        cap = caption + f"\nQuality: {label}"
        tried_url = False
        if 0 < vsize <= 19 * 1024 * 1024:
            tried_url = True
            res = send_video_url(chat_id, video_url, cap)
            print("sendVideo url result:", res)
            if res and res.get("ok"):
                return True
        fpath = download_bytes_to_tmp(video_url, "tiktok_video.mp4")
        if fpath:
            try:
                res = send_video_file(chat_id, fpath, cap)
                print("sendVideo file result:", res)
                if res and res.get("ok"):
                    return True
                res = send_document_file(chat_id, fpath, cap)
                print("sendDocument result:", res)
                if res and res.get("ok"):
                    return True
            finally:
                try:
                    os.remove(fpath)
                except Exception:
                    pass
        if not tried_url:
            res = send_video_url(chat_id, video_url, cap)
            print("sendVideo url fallback result:", res)
            if res and res.get("ok"):
                return True
    return False



def download_with_ytdlp(url, quality="best", is_audio=False):
    """Download highest quality that fits Telegram. Pasted link = best = up to 1080p class."""
    if yt_dlp is None:
        return None, None, "yt_dlp library not installed on Vercel"
    uid = uuid.uuid4().hex[:8]
    outtmpl = f"/tmp/{uid}.%(ext)s"
    ffmpeg = get_ffmpeg_location()
    cap = {"360": 360, "480": 480, "720": 720, "1080": 1080}.get(str(quality), 1080)
    if is_audio:
        fmt = "bestaudio[ext=m4a]/bestaudio/best"
        format_sort = ["abr", "asr"]
    elif ffmpeg:
        fmt = "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b[ext=mp4]/b"
        format_sort = [f"res:{cap}", "fps", "vcodec:h264", "acodec:aac", "br"]
    else:
        fmt = "b[ext=mp4]/b"
        format_sort = [f"res:{cap}", "fps", "vcodec:h264", "br"]
    ydl_opts = {
        "outtmpl": outtmpl,
        "format": fmt,
        "format_sort": format_sort,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": 45 * 1024 * 1024,
        "socket_timeout": 15,
        "retries": 2,
        "fragment_retries": 2,
        "concurrent_fragment_downloads": 4,
        "http_headers": {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"},
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }
    if ffmpeg:
        ydl_opts["ffmpeg_location"] = ffmpeg
        ydl_opts["merge_output_format"] = "mp4"
    cookies = get_cookies_path()
    if cookies:
        ydl_opts["cookiefile"] = cookies
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                return None, None, "No info returned"
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            title = (info.get("title") or "Video")[:80]
            if info.get("width") and info.get("height"):
                title += f"\nQuality: {info['width']}x{info['height']}"
            try:
                fname = ydl.prepare_filename(info)
                base = os.path.splitext(fname)[0]
                for cand in (fname, base + ".mp4", base + ".mkv", base + ".webm"):
                    if os.path.exists(cand) and os.path.getsize(cand) > 512:
                        return cand, title, None
            except Exception:
                pass
            found = []
            for f in os.listdir("/tmp"):
                if f.startswith(uid) and not f.endswith((".part", ".ytdl")):
                    found.append(f"/tmp/{f}")
            if found:
                found.sort(key=lambda p: os.path.getsize(p), reverse=True)
                return found[0], title, None
            return None, title, "File not found after download - maybe too big or blocked"
    except Exception as e:
        err = str(e)
        print("yt-dlp download error:", err)
        if "format" in err.lower() or "not available" in err.lower():
            try:
                print("Retrying with generic best format")
                ydl_opts2 = dict(ydl_opts)
                ydl_opts2["format"] = "b/best"
                with yt_dlp.YoutubeDL(ydl_opts2) as ydl2:
                    info2 = ydl2.extract_info(url, download=True)
                    if info2 and "entries" in info2 and info2["entries"]:
                        info2 = info2["entries"][0]
                    title2 = (info2.get("title") or "Post")[:80]
                    for f in os.listdir("/tmp"):
                        if f.startswith(uid) and not f.endswith((".part", ".ytdl")):
                            return f"/tmp/{f}", title2, None
            except Exception as e2:
                print("generic retry failed:", e2)
        if "Private" in err or "login" in err.lower():
            return None, None, "Private / login needed. Add COOKIES_B64 for IG/FB."
        if "Too large" in err or "larger" in err.lower() or "max-filesize" in err.lower():
            return None, None, "File too big for Telegram (45MB limit)."
        if "Unsupported URL" in err:
            return None, None, "Unsupported URL. Try TikTok / IG Reel / YouTube link."
        return None, None, err[:200]


def send_video_file(chat_id, file_path, caption=""):
    try:
        size = os.path.getsize(file_path)
        print(f"Uploading video {file_path} size {size}")
        with open(file_path, "rb") as f:
            files = {"video": (os.path.basename(file_path), f, "video/mp4")}
            data = {"chat_id": chat_id, "caption": caption, "supports_streaming": "true", "parse_mode": "HTML"}
            r = requests.post(f"{API}/sendVideo", data=data, files=files, timeout=60)
            print("sendVideo status:", r.status_code)
            return r.json()
    except Exception as e:
        print("sendVideo file error:", e)
        return None

def send_audio_file(chat_id, file_path, caption=""):
    try:
        with open(file_path, "rb") as f:
            files = {"audio": (os.path.basename(file_path), f)}
            data = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
            r = requests.post(f"{API}/sendAudio", data=data, files=files, timeout=60)
            return r.json()
    except Exception as e:
        print("sendAudio file error:", e)
        return None

def do_download(chat_id, url, quality="best", is_audio=False, is_premium=False):
    db.inc("downloads")
    # TikTok special first - handles video, photo, live photo
    if "tiktok.com" in url or "vm.tiktok.com" in url or "vt.tiktok.com" in url:
        send_message(chat_id, "⏳ Downloading TikTok in high quality...")
        ok = handle_tiktok(chat_id, url, quality=quality)
        if ok:
            return
        # If TikWM fails, fall through to yt-dlp, but tell user
        send_message(chat_id, "TikTok API fail, trying yt-dlp backup...")
    else:
        send_message(chat_id, "⏳ Downloading in high quality... give me small time.")
    # Try yt-dlp file download first - most reliable
    fpath, title, err = download_with_ytdlp(url, quality=quality, is_audio=is_audio)
    if not fpath and not is_audio and str(quality) == "best" and err and "too big" in err.lower():
        send_message(chat_id, "High quality file too big for Telegram, trying 720p...")
        fpath, title, err = download_with_ytdlp(url, quality="720", is_audio=False)
    if not fpath and not is_audio and err and "too big" in err.lower():
        send_message(chat_id, "Still too big, trying 480p...")
        fpath, title, err = download_with_ytdlp(url, quality="480", is_audio=False)
    if fpath and os.path.exists(fpath):
        if is_audio:
            res = send_audio_file(chat_id, fpath, esc(title))
            if not res or not res.get("ok"):
                # Fallback: try send as document
                send_message(chat_id, f"Audio downloaded but Telegram reject am. File: {os.path.basename(fpath)}")
        else:
            res = send_video_file(chat_id, fpath, esc(title))
            if not res or not res.get("ok"):
                # If file is image, try photo
                if fpath.lower().endswith((".jpg", ".png", ".webp", ".jpeg")):
                    with open(fpath, "rb") as ff:
                        files = {"photo": ff}
                        data = {"chat_id": chat_id, "caption": esc(title)}
                        requests.post(f"{API}/sendPhoto", data=data, files=files, timeout=30)
                else:
                    send_message(chat_id, f"Downloaded but Telegram could not send video. Error: {res.get('description') if res else 'unknown'} - Try /dl360 for smaller file.")
        # Cleanup
        try:
            os.remove(fpath)
        except:
            pass
        return
    # yt-dlp failed, try Cobalt direct URL
    print(f"yt-dlp failed, trying cobalt. Err: {err}")
    c_url, c_name = try_cobalt(url)
    if c_url:
        send_message(chat_id, "yt-dlp fail, trying Cobalt backup...")
        if is_audio:
            res = send_audio_url(chat_id, c_url, esc(title or "Audio"))
        else:
            res = send_video_url(chat_id, c_url, esc(title or "Video"))
        if res and res.get("ok"):
            return
        send_message(chat_id, f"Cobalt link (open to download):\n{c_url}")
        return
    # Both failed
    send_message(chat_id, f"❌ Could not download.\nReason: {err or 'Unknown'}\n\nTry:\n1. Make sure link is public\n2. Try TikTok / YouTube Short / IG Reel (not private)\n3. For IG/FB, add COOKIES_B64 in Vercel\n4. Try /dl360 for smaller file\n5. Check Vercel Logs for 'yt-dlp download error'")

# ---------- Handlers ----------

def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user = msg.get("from", {})
    uid = user.get("id")
    text = msg.get("text", "").strip() if msg.get("text") else ""
    caption = msg.get("caption", "").strip() if msg.get("caption") else ""

    # Save user
    if uid:
        db.add_user(user)
        if db.is_banned(uid):
            send_message(chat_id, "You are banned from this bot. Contact admin.")
            return
    db.inc("commands")

    # Photo -> sticker
    if "photo" in msg and (caption == "/sticker" or text == "/sticker"):
        photo = msg["photo"][-1]
        fid = photo.get("file_id")
        res = send_sticker(chat_id, fid)
        if not res or not res.get("ok"):
            send_message(chat_id, "Could not convert to sticker. Try photo wey be PNG with transparent background, or use /sticker with smaller photo.")
        return
    if "photo" in msg and caption.startswith("/sticker"):
        photo = msg["photo"][-1]
        send_sticker(chat_id, photo.get("file_id"))
        return

    # Sticker -> photo
    if "sticker" in msg and (caption == "/toimg" or text == "/toimg"):
        sid = msg["sticker"].get("file_id")
        send_photo_url(chat_id, sid, "Converted to photo")
        return
    if "sticker" in msg and text.startswith("/toimg"):
        sid = msg["sticker"].get("file_id")
        # Telegram can send sticker file_id as photo via sendPhoto with photo=file_id
        r = tg("sendPhoto", {"chat_id": chat_id, "photo": sid, "caption": "Converted to photo"})
        if not r or not r.get("ok"):
            send_message(chat_id, "Could not convert sticker to photo.")
        return

    if not text:
        # If user send photo without command, hint
        if "photo" in msg:
            send_message(chat_id, "Send photo with caption /sticker to make sticker.")
        return

    # Pasted link = always high quality download. Also handles share text around the link.
    if not text.startswith("/"):
        pasted_url = extract_first_url(text)
        if pasted_url:
            text = f"/dl {pasted_url}"

    # /start
    if text.startswith("/start"):
        send_photo_url(chat_id, WELCOME_PHOTO, f"Welcome {user.get('first_name','Bro')} 👋\n\n<b>PHANTOM BOX V2 - Full Bot</b>\nDownload from TikTok, IG, YouTube, FB, X, Reddit, Spotify + tools + admin.\n\nSend /help to see all commands.", reply_markup=main_keyboard())
        return

    if text.startswith("/help") or text.startswith("/menu"):
        send_message(chat_id, HELP_TEXT, reply_markup=main_keyboard())
        return

    if text.startswith("/id"):
        send_message(chat_id, f"Your ID: <code>{uid}</code>\nChat ID: <code>{chat_id}</code>\nUsername: @{user.get('username','none')}\nPremium: {'Yes 👑' if db.is_premium(uid) else 'No'}")
        return

    if text.startswith("/info"):
        send_message(chat_id, f"<b>Your Info</b>\nName: {user.get('first_name','')} {user.get('last_name','')}\nUsername: @{user.get('username','none')}\nID: <code>{uid}</code>\nLang: {user.get('language_code','-')}\nPremium: {'Yes 👑' if db.is_premium(uid) else 'No'}")
        return

    if text.startswith("/stats"):
        s = db.data["stats"]
        total_users = len(db.data["users"])
        txt = f"<b>📊 Bot Stats</b>\nUsers: {total_users}\nDownloads: {s.get('downloads',0)}\nCommands: {s.get('commands',0)}\nSongs: {s.get('songs',0)}\nPremium users: {len(db.data.get('premium',[]))}\nYour premium: {'Yes 👑' if db.is_premium(uid) else 'No'}"
        if uid == ADMIN_ID:
            txt += f"\n\nAdmin ID: {ADMIN_ID}\nBanned: {len(db.data.get('banned',[]))}"
        send_message(chat_id, txt)
        return

    # Admin cmds
    if text.startswith("/broadcast"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        btext = text[10:].strip()
        if not btext:
            send_message(chat_id, "Usage: /broadcast Hello everyone")
            return
        count = 0
        for u in list(db.data["users"].keys())[:100]:
            r = send_message(int(u), f"<b>📢 Broadcast:</b>\n{btext}")
            if r and r.get("ok"):
                count += 1
        send_message(chat_id, f"Broadcast sent to {count} users.")
        return

    if text.startswith("/ban"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Usage: /ban 123456789")
            return
        db.ban(parts[1])
        send_message(chat_id, f"Banned {parts[1]}")
        return

    if text.startswith("/unban"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Usage: /unban 123456789")
            return
        db.unban(parts[1])
        send_message(chat_id, f"Unbanned {parts[1]}")
        return

    if text.startswith("/premium"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Usage: /premium 123456789")
            return
        db.add_premium(parts[1])
        send_message(chat_id, f"Premium added for {parts[1]}")
        return

    if text.startswith("/unpremium"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Usage: /unpremium 123456789")
            return
        db.remove_premium(parts[1])
        send_message(chat_id, f"Premium removed for {parts[1]}")
        return

    if text.startswith("/users"):
        if uid != ADMIN_ID:
            send_message(chat_id, "Admin only.")
            return
        txt = f"Total users: {len(db.data['users'])}\n"
        for k, v in list(db.data["users"].items())[:20]:
            txt += f"{k} - {v.get('name')} @{v.get('username')}\n"
        send_message(chat_id, txt)
        return

    if text.startswith("/qr"):
        q = text[3:].strip()
        if not q:
            send_message(chat_id, "Usage: /qr Hello World")
            return
        send_photo_url(chat_id, make_qr_url(q), f"QR for: {q}")
        return

    if text.startswith("/short"):
        parts = text.split()
        if len(parts) < 2:
            send_message(chat_id, "Usage: /short https://example.com [customname]\nExample: /short https://google.com mylink")
            return
        link = parts[1]
        alias = parts[2] if len(parts) > 2 else None
        short = short_link(link, alias)
        send_message(chat_id, f"Short link: {short}" if short else "Could not shorten. Try again or change alias (alias must be unique).")
        return

    if text.startswith("/weather"):
        city = text[8:].strip()
        if not city:
            send_message(chat_id, "Usage: /weather Lagos")
            return
        send_message(chat_id, get_weather(city))
        return

    if text.startswith("/calc"):
        expr = text[5:].strip()
        res = safe_calc(expr)
        send_message(chat_id, f"Result: <b>{res}</b>" if res else "Invalid. Example: /calc 2+2*5")
        return

    if text.startswith("/pass"):
        try:
            length = int(text[5:].strip() or 12)
            length = max(6, min(32, length))
        except:
            length = 12
        chars = string.ascii_letters + string.digits + "!@#$%"
        pwd = "".join(random.choice(chars) for _ in range(length))
        send_message(chat_id, f"Your password:\n<code>{pwd}</code>")
        return

    if text.startswith("/tts"):
        rest = text[4:].strip()
        if not rest:
            send_message(chat_id, "Usage: /tts [lang] Hello\nExamples:\n/tts Hello bro\n/tts fr Bonjour\n/tts yo Bawo ni\nLangs: en, fr, es, yo, ha, ig, de, pt, ar")
            return
        # Parse lang if first word is 2-3 letters and second part exists
        parts = rest.split(maxsplit=1)
        langs = ["en","fr","es","de","pt","ar","yo","ha","ig","it","nl","ru","zh","ja","ko","hi"]
        lang = "en"
        ttext = rest
        if len(parts) == 2 and parts[0].lower() in langs:
            lang = parts[0].lower()
            ttext = parts[1]
        # Split into 200 char chunks, max 3 chunks (600 chars)
        chunks = [ttext[i:i+200] for i in range(0, len(ttext), 200)][:3]
        for ch in chunks:
            tts_url = f"https://translate.google.com/translate_tts?ie=UTF-8&q={quote(ch)}&tl={lang}&client=tw-ob"
            send_audio_url(chat_id, tts_url, f"TTS ({lang})")
        if len(ttext) > 600:
            send_message(chat_id, "Text too long, I send first 600 chars only.")
        return

    if text.startswith("/translate"):
        rest = text[10:].strip()
        if not rest:
            send_message(chat_id, "Usage: /translate [lang] Hello\nExample: /translate fr Hello bro\nLangs: en, fr, es, yo, ha, ig, de, pt, ar")
            return
        parts = rest.split(maxsplit=1)
        langs = ["en","fr","es","de","pt","ar","yo","ha","ig","it","nl","ru","zh","ja","ko","hi"]
        target = "en"
        ttext = rest
        if len(parts) == 2 and parts[0].lower() in langs:
            target = parts[0].lower()
            ttext = parts[1]
        out, detected = translate_text(ttext, target)
        if out:
            send_message(chat_id, f"Translated ({detected} → {target}):\n<b>{out}</b>")
        else:
            send_message(chat_id, "Could not translate. Try again.")
        return

    if text.startswith("/song"):
        q = text[5:].strip()
        if not q:
            send_message(chat_id, "Usage: /song Asake Lonely At The Top")
            return
        db.inc("songs")
        send_message(chat_id, "🎵 Searching song...")
        s = get_song(q)
        if not s:
            send_message(chat_id, "Song not found. Try another name.")
            return
        caption = f"<b>{s['title']}</b>\nArtist: {s['artist']}\nAlbum: {s['album']}\n<a href=\"{s['link']}\">Apple Music</a>"
        if s.get("art"):
            send_photo_url(chat_id, s["art"], caption)
        else:
            send_message(chat_id, caption)
        if s.get("preview"):
            send_audio_url(chat_id, s["preview"], f"{s['title']} - Preview (30s)")
        # Try full download via YouTube search
        send_message(chat_id, f"To download full song, send:\n/dl ytsearch:{q} {s['artist']}")
        return

    if text.startswith("/ig"):
        uname = text[3:].strip()
        if not uname:
            send_message(chat_id, "Usage: /ig username\nExample: /ig davido")
            return
        info = get_ig_info(uname)
        if not info:
            send_message(chat_id, f"Could not fetch IG for @{uname}. E fit be private or IG block. Try link:\nhttps://instagram.com/{uname}")
            return
        cap = f"<b>@{info['username']}</b>\nName: {info.get('full')}\nFollowers: {info.get('followers')}\nFollowing: {info.get('following')}\nPosts: {info.get('posts')}\nPrivate: {'Yes' if info.get('private') else 'No'}\nBio: {info.get('bio','')[:200]}"
        if info.get("pic"):
            send_photo_url(chat_id, info["pic"], cap)
        else:
            send_message(chat_id, cap)
        return

    if text.startswith("/apk"):
        q = text[4:].strip()
        if not q:
            send_message(chat_id, "Usage: /apk whatsapp\nExample: /apk spotify")
            return
        send_message(chat_id, f"📱 Search <b>{q}</b>:\n\nAPKPure: https://apkpure.com/search?q={quote(q)}\nAPKMirror: https://www.apkmirror.com/?post_type=app_release&searchtype=apk&s={quote(q)}\nGoogle Play: https://play.google.com/store/search?q={quote(q)}&c=apps\n\nOpen APKPure link to download APK. For safety, only download from trusted sources.")
        return

    if text.startswith("/sticker"):
        send_message(chat_id, "To make sticker: Send photo with caption /sticker, or reply to a photo with /sticker")
        return

    if text.startswith("/toimg"):
        send_message(chat_id, "To convert sticker to photo: Reply to a sticker with /toimg")
        return

    # Download commands with quality
    if text.startswith("/dl720") or text.startswith("/dl360") or text.startswith("/dl1080") or text.startswith("/dl480"):
        q = re.findall(r"\d+", text.split()[0])[0]
        rest = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
        url = extract_first_url(rest) or rest
        if not url.startswith("http"):
            send_message(chat_id, f"Usage: /dl{q} https://...")
            return
        do_download(chat_id, url, quality=q, is_audio=False, is_premium=db.is_premium(uid))
        return

    if text.startswith("/dl") or text.startswith("/mp3"):
        is_audio = text.startswith("/mp3")
        rest = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
        url = extract_first_url(rest) or rest
        if not url or not url.startswith("http"):
            send_message(chat_id, "Usage: /dl https://tiktok.com/...\nOr /mp3 https://youtube.com/...")
            return
        # FIXED: No callback picker - direct download, callback was breaking for long URLs (64 byte limit)
        # Use /dl720, /dl360, /dl1080 for quality, /dl for best
        do_download(chat_id, url, quality="best", is_audio=is_audio, is_premium=db.is_premium(uid))
        return

    send_message(chat_id, "I no understand. Send /help to see all commands.")

def handle_callback(query):
    chat_id = query["message"]["chat"]["id"]
    user = query.get("from", {})
    data = query.get("data", "")
    # Answer callback to remove loading
    tg("answerCallbackQuery", {"callback_query_id": query["id"]})

    if data == "menu_dl":
        send_message(chat_id, "<b>⬇️ Download Menu</b>\n/dl + link\n/dl720 /dl360 /dl1080 + link\n/mp3 + link\n/song + name\n/ig + username\n\nJust paste any link.")
        return
    if data == "menu_music":
        send_message(chat_id, "<b>🎵 Music</b>\n/song Asake Lonely\n/mp3 https://youtube.com/...\n/tts [lang] text for voice")
        return
    if data == "menu_tools":
        send_message(chat_id, "<b>🧰 Tools</b>\n/qr hello\n/short https://google.com mylink\n/weather Lagos\n/calc 5*5\n/pass 16\n/tts fr Bonjour\n/translate fr Hello\n/sticker / /toimg / /apk app")
        return
    if data == "menu_info":
        send_message(chat_id, HELP_TEXT)
        return
    if data == "menu_premium":
        send_message(chat_id, f"<b>👑 Premium / Stats</b>\nYour premium: {'Yes 👑' if db.is_premium(user.get('id')) else 'No'}\nSend /stats to see bot stats.\nContact admin for premium.")
        return

    # Quality picker: q720|url, q360|url, q1080|url, qaudio|url, qbest|url
    if data.startswith("q"):
        parts = data.split("|", 1)
        if len(parts) == 2:
            qpart, url = parts
            if qpart == "qaudio":
                do_download(chat_id, url, quality="best", is_audio=True)
            elif qpart == "qbest":
                do_download(chat_id, url, quality="best", is_audio=False)
            else:
                q = qpart[1:]  # 720, 360 etc
                do_download(chat_id, url, quality=q, is_audio=False)
            return

@app.route("/", methods=["GET", "POST"])
@app.route("/api/index", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        return "Phantom Box V2 is alive ✅", 200
    update = request.get_json(silent=True) or {}
    try:
        if "message" in update:
            handle_message(update["message"])
        elif "callback_query" in update:
            handle_callback(update["callback_query"])
    except Exception as e:
        print("Handler error:", e)
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(debug=True)
