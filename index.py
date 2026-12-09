import os
import re
import json
import random
import string
import subprocess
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

def try_cobalt(url):
    # Fallback: Cobalt API - works for TikTok, IG, YT, FB, X
    try:
        r = requests.post("https://api.cobalt.tools/api/json", json={"url": url}, headers={"Accept": "application/json", "Content-Type": "application/json"}, timeout=15)
        j = r.json()
        if j.get("url"):
            return j.get("url"), j.get("filename", "video")
        if j.get("status") == "redirect":
            return j.get("url"), "video"
    except Exception as e:
        print("cobalt error:", e)
    return None, None

def download_bytes_to_tmp(url, name):
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        if r.status_code == 200:
            path = f"/tmp/{name}"
            with open(path, "wb") as f:
                f.write(r.content)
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

def handle_tiktok(chat_id, url):
    """TikTok special: handles video, photo slideshow, and live photo via TikWM API"""
    try:
        # TikWM API understands TikTok photo / live photo, yt-dlp does not
        r = requests.get(f"https://tikwm.com/api/?url={quote(url)}", headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        j = r.json()
        if j.get("code") != 0 or not j.get("data"):
            return False
        data = j["data"]
        title = data.get("title", "TikTok")[:80]
        author = data.get("author", {}).get("nickname", "") if isinstance(data.get("author"), dict) else ""
        caption = f"<b>{title}</b>\nBy: {author}" if author else f"<b>{title}</b>"

        # 1. PHOTO SLIDESHOW / LIVE PHOTO - data.images exists
        images = data.get("images", [])
        if images and len(images) > 0:
            print(f"TikTok photo post, {len(images)} images")
            send_message(chat_id, f"🖼️ Photo post found ({len(images)} photos), downloading...")
            # TikWM returns images as list of URLs, for live photo each image may have video version in same list or as dict
            sent = 0
            for i, img in enumerate(images[:10]):
                # img can be string URL or dict with live_photo
                img_url = None
                live_url = None
                if isinstance(img, dict):
                    img_url = img.get("url") or img.get("image") or img.get("photo")
                    live_url = img.get("live_photo") or img.get("video") or img.get("mp4")
                else:
                    img_url = img
                # If live photo video exists, send video first
                if live_url:
                    # Live photo video is small .mov / .mp4
                    fpath = download_bytes_to_tmp(live_url, f"tiktok_live_{i}.mp4")
                    if fpath:
                        res = send_video_file(chat_id, fpath, caption if i == 0 else "")
                        try:
                            os.remove(fpath)
                        except:
                            pass
                        if res and res.get("ok"):
                            sent += 1
                            continue
                # Else send image
                if img_url:
                    # If img_url ends with .mp4 / .mov, it's actually live photo video
                    if img_url.endswith(".mp4") or img_url.endswith(".mov") or "live" in img_url.lower():
                        fpath = download_bytes_to_tmp(img_url, f"tiktok_live_{i}.mp4")
                        if fpath:
                            res = send_video_file(chat_id, fpath, caption if i == 0 else "")
                            try:
                                os.remove(fpath)
                            except:
                                pass
                            if res and res.get("ok"):
                                sent += 1
                                continue
                    fpath = download_bytes_to_tmp(img_url, f"tiktok_photo_{i}.jpg")
                    if fpath:
                        res = send_photo_file(chat_id, fpath, caption if i == 0 else "")
                        try:
                            os.remove(fpath)
                        except:
                            pass
                        if res and res.get("ok"):
                            sent += 1
            if sent > 0:
                # Also send music if exists
                if data.get("music"):
                    try:
                        m_url = data["music"]
                        if isinstance(m_url, dict):
                            m_url = m_url.get("play_url") or m_url.get("url")
                        if m_url and isinstance(m_url, str) and m_url.startswith("http"):
                            send_audio_url(chat_id, m_url, "TikTok Sound")
                    except:
                        pass
                return True
            return False

        # 2. VIDEO - normal TikTok video
        video_url = data.get("play") or data.get("wmplay") or data.get("hdplay")
        if video_url:
            print("TikTok video via TikWM")
            fpath = download_bytes_to_tmp(video_url, "tiktok_video.mp4")
            if fpath:
                res = send_video_file(chat_id, fpath, caption)
                try:
                    os.remove(fpath)
                except:
                    pass
                if res and res.get("ok"):
                    return True
            # Fallback to URL send
            res = send_video_url(chat_id, video_url, caption)
            if res and res.get("ok"):
                return True
            return True  # we tried, don't fallback to yt-dlp which will fail again
        return False
    except Exception as e:
        print("TikTok handler error:", e)
        return False

def download_with_ytdlp(url, quality="best", is_audio=False):
    """Download to /tmp and return (filepath, title, error)"""
    if yt_dlp is None:
        return None, None, "yt_dlp library not installed on Vercel"
    uid = uuid.uuid4().hex[:8]
    outtmpl = f"/tmp/{uid}.%(ext)s"
    if is_audio:
        fmt = "bestaudio/best"
    else:
        if quality == "360":
            fmt = "best[height<=360][ext=mp4]/best[height<=360]/best"
        elif quality == "480":
            fmt = "best[height<=480][ext=mp4]/best[height<=480]/best"
        elif quality == "720":
            fmt = "best[height<=720][ext=mp4]/best[height<=720]/best"
        elif quality == "1080":
            fmt = "best[height<=1080][ext=mp4]/best[height<=1080]/best"
        else:
            fmt = "best[ext=mp4]/best"
    ydl_opts = {
        "outtmpl": outtmpl,
        "format": fmt,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": 45*1024*1024,
        "socket_timeout": 20,
        "retries": 1,
        "merge_output_format": "mp4",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
    }
    cookies = get_cookies_path()
    if cookies:
        ydl_opts["cookiefile"] = cookies
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if not info:
                return None, None, "No info returned"
            title = info.get("title", "Video")[:80]
            # Find downloaded file
            # prepare_filename gives expected name
            try:
                fname = ydl.prepare_filename(info)
                if os.path.exists(fname):
                    return fname, title, None
            except:
                pass
            # Search /tmp for uid
            for f in os.listdir("/tmp"):
                if f.startswith(uid):
                    return f"/tmp/{f}", title, None
            # If info has entries (playlist), take first
            if "entries" in info and info["entries"]:
                first = info["entries"][0]
                fname = ydl.prepare_filename(first)
                if os.path.exists(fname):
                    return fname, first.get("title", title), None
            return None, title, "File not found after download - maybe too big or blocked"
    except Exception as e:
        err = str(e)
        print("yt-dlp download error:", err)
        # Fallback: try generic best (for photo posts from IG etc where no mp4)
        if "format" in err.lower() or "not available" in err.lower():
            try:
                print("Retrying with generic best format for photo post")
                ydl_opts2 = dict(ydl_opts)
                ydl_opts2["format"] = "best"
                with yt_dlp.YoutubeDL(ydl_opts2) as ydl2:
                    info2 = ydl2.extract_info(url, download=True)
                    title2 = info2.get("title", "Post")[:80]
                    try:
                        fname2 = ydl2.prepare_filename(info2)
                        if os.path.exists(fname2):
                            return fname2, title2, None
                    except:
                        pass
                    for f in os.listdir("/tmp"):
                        if f.startswith(uid):
                            return f"/tmp/{f}", title2, None
            except Exception as e2:
                print("generic retry failed:", e2)
        # Clean error for user
        if "Private" in err or "login" in err.lower():
            return None, None, "Private / login needed. Add COOKIES_B64 for IG/FB."
        if "Too large" in err or "File is larger" in err:
            return None, None, "File too big for Telegram (45MB limit). Try /dl360 for lower quality."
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
        send_message(chat_id, "⏳ Downloading TikTok... checking if na video, photo or live photo...")
        ok = handle_tiktok(chat_id, url)
        if ok:
            return
        # If TikWM fails, fall through to yt-dlp, but tell user
        send_message(chat_id, "TikTok API fail, trying yt-dlp backup...")
    else:
        send_message(chat_id, "⏳ Downloading... I dey download file now, give me small time (Vercel fit take 10-20s).")
    # Try yt-dlp file download first - most reliable
    fpath, title, err = download_with_ytdlp(url, quality=quality, is_audio=is_audio)
    if fpath and os.path.exists(fpath):
        if is_audio:
            res = send_audio_file(chat_id, fpath, title)
            if not res or not res.get("ok"):
                # Fallback: try send as document
                send_message(chat_id, f"Audio downloaded but Telegram reject am. File: {os.path.basename(fpath)}")
        else:
            res = send_video_file(chat_id, fpath, title)
            if not res or not res.get("ok"):
                # If file is image, try photo
                if fpath.lower().endswith((".jpg", ".png", ".webp", ".jpeg")):
                    with open(fpath, "rb") as ff:
                        files = {"photo": ff}
                        data = {"chat_id": chat_id, "caption": title}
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
            res = send_audio_url(chat_id, c_url, title or "Audio")
        else:
            res = send_video_url(chat_id, c_url, title or "Video")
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

    # Just link = download with picker
    if text.startswith("http") and not text.startswith("/"):
        text = f"/dl {text}"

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
        url = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
        if not url.startswith("http"):
            send_message(chat_id, f"Usage: /dl{q} https://...")
            return
        do_download(chat_id, url, quality=q, is_audio=False, is_premium=db.is_premium(uid))
        return

    if text.startswith("/dl") or text.startswith("/mp3"):
        is_audio = text.startswith("/mp3")
        url = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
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
