# Phantom Box V5 - Max Quality

**Version: V5**

Full Telegram Utility + Media Downloader Bot for Vercel + Webhook.

## What's New in V5
- Pasted link / `/dl`: max quality, no 1080 cap. Highest res, then fps, then bitrate. Codec only breaks ties.
- TikTok: chooses the bigger file between `hdplay` and `play` (same duration = higher bitrate), always uploads the file itself, no send-by-URL.
- TikTok photo and live photo posts still work.
- Bot probes real width, height and duration and passes them to Telegram. Caption shows dimensions and MB, for example `1080x1920 - 9.4MB`.
- If max quality is too big for Telegram: steps down 1080, then 720, then 480.
- `/file <link>`: sends original file as document, bypassing Telegram video preview compression.
- `/version`: shows **Phantom Box V5** inside the bot, so you can confirm the new code don deploy.
- Tools: `/song`, `/ig`, `/apk`, `/sticker`, `/toimg`, `/translate`, `/tts`, `/qr`, `/short`, `/weather`, `/calc`, `/pass`
- Admin + DB: `/stats`, `/broadcast`, `/ban`, `/unban`, `/premium`, `/unpremium`, `/users`
- Cookies for IG/FB: set `COOKIES_B64`

## Commands
- Just paste any link - Download max quality
- `/dl <link>` - Download max quality
- `/file <link>` - Original file, no Telegram preview compression
- `/dl720 /dl360 /dl1080 <link>` - Direct quality
- `/mp3 <link>` - Audio only
- `/song <name>` - Search song
- `/ig <username>` - IG profile + DP
- `/qr`, `/short`, `/weather`, `/calc`, `/pass`, `/tts`, `/translate`, `/sticker`, `/toimg`, `/apk`
- `/start`, `/help`, `/version`, `/id`, `/info`, `/stats`

## Deploy
1. Upload to GitHub
2. Vercel > New Project > Import repo
3. Settings > Environment Variables:
   - `BOT_TOKEN` = token from @BotFather (required)
   - `ADMIN_ID` = your Telegram ID (get via `/id`)
   - `COOKIES_B64` = base64 of cookies.txt (optional, for IG/FB)
   - `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` = optional, for DB that persists. Without it, DB uses /tmp and resets on redeploy.
4. Deploy
5. Set webhook:
   `https://api.telegram.org/botYOUR_TOKEN/setWebhook?url=https://YOUR-PROJECT.vercel.app/api/index`
6. Send `/start`, then `/version`. E suppose show **Phantom Box V5**.

## Files
- `api/index.py` - Bot code, V5
- `requirements.txt` - Flask, requests, yt-dlp, imageio-ffmpeg
- `vercel.json` - Function duration 60 seconds
- `README.md` - This file, V5

## How to get COOKIES_B64 (optional)
- On PC, use browser extension "Get cookies.txt LOCALLY" to export cookies for instagram.com / facebook.com
- Open terminal: `base64 -w 0 cookies.txt` (Linux) or `certutil -encode` (Windows), then copy
- Paste as `COOKIES_B64` in Vercel, redeploy

## How to get ADMIN_ID
- After first deploy, send `/id` to bot, copy your ID, set `ADMIN_ID` in Vercel, redeploy.

## Limits
- Telegram bot upload limit na 50MB. If max quality pass limit, bot steps down quality.
- Vercel function duration na 60 seconds for this build.
- Without Upstash, stats and users reset when Vercel restarts.

## Set BotFather Commands
Paste this in @BotFather /setcommands:

```text
start - Start Phantom Box V5
help - Show all commands
version - Show bot version
dl - Download max quality
file - Download original file
mp3 - Audio only
song - Search song
ig - IG profile info
qr - Make QR code
short - Shorten link
weather - Weather
calc - Calculator
pass - Password
tts - Text to voice
translate - Translate text
sticker - Photo to sticker
toimg - Sticker to photo
apk - Search app
id - Your ID
info - Your profile
stats - Bot stats
```

---

Made with love by Phantom the dev aka Oreoluwa
