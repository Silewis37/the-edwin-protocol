## Telegram — setup guide

**What it does:** your own private Telegram bot connected to Edwin. Text it or send **voice notes** from anywhere; Edwin replies there. Urgent alerts (reminders, website down, metric alerts) are also sent to you. No server, domain, or port forwarding needed.

**Setup (5 minutes)**
1. Install **Telegram** on your phone and sign in.
2. Search for **@BotFather** (the official one, blue check) → **Start** → send `/newbot`.
3. Choose a display name (e.g. "Edwin") and a username ending in `bot` (e.g. `sam_edwin_bot`). BotFather replies with a **token** like `123456789:AAH…`. Copy it.
4. Edwin → Settings → **Integrations** → *Telegram* → **Setup & settings** → paste the token into **Bot token** → Save → switch **on**.
5. In Telegram, open your new bot and send "hello". Edwin replies with your **chat ID** (a number) and shows a notification on the HUD.
6. Paste that number into **Allowed chat IDs** → Save. (For family members: have them message the bot and add their IDs separated by commas.)

**Test it:** text "What's on my calendar tomorrow?" or hold the mic in Telegram and send a voice note.

**Security:** only the listed chat IDs can talk to Edwin; others get a polite refusal. Messages from allowed chats are treated as the owner's (voice notes are still speaker-identified when possible). Don't share the bot token.
**Troubleshooting:** no reply → check the HUD's Settings → Advanced → Diagnostics → `telegram` status; make sure only one program uses the token. Voice notes failing → install `ffmpeg` (the Linux installer does this; on Windows `winget install Gyan.FFmpeg`).
