# Phantom Box V2 - Full Bot

Full-on Telegram Utility + Media Downloader Bot for Vercel + Webhook.

## What's New in V2
- Quality picker: 360p / 720p / 1080p / Best / MP3 buttons
- New cmds: /song, /ig, /apk, /sticker, /toimg, /translate, /tts with languages
- Short with custom alias: /short link myname
- TTS with languages: /tts fr Bonjour, /tts yo Bawo ni, up to 600 chars
- Admin + DB: /stats, /broadcast, /ban, /unban, /premium, /unpremium, /users
- Better design: welcome photo + inline menu
- Cookies for IG/FB: set COOKIES_B64
- Playlist detection

## Commands
- /dl <link> - Download + quality picker
- /dl720 /dl360 /dl1080 <link> - Direct quality
- /mp3 <link> - Audio only
- /song <name> - Search song (iTunes preview + full via /dl)
- /ig <username> - IG profile + DP
- /qr, /short, /weather, /calc, /pass, /tts, /translate, /sticker, /toimg, /apk
- /id, /info, /stats, /help

## Deploy
1. Upload to GitHub
2. Vercel > New Project > Import repo
3. Settings > Environment Variables:
   - BOT_TOKEN = token from @BotFather (required)
   - ADMIN_ID = your Telegram ID (get via /id) - for broadcast/ban
   - COOKIES_B64 = base64 of cookies.txt (optional, for IG/FB private)
   - UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN = optional, for real DB that persists. Without it, DB uses /tmp and resets on redeploy.
4. Deploy
5. Set webhook:
   https://api.telegram.org/botYOUR_TOKEN/setWebhook?url=https://YOUR-PROJECT.vercel.app/api/index
6. Send /start

## How to get COOKIES_B64 (optional)
- On PC, use browser extension "Get cookies.txt LOCALLY" to export cookies for instagram.com / facebook.com
- Open terminal: base64 -w 0 cookies.txt (Linux) or certutil -encode (Windows) then copy
- Paste as COOKIES_B64 in Vercel, redeploy

## How to get ADMIN_ID
- After first deploy, send /id to bot, copy your ID, set ADMIN_ID in Vercel, redeploy.

## Limits
- Telegram 50MB limit, bot uses 48MB cap. Bigger videos get direct link.
- Vercel 30s timeout. Short Reels/TikToks best.
- TTS max 600 chars, split into 200 char chunks.
- Without Upstash, stats/users reset when Vercel restarts. For full persistence, create free Upstash Redis at upstash.com and add its REST URL + Token.

## Set BotFather Commands
Paste this in @BotFather /setcommands:
start - Start Phantom Box
help - Show all commands
dl - Download video + quality picker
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


## V4 HQ Fix
- Pasted link and /dl always try high quality first. No quality picker needed.
- TikTok: requests hd=1 and uses hdplay before play. Old code used play (SD) first.
- TikTok relative media URLs are fixed, HTML in captions is escaped, and a failed send now falls back to yt-dlp instead of stopping.
- Other sites: yt-dlp sorts by res:1080 (1080x1920 portrait or 1920x1080 landscape). With imageio-ffmpeg it can merge best video + best audio.
- If high quality is over Telegram limit, bot steps down to 720p, then 480p automatically.
- Replace api/index.py, requirements.txt, and vercel.json this time.
