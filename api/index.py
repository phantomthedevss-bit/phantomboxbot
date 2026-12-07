import os
import re
import json
import random
import string
import subprocess
import base64
import requests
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

# ---------- Downloader ----------

def get_cookies_path():
    # If you set COOKIES_B64 in Vercel env (base64 of cookies.txt), we go use am for IG/FB
    b64 = os.environ.get("COOKIES_B64", "")
    raw = os.environ.get("COOKIES_TXT", "")
    if b64:
        try:
            data = base64.b64decode(b64)
            p = "/tmp/cookies.txt"
            with open(p, "wb") as f:
                f.write(data)
            return p
        except:
            pass
    if raw:
        p = "/tmp/cookies.txt"
        with open(p, "w") as f:
            f.write(raw)
        return p
    if os.path.exists("/tmp/cookies.txt"):
        return "/tmp/cookies.txt"
    return None

def get_media_info(page_url, flat=False):
    try:
        cmd = ["yt-dlp", "-j", "--no-warnings", "--socket-timeout", "10"]
        if flat:
            cmd += ["--flat-playlist"]
        else:
            cmd += ["--no-playlist"]
        cookies = get_cookies_path()
        if cookies:
            cmd += ["--cookies", cookies]
        cmd.append(page_url)
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if out.returncode != 0 or not out.stdout.strip():
            return None
        # For playlist flat, first line is playlist, need handle multiple lines
        lines = [l for l in out.stdout.strip().split("\n") if l.strip().startswith("{")]
        if not lines:
            return None
        if flat:
            return [json.loads(l) for l in lines[:6]]
        return json.loads(lines[0])
    except Exception as e:
        print("yt-dlp error:", e)
        return None

def pick_video_by_quality(data, quality="best"):
    if data.get("url") and data.get("ext") in ["mp4", "mov", "webm", "mkv"]:
        return data["url"], data.get("title", "Video")
    formats = data.get("formats", [])
    cands = []
    for f in formats:
        if f.get("vcodec") == "none":
            continue
        if f.get("ext") not in ["mp4", "webm"]:
            continue
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if size and size > 48 * 1024 * 1024:
            continue
        h = f.get("height") or 0
        cands.append((h, f))
    if not cands:
        return None, data.get("title", "Video")
    cands.sort(key=lambda x: x[0])
    if quality == "best":
        return cands[-1][1].get("url"), data.get("title", "Video")
    target = {"360": 360, "480": 480, "720": 720, "1080": 1080}.get(str(quality), 720)
    # closest to target
    best = min(cands, key=lambda x: abs(x[0] - target))
    return best[1].get("url"), data.get("title", "Video")

def pick_audio(data):
    if data.get("url") and data.get("acodec") != "none":
        return data["url"], data.get("title", "Audio")
    formats = data.get("formats", [])
    cands = [f for f in formats if f.get("acodec") != "none" and f.get("vcodec") == "none" and f.get("url")]
    if not cands:
        cands = [f for f in formats if f.get("acodec") != "none" and f.get("url")]
    if not cands:
        return None, data.get("title", "Audio")
    cands.sort(key=lambda f: f.get("abr") or 0)
    return cands[-1].get("url"), data.get("title", "Audio")

def do_download(chat_id, url, quality="best", is_audio=False, is_premium=False):
    db.inc("downloads")
    send_message(chat_id, "⏳ Downloading... If video too big, I go send direct link.")
    # Playlist detection
    if "playlist" in url or "list=" in url:
        items = get_media_info(url, flat=True)
        if items and isinstance(items, list) and len(items) > 1:
            txt = "<b>📋 Playlist found:</b>\n"
            for i, it in enumerate(items[:5], 1):
                txt += f"{i}. {it.get('title', 'Video')[:60]}\n/link: {it.get('url', '')}\n"
            txt += "\nSend single video link to download one, or /dl the playlist link again for first video."
            send_message(chat_id, txt)
            return
    data = get_media_info(url)
    if not data:
        send_message(chat_id, "❌ Could not download. Make sure link is public. For IG/FB private, need cookies. Set COOKIES_B64 in Vercel. Try another public link.")
        return
    title = (data.get("title", "Download") or "Download")[:80]
    if is_audio:
        au, _ = pick_audio(data)
        if au:
            send_audio_url(chat_id, au, title)
        else:
            send_message(chat_id, "Could not get audio.")
    else:
        if data.get("ext") in ["jpg", "png", "webp"] and data.get("url"):
            send_photo_url(chat_id, data["url"], title)
            return
        vu, _ = pick_video_by_quality(data, quality)
        if vu:
            res = send_video_url(chat_id, vu, title)
            if not res or not res.get("ok"):
                send_message(chat_id, f"Video too big for Telegram direct send (50MB limit). Here is direct link:\n{vu}")
        else:
            send_message(chat_id, "Could not find video under 48MB. Try shorter Reel/TikTok or /dl360 for lower quality.")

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
        # Quality picker if URL short enough to fit callback (64 bytes limit)
        if not is_audio and len(url) < 48:
            kb = {"inline_keyboard": [
                [{"text": "360p", "callback_data": f"q360|{url}"}, {"text": "720p", "callback_data": f"q720|{url}"}],
                [{"text": "1080p", "callback_data": f"q1080|{url}"}, {"text": "🎵 MP3", "callback_data": f"qaudio|{url}"}],
                [{"text": "⬇️ Best Quality", "callback_data": f"qbest|{url}"}]
            ]}
            send_message(chat_id, f"Choose quality for:\n{url[:60]}", reply_markup=kb)
            return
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
