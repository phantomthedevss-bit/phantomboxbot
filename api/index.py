import os
import re
import json
import random
import string
import subprocess
import requests
from flask import Flask, request, jsonify
from urllib.parse import quote

app = Flask(__name__)

TOKEN = os.environ.get("BOT_TOKEN", "")
API = f"https://api.telegram.org/bot{TOKEN}" if TOKEN else ""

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

def send_photo_url(chat_id, photo_url, caption=""):
    return tg("sendPhoto", {"chat_id": chat_id, "photo": photo_url, "caption": caption})

def send_video_url(chat_id, video_url, caption=""):
    return tg("sendVideo", {"chat_id": chat_id, "video": video_url, "caption": caption, "supports_streaming": True})

def send_audio_url(chat_id, audio_url, caption=""):
    return tg("sendAudio", {"chat_id": chat_id, "audio": audio_url, "caption": caption})

def main_keyboard():
    return {
        "inline_keyboard": [
            [{"text": "⬇️ Download", "callback_data": "help_dl"}, {"text": "🧰 Tools", "callback_data": "help_tools"}],
            [{"text": "ℹ️ Help", "callback_data": "help_all"}]
        ]
    }

HELP_TEXT = """<b>🧰 Phantom Box - Utility Bot</b>

<b>Downloaders:</b>
/dl &lt;link&gt; - Download video from TikTok, IG, YT, FB, X, Reddit etc
/mp3 &lt;link&gt; - Audio only
<i>Just paste a link, no command needed</i>

<b>Tools:</b>
/qr &lt;text&gt; - Make QR code
/short &lt;link&gt; - Shorten link
/weather &lt;city&gt; - Weather
/calc 2+2*5 - Calculator
/pass 12 - Random password
/tts Hello - Text to voice

<b>Info:</b>
/id - Your ID
/info - Your profile info
/help - This menu
"""

# ---------- Tools ----------

def make_qr_url(text):
    return f"https://api.qrserver.com/v1/create-qr-code/?size=512x512&data={quote(text)}"

def short_link(url):
    try:
        r = requests.get(f"https://is.gd/create.php?format=simple&url={quote(url)}", timeout=10)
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
        return f"🌤 <b>{area}</b>\nTemp: {cur['temp_C']}°C\nFeels like: {cur['FeelsLikeC']}°C\n{cur['weatherDesc'][0]['value']}\nHumidity: {cur['humidity']}%\nWind: {cur['windspeedKmph']} km/h"
    except:
        return "Could not fetch weather. Try another city."

def safe_calc(expr):
    expr = expr.strip()
    if not re.match(r"^[0-9+\-*/().% ]+$", expr):
        return None
    try:
        result = eval(expr, {"__builtins__": {}})
        return str(result)
    except:
        return None

# ---------- Downloader - yt-dlp ----------

def get_media_info(page_url):
    try:
        out = subprocess.run(
            ["yt-dlp", "-j", "--no-playlist", "--no-warnings", "--socket-timeout", "10", page_url],
            capture_output=True, text=True, timeout=18
        )
        if out.returncode != 0 or not out.stdout.strip():
            return None
        data = json.loads(out.stdout)
        return data
    except Exception as e:
        print("yt-dlp error:", e)
        return None

def pick_best_video(data):
    if data.get("url") and data.get("ext") in ["mp4", "mov", "webm", "mkv", "jpg", "png", "webp"]:
        return data["url"], data.get("ext", "mp4"), data.get("title", "Video")

    formats = data.get("formats", [])
    candidates = []
    for f in formats:
        if f.get("vcodec") == "none":
            continue
        if f.get("ext") not in ["mp4", "webm"]:
            continue
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if size and size > 45 * 1024 * 1024:
            continue
        height = f.get("height") or 0
        candidates.append((height, f))

    if not candidates:
        return None, None, data.get("title", "Video")

    candidates.sort(key=lambda x: x[0])
    best = candidates[-1][1]
    for h, f in candidates:
        if h == 720:
            best = f
            break
    return best.get("url"), best.get("ext", "mp4"), data.get("title", "Video")

def pick_best_audio(data):
    if data.get("url") and data.get("acodec") != "none":
        return data["url"], data.get("title", "Audio")
    formats = data.get("formats", [])
    candidates = [f for f in formats if f.get("acodec") != "none" and f.get("vcodec") == "none" and f.get("url")]
    if not candidates:
        candidates = [f for f in formats if f.get("acodec") != "none" and f.get("url")]
    if not candidates:
        return None, data.get("title", "Audio")
    candidates.sort(key=lambda f: f.get("abr") or 0)
    return candidates[-1].get("url"), data.get("title", "Audio")

