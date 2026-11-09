## Phone push alerts (ntfy) — setup guide

**What it does:** Edwin sends notifications to your iPhone or Android (reminders, alerts, background-task results), even when the HUD isn't open. Free, no account.

**Setup (3 minutes)**
1. Install **ntfy** from the App Store or Play Store.
2. Invent a long, random topic name — it works like a password, since anyone who knows it can read your alerts. Example: `edwin-sam-7f3k29xq4p`. Use only letters, numbers, `-` and `_` — a dot or space greys out ntfy's Subscribe button.
3. In the ntfy app tap **+** → enter the topic → **Subscribe**. (Leave the server as ntfy.sh.)
4. Edwin → Settings → **Integrations** → *Phone push alerts* → **Setup & settings** → enter the same **Topic name** → Save → switch **on** → press **Test** to get a test alert on your phone.

**Test it:** "Edwin, send me a test notification."
**Android tip:** in ntfy, enable "instant delivery" for faster alerts. **iPhone:** allow notifications for ntfy when asked.
**Self-hosting:** if you run your own ntfy server, put its address in **Server**.
