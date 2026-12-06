# Phantom Box - Utility Telegram Bot

Vercel + Webhook Telegram bot. Download from TikTok, Instagram, YouTube, Facebook, X, Reddit + tools.

## Commands
- /dl <link> - Download video
- /mp3 <link> - Audio only
- /qr <text> - QR code
- /short <link> - Shorten link
- /weather <city> - Weather
- /calc 2+2*5 - Calculator
- /pass 12 - Password
- /tts Hello - Text to voice
- /id, /info, /help

Just paste a link, no command needed.

## Deploy to Vercel

1. Upload this folder to GitHub (drag & drop on github.com or `git push`)
2. Vercel > New Project > Import repo
3. Settings > Environment Variables > Add:
   - Name: `BOT_TOKEN`
   - Value: your token from @BotFather
4. Deploy
5. Set webhook in browser:
   `https://api.telegram.org/botYOUR_TOKEN/setWebhook?url=https://YOUR-PROJECT.vercel.app/api/index`
   You should see `{"ok":true}`
6. Open bot in Telegram, send `/start`

## Notes
- Vercel limit ~45MB, short Reels/TikToks work best
- Instagram/Facebook need public links, private posts will fail
- Do NOT put token in code, use Vercel env var only