# ---------- Main handler ----------

def handle_message(msg):
    chat_id = msg["chat"]["id"]
    text = msg.get("text", "").strip()
    user = msg.get("from", {})
    first_name = user.get("first_name", "Bro")

    if not text:
        return

    if text.startswith("http") and not text.startswith("/"):
        text = f"/dl {text}"

    if text.startswith("/start"):
        send_message(chat_id, f"Welcome {first_name} 👋\n\nI be your Utility Box. Download from TikTok, IG, YouTube, FB, X, Reddit and more. Plus tools inside.\n\n{HELP_TEXT}", reply_markup=main_keyboard())
        return

    if text.startswith("/help"):
        send_message(chat_id, HELP_TEXT)
        return

    if text.startswith("/id"):
        send_message(chat_id, f"Your ID: <code>{user.get('id')}</code>\nChat ID: <code>{chat_id}</code>\nUsername: @{user.get('username', 'none')}")
        return

    if text.startswith("/info"):
        send_message(chat_id, f"<b>Your Info</b>\nName: {first_name} {user.get('last_name','')}\nUsername: @{user.get('username','none')}\nID: <code>{user.get('id')}</code>\nLanguage: {user.get('language_code','-')}")
        return

    if text.startswith("/qr"):
        q = text[3:].strip()
        if not q:
            send_message(chat_id, "Usage: /qr Hello World")
            return
        send_photo_url(chat_id, make_qr_url(q), f"QR for: {q}")
        return

    if text.startswith("/short"):
        link = text[6:].strip()
        if not link:
            send_message(chat_id, "Usage: /short https://example.com")
            return
        short = short_link(link)
        send_message(chat_id, f"Short link: {short}" if short else "Could not shorten that link.")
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
        send_message(chat_id, f"Result: <b>{res}</b>" if res else "Invalid calculation. Example: /calc 2+2*5")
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
        t = text[4:].strip()
        if not t:
            send_message(chat_id, "Usage: /tts Hello how are you")
            return
        tts_url = f"https://translate.google.com/translate_tts?ie=UTF-8&q={quote(t[:200])}&tl=en&client=tw-ob"
        send_audio_url(chat_id, tts_url, "Your voice note")
        return

    if text.startswith("/dl") or text.startswith("/mp3"):
        is_audio = text.startswith("/mp3")
        url = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
        if not url or not url.startswith("http"):
            send_message(chat_id, "Usage: /dl https://tiktok.com/...\nOr /mp3 https://youtube.com/...")
            return

        send_message(chat_id, "⏳ Downloading... give me small time, if the video too big e go fail for Vercel.")

        data = get_media_info(url)
        if not data:
            send_message(chat_id, "❌ Could not download. Make sure the link is public, not private/login only. Instagram/Facebook sometimes block. Try another link.")
            return

        title = data.get("title", "Download")[:80]

        if is_audio:
            audio_url, _ = pick_best_audio(data)
            if audio_url:
                send_audio_url(chat_id, audio_url, title)
            else:
                send_message(chat_id, "Could not get audio from that link.")
        else:
            if data.get("ext") in ["jpg", "png", "webp"] and data.get("url"):
                send_photo_url(chat_id, data["url"], title)
                return
            video_url, ext, _ = pick_best_video(data)
            if video_url:
                res = send_video_url(chat_id, video_url, title)
                if not res or not res.get("ok"):
                    send_message(chat_id, f"Video too big to send direct. Here is direct link:\n{video_url}")
            else:
                send_message(chat_id, "Could not find a video under 45MB to send. Try a shorter Reel/TikTok.")
        return

    send_message(chat_id, "I no understand that command. Send /help to see wetin I fit do.")

def handle_callback(query):
    chat_id = query["message"]["chat"]["id"]
    data = query.get("data", "")
    if data == "help_dl":
        send_message(chat_id, "Send /dl + link\nExample:\n/dl https://www.tiktok.com/@user/video/123\n\nOr just paste the link alone.")
    elif data == "help_tools":
        send_message(chat_id, "/qr hello\n/short https://google.com\n/weather Lagos\n/calc 5*5\n/pass 16\n/tts Hello bro")
    else:
        send_message(chat_id, HELP_TEXT)
    tg("answerCallbackQuery", {"callback_query_id": query["id"]})

@app.route("/", methods=["GET", "POST"])
@app.route("/api/index", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        return "Phantom Box is alive ✅", 200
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
