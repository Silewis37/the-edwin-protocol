## Discord bot — setup guide

**What it does:** Edwin joins your Discord server(s) as his own bot account named Edwin. Anyone in a channel he can see starts a message with **`Edwin -`** or **`Edwin ~`** (also `Edwin,` `Edwin:` or an @mention), and Edwin replies right there. He can see images people attach, keeps a separate conversation per channel, and answers direct messages too.

**Who can do what**
- People you **map** (Discord user ID → a person in Edwin) get that person's role and memories. Map yourself as the owner.
- Everyone else is a **guest**: conversation, web search and public information only — no email, calendar, QuickBooks, presence, memories, VPN or other private tools. Guests are limited to a number of messages per hour (default 15) to protect your API budget.

**Why not your personal account?** Making a normal user account send messages automatically (a "self-bot") breaks Discord's Terms of Service and gets accounts banned. A bot account is free, allowed, and shows up with its own name and avatar.

**Setup (10 minutes)**
1. Go to **discord.com/developers/applications** → sign in → **New Application** → name it **Edwin** → agree → Create.
2. Optional: **General Information** → upload an avatar (e.g. the arc-reactor icon from `edwin/web/icon.svg` exported as PNG).
3. Left menu **Bot**:
   - **Reset Token** → **Yes, do it!** → **Copy**. This is the bot token (keep it secret — it's the bot's password).
   - Scroll to **Privileged Gateway Intents** → turn on **MESSAGE CONTENT INTENT** → **Save Changes**. (Without it Edwin can't read "Edwin -" messages.)
   - Optional: turn off **Public Bot** so only you can add him to servers.
4. Edwin → Settings → **Integrations** → *Discord bot* → **Setup & settings** → paste the **Bot token** → **Save**. Make sure the switch is **on**. Within ~15 seconds the status shows "connected as Edwin#…".
5. Click **Add Edwin to a server** (appears once connected) → choose your server → **Authorize**. (The link grants: view channels, read history, send messages, send in threads, embed links, attach files, add reactions.)
6. **Map yourself:** in Discord, **User Settings → Advanced → Developer Mode: on**. Right-click your own name → **Copy User ID**. In Edwin's *Known Discord users* box add a line: `123456789012345678 = Sam` (the name must match a person in Settings → People & voices). Add family/co-workers the same way. Save.
7. Optional settings:
   - **Trigger phrases** — one per line (defaults: `Edwin -`, `Edwin ~`, `Edwin-`, `Edwin~`, `Edwin,`, `Edwin:`). Dashes `-`, `–`, `—` all work, and capitals don't matter.
   - **Start every reply with** — e.g. `Edwin ~ ` if you want replies to carry a prefix too.
   - **Only listen in these channel IDs** — right-click a channel → Copy Channel ID. Leave empty for every channel he can see (you can also simply limit his channel permissions in Discord).
   - **Messages per hour for unmapped people** — 0 = unlimited.
   - **Answer direct messages** — on/off.

**Test it:** in your server type `Edwin - what's the weather tomorrow?` · `Edwin ~ summarise the last few messages` · DM him `remind me at 5 to call the supplier` (works if you're mapped as owner).
**Edwin posting by himself:** ask "Edwin, post 'Store closes early today' in Discord channel 123…" — he asks you first.

**Troubleshooting**
- Status says *turn on MESSAGE CONTENT INTENT* → step 3.
- *token was rejected* → reset the token and paste the new one.
- He's online but silent → check the message starts with a trigger phrase, the channel isn't excluded, and Edwin has *View Channel* + *Send Messages* permissions in that channel.
- "hourly limit" replies → map that person, or raise/disable the limit.
- Needs `discord.py` (installed by the installer). Check with `edwin doctor`.
