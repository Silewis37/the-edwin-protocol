## Email (SMTP) — setup guide

**What it does:** Edwin sends plain emails from a mailbox you choose. **Every email is shown to you and needs your approval.** (If you connect Google, Gmail drafting/sending is usually nicer; this works with any provider.)

**Setup with Gmail (5 minutes)**
1. Your Google account needs **2-Step Verification** on (myaccount.google.com → Security).
2. Go to **myaccount.google.com/apppasswords** → name it "Edwin" → **Create** → copy the 16-character password.
3. Edwin → Settings → **Integrations** → *Email (SMTP)*:
   - SMTP host `smtp.gmail.com`, Port `587`
   - Username: your full Gmail address
   - Password: the app password
   - From address: your Gmail address
   Save → switch **on**.

**Other providers:** Outlook/Microsoft 365 `smtp.office365.com` port 587 (may need an app password or SMTP AUTH enabled by your admin) · iCloud `smtp.mail.me.com` port 587 with an app-specific password (appleid.apple.com) · Yahoo `smtp.mail.yahoo.com` port 587 with an app password · your web host's SMTP details.

**Test it:** "Email myself a reminder to renew the business license."
