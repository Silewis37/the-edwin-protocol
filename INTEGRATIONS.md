# Edwin integrations

Every integration is optional and can be switched on or off three ways:

- **HUD:** Settings → Integrations (each card has its description, cost, setup steps and its own settings)
- **CLI:** `edwin integrations list` · `edwin integrations enable sports` · `edwin integrations disable quickbooks` · `edwin integrations info google`
- **Voice:** "Edwin, turn off the sports integration" (owner only)

Everything here works with **Claude as the only AI**. No OpenAI/Google/xAI accounts are needed.

## Built-in integrations

| Integration | What it does | Cost | Account needed |
|---|---|---|---|
| **Weather** | Current conditions, hourly rain chance, up to 16-day forecast, air quality/UV/pollen (Open-Meteo); official US severe-weather alerts (NWS) | Free | No |
| **Sports** | Scores, schedules, standings, news — NFL, NBA, MLB, NHL, WNBA, NCAA, MLS, EPL, La Liga, Serie A, Bundesliga, Ligue 1, Champions League, F1, NASCAR, PGA, UFC, ATP/WTA (ESPN public data) | Free | No |
| **Markets & money** | Stocks/ETFs/indices + charts (Yahoo/Stooq public data), crypto (CoinGecko), currency conversion (ECB via Frankfurter); optional Alpha Vantage key | Free | No |
| **News** | Top headlines, any topic, any RSS feed you add, Hacker News | Free | No |
| **Wikipedia & dictionary** | Encyclopedia summaries in any language, definitions and pronunciation | Free | No |
| **Maps & commute** | Address lookup, distance and typical drive/bike/walk time (OpenStreetMap Nominatim + OSRM). No live traffic. | Free | No |
| **World & sky** | Holidays (Nager.Date), earthquakes (USGS), ISS position, NASA picture of the day, aircraft overhead (OpenSky) | Free | No (NASA key optional) |
| **TV schedules** | Tonight's schedule, next episode of any show (TVmaze) | Free | No |
| **Website monitor** | Up/down and response time; scheduled watching with alerts | Free | No |
| **Public API catalogue** | 2,503 community-listed APIs (see below) | Free / free keys | Mostly no |
| **RapidAPI** | Call APIs you subscribe to on RapidAPI with one key (approved hosts only, daily cap) | Free plans exist; some bill overage | RapidAPI account |
| **Telegram** | Chat with Edwin from anywhere, text and voice notes; urgent alerts | Free | Telegram |
| **Phone push (ntfy)** | Alerts to iPhone/Android | Free | No |
| **Discord bot** | Edwin in your Discord servers: anyone types “Edwin -” / “Edwin ~”; mapped people get their roles, others are rate-limited guests | Free | Discord bot (free) |
| **Discord / Slack webhooks** | Post to a channel via webhook (asks first) | Free | Yes |
| **Email (SMTP)** | Send plain email from any mailbox (always asks) | Free | Mailbox |
| **Gmail, Calendar & Sheets** | Read/search/summarise mail, drafts, send with approval; calendar view/create/move; read/append Sheets | Free | Google (free Cloud project) |
| **QuickBooks Online** | Read P&L, balance sheet, AR/AP aging, invoices, estimates, customers, bills; optional invoice/estimate creation with approval. Cannot move money. | Free developer app | Intuit developer |
| **Todoist** | Read/add/complete tasks | Free tier | Todoist |
| **GitHub** | Notifications, issues, PRs, repo info | Free | GitHub token |
| **Home Assistant** | Lights, climate, scenes, locks (ask first), sensors | Free | Home Assistant |
| **MCP servers** | Any Model Context Protocol server (Notion, filesystem, databases, Spotify, …) becomes Edwin tools | Free / varies | Varies |

Setup steps for each are on its card in Settings → Integrations and in **INSTALL.md** (sections 10–13).

## Public API catalogue (public-apis + public-api-lists)

Edwin ships with the merged catalogue of
[public-apis/public-apis](https://github.com/public-apis/public-apis) and
[public-api-lists/public-api-lists](https://github.com/public-api-lists/public-api-lists):

| | Count |
|---|---|
| Unique APIs | **2,503** (463 listed in both; duplicates merged) |
| Categories | **54** |
| Free, no account (`Auth: No`) | **1,200** (+3 that only need a User-Agent) |
| Free sign-up key (`apiKey`) | **1,135** — most have free tiers; a few are paid-only |
| Account login (`OAuth`) | **165** — listed for reference, not called automatically |

How "free" is decided: the lists' own **Auth** column. `No` = free and keyless. `apiKey` usually means a free tier exists but you must sign up — Edwin only calls those after you add a key in **Settings → API catalogue → API keys**. HTTP-only (non-HTTPS) APIs are never called. The paid **APILayer** sponsor block at the top of public-apis is excluded.

How Edwin uses them: when no built-in tool fits ("tell me a dad joke", "random cocktail recipe", "look up this ISBN", "what's the population of Peru"), he searches the catalogue (`api_catalog_search`), reads the API's docs (web fetch), and calls it with `http_request` (GET freely; POST/PUT/DELETE need your approval; private/local network addresses are blocked).

**Keeping it clean:** many community-listed APIs disappear over time. Run once on the Edwin machine:

```
edwin apis verify
```

It checks every HTTPS API (a few minutes) and hides unreachable ones. Re-run monthly if you like. `edwin apis rebuild` downloads the latest versions of both lists.

Category switches: Settings → API catalogue (click a category to switch it off/on), or "Edwin, switch off the Anime API category".

## RapidAPI

RapidAPI's hub can't be listed automatically (it requires login and renders with JavaScript), and pricing there changes per API. RapidAPI's own documentation notes that "freemium" APIs require a credit card even for their free plan, and plans **without a hard limit** charge overage fees. So Edwin's RapidAPI support is deliberately opt-in and capped:

1. Sign up at rapidapi.com (free) and copy your key (`X-RapidAPI-Key`, shown on any API's playground).
2. To find free APIs: in the hub, filter **Pricing: Free**, or open an API → **Pricing** and choose a **Basic** plan that says **Hard Limit** (you're blocked at the quota instead of billed).
3. Subscribe, then copy the API's host (`X-RapidAPI-Host`, e.g. `jsearch.p.rapidapi.com`).
4. Edwin → Settings → Integrations → RapidAPI: paste the key, add the host to **Approved API hosts**, set **Max calls per day** (default 50) → switch on.

Edwin calls only approved hosts, GET only, within the daily cap, and never subscribes to anything himself. Useful categories people subscribe to: jobs search, real-estate listings, flight status, sports odds/stats, product price lookups, social-media profile data.

## Signature features from other AI apps (all on Claude)

| From | Feature | In Edwin |
|---|---|---|
| Perplexity | Focus modes | Composer → "All sources ▾": Academic, News, Reddit, YouTube, Social & forums, Shopping |
| Perplexity / ChatGPT / Gemini | Deep research | **Research** button: multi-search cited report saved to `research/…md` |
| Perplexity | Related questions | Suggested follow-ups under each answer (Settings → General) |
| ChatGPT | Custom GPTs · Gemini Gems | **Personas** (Settings → Personas; thread header selector; "switch to Tutor") |
| ChatGPT | Custom instructions | Settings → General → Custom instructions |
| ChatGPT | Memory | Per-person long-term memory |
| ChatGPT / Claude | Projects | Thread header → **Instructions** (standing instructions per conversation) |
| ChatGPT | Temporary chat | Thread header → **Temporary** (no memory, hidden from history) |
| ChatGPT | Tasks · Pulse | Scheduled tasks; scheduled morning protocol |
| ChatGPT | Record mode | **Meeting** mic mode → transcript + summary + action items |
| ChatGPT | Agent / Operator | Edwin's own browser (navigate, click, type; risky clicks ask) |
| ChatGPT / Claude | Code interpreter / analysis | `python_run` with charts |
| Claude | Artifacts · ChatGPT Canvas | `artifact_create`: interactive pages/calculators/dashboards on the HUD |
| Gemini | Audio Overview | `audio_overview`: two-host mini podcast of any material |
| Gemini Live / ChatGPT vision | Camera & screen sharing | **Screen** and **Camera** buttons |
| Grok | Real-time search, playful mode | Web search on every model; **Fun mode** persona |
| All | Deep thinking | **Deep** toggle (Opus 5.5 at high effort) |

Image generation is intentionally not included (Edwin can still draw SVG diagrams and charts).

# Setup guides

Every integration, step by step. The same guides appear in the HUD under each integration's card and via `edwin integrations info <name>`.

## Weather — setup guide

**What it does:** current conditions, the next 12 hours (temperature and rain chance), forecasts up to 16 days, air quality, UV, pollen, sunrise/sunset, and official US severe-weather alerts.
**Sources:** Open-Meteo (free, no key) and the US National Weather Service (free, no key).

**Setup (2 minutes)**
1. Settings → **General** → *Location & time*: enter your **City**, **State/region** and **Country code** (e.g. `US`). Choose **Units** (imperial = °F, mph; metric = °C, km/h). Save.
2. Settings → **Integrations** → *Weather*: make sure the switch is **on**.
3. Optional: for exact local readings enter your home **latitude/longitude** in Settings → General (right-click your house in Google Maps and click the coordinates to copy them).

**Test it:** "What's the weather?" · "Will it rain this afternoon?" · "Weather in Denver this weekend" · "Any severe weather alerts?" · "How's the pollen today?"

**Tips:** The morning briefing and the departure check use this automatically. Alerts come from the NWS and only cover US locations.

**Troubleshooting:** "Home location isn't set" → fill in City in Settings → General. Wrong town → add the state/region, or enter coordinates.

## Sports — setup guide

**What it does:** live scores, today's games, a team's record and recent/upcoming games, standings and news for NFL, NBA, MLB, NHL, WNBA, college football and basketball, MLS, Premier League, La Liga, Serie A, Bundesliga, Ligue 1, Champions League, NWSL, F1, NASCAR, PGA/LPGA, UFC, ATP/WTA.
**Source:** ESPN's public data feeds (free, no key). These are unofficial public endpoints, so ESPN could change them; Edwin falls back to web search if one stops working.

**Setup (1 minute)**
1. Settings → **Integrations** → *Sports* → switch **on**.
2. Open **Setup & settings** and add your **Favourite teams**, one per line (e.g. `Carolina Panthers`, `Carolina Hurricanes`, `NC State`). Save. Your morning briefing will mention their results and next games.

**Test it:** "Did the Panthers win?" · "NFL scores" · "When do the Hurricanes play next?" · "NBA standings" · "Premier League table" · "Any F1 news?"

**Troubleshooting:** "Unknown league" → use common names (NFL, college football, Premier League, Champions League). "No games found" → there may be no games that day; ask for the team's schedule instead.

## Markets & money — setup guide

**What it does:** stock, ETF and index quotes (e.g. `AAPL`, `VTI`, `^GSPC` S&P 500, `^DJI` Dow, `^IXIC` Nasdaq) with day change; price history with a chart; crypto prices with 24-hour change; currency conversion at European Central Bank rates.
**Sources:** Yahoo Finance public chart data with Stooq as a fallback, CoinGecko, Frankfurter (ECB). All free, no key. Optional: a free Alpha Vantage key.

**Setup (2 minutes)**
1. Settings → **Integrations** → *Markets & money* → switch **on**.
2. **Setup & settings** → **Watchlist**: one ticker per line (e.g. `AAPL`, `MSFT`, `^GSPC`). "How's the market?" uses this list.
3. Optional backup source: get a free key at alphavantage.co → *Get your free API key* → paste into **Alpha Vantage key**. Save.

**Test it:** "How's the market?" · "Quote Tesla and Nvidia" · "Chart Apple for six months" · "Bitcoin price" · "500 dollars in euros"
**Combine with tracking:** "Watch Bitcoin every 30 minutes and tell me if it drops below 50,000."

**Notes:** quotes can be delayed ~15 minutes. Edwin gives information, not financial advice, and has no trading ability.

## News — setup guide

**What it does:** top headlines, headlines about any topic (people, companies, your town), any RSS feeds you add, and Hacker News.
**Sources:** Google News RSS (free), your RSS feeds, Hacker News API.

**Setup**
1. Settings → **Integrations** → *News* → switch **on**.
2. Optional: **Extra RSS feeds** — paste feed URLs, one per line. Most news sites and blogs have one (look for an RSS icon, or add `/feed` or `/rss` to the site address). Examples: your local paper's feed, an industry blog, a trade journal.

**Test it:** "Headlines" · "News about Garner" · "Anything new about Anthropic?" · "What's top on Hacker News?"
**Tip:** for balanced or deeper coverage, use the composer's **Focus → News** with a question; Edwin searches across major outlets and cites them.

## Wikipedia & dictionary — setup guide

**What it does:** quick encyclopedia summaries (any language) and dictionary definitions with pronunciation and examples.
**Sources:** Wikipedia REST API and dictionaryapi.dev (free, no key).

**Setup:** Settings → **Integrations** → *Wikipedia & dictionary* → switch **on**. Nothing else.

**Test it:** "Who was Ada Lovelace?" · "Define ubiquitous" · "Look up the Treaty of Ghent on Spanish Wikipedia"

## Maps & commute — setup guide

**What it does:** find addresses and coordinates; distance and typical travel time by car, bike or on foot.
**Sources:** OpenStreetMap Nominatim (geocoding) and OSRM routing (free, no key). These don't include live traffic.

**Setup**
1. Settings → **General** → set your home **City** (and ideally your home latitude/longitude) so "from home" works.
2. Settings → **Integrations** → *Maps & commute* → switch **on**.

**Test it:** "How long to drive to Charlotte?" · "How far is the airport by bike?" · "Where is 100 N Main St, Raleigh?"
**Used by:** the *departure* protocol (when your phone leaves home, Edwin checks your next calendar event's drive time).

**Fair use:** the free OpenStreetMap services ask for light use (about one request per second). Edwin caches lookups.

## World & sky — setup guide

**What it does:** public holidays for any country, recent earthquakes near you, where the International Space Station is, NASA's Astronomy Picture of the Day, and aircraft currently overhead.
**Sources:** Nager.Date, USGS, wheretheiss.at, NASA APOD, OpenSky Network (all free).

**Setup**
1. Settings → **Integrations** → *World & sky* → switch **on**.
2. Optional NASA key (the shared `DEMO_KEY` is rate-limited): go to **api.nasa.gov** → fill in the form → the key arrives by email. Add it in Settings → **API catalogue** → *API keys*: host `api.nasa.gov`, Query parameter, name `api_key`, your key.

**Test it:** "When's the next holiday?" · "Any earthquakes near me this week?" · "Where's the space station?" · "Show me NASA's picture of the day" · "What planes are overhead?"

## TV schedules — setup guide

**What it does:** tonight's TV schedule and show info including next-episode dates.
**Source:** TVmaze (free, no key).

**Setup:** Settings → **Integrations** → *TV schedules* → switch **on**.

**Test it:** "What's on tonight?" · "When's the next episode of The Bear?" · "Is Severance renewed?" (Edwin may web-search for news).

## Website monitor — setup guide

**What it does:** checks whether websites are up and how fast they respond, and can watch them on a schedule, alerting you when one goes down and when it comes back. Response times are logged as tracked metrics you can chart.

**Setup**
1. Settings → **Integrations** → *Website monitor* → switch **on**.
2. For alerts on your phone, also set up **ntfy** or **Telegram** (see those guides).

**Test it:** "Is our website up?" · "Check example.com and shop.example.com" · "Monitor mybusiness.com every 10 minutes" · "Chart the latency for mybusiness.com this week"
**Manage:** Settings → Schedule & alerts (cancel a monitor) or "Edwin, stop monitoring mybusiness.com".

## Public API catalogue — setup guide

**What it does:** gives Edwin a searchable list of **2,503 public APIs** (from github.com/public-apis/public-apis and github.com/public-api-lists/public-api-lists), **1,200 of them free with no account**. When no built-in tool fits, Edwin finds a suitable API, reads its documentation, and calls it.

**Setup (5 minutes, once)**
1. Settings → **Integrations** → *Public API catalogue* → switch **on**.
2. Hide dead entries: on the Edwin computer, open a terminal in the Edwin folder and run
   - Windows: `.venv\Scripts\edwin apis verify`
   - Mac/Linux: `.venv/bin/edwin apis verify`
   It checks every API (a few minutes) and hides the ones that no longer respond.
3. Choose categories: Settings → **API catalogue** → click a category chip to switch it off/on (e.g. switch off *Anime* or *Blockchain* if you'll never use them). Fewer categories = more focused results.
4. Optional free keys for `apiKey` APIs: open the API's docs from the list, sign up for its free key, then Settings → API catalogue → **API keys** → enter the API's host (e.g. `api.example.com`), whether the key goes in a *Query parameter* or *Header*, the parameter/header name from the docs (e.g. `api_key`, `X-Api-Key`), and the key → **Add key**. Edwin attaches it automatically.

**Test it:** "Tell me a dad joke" · "Find a free API for recipes" · "Random cocktail" · "Look up ISBN 9780141439518" · "What's the population of Peru?"

**Safety:** Edwin only uses https, never calls addresses on your local network, and asks before any request that sends data (POST/PUT/DELETE).
**Update the lists:** `edwin apis rebuild` downloads the latest versions of both lists; then run `verify` again.

## RapidAPI — setup guide

**What it does:** lets Edwin call APIs you've subscribed to on RapidAPI, with one key. **Off by default.**

**Important about cost:** RapidAPI plans differ per API. "Freemium" plans can require a credit card, and plans without a **Hard Limit** bill overage fees past their monthly quota. Edwin only calls hosts you approve, only GET requests, and stops at a daily cap — but choose hard-limited plans to be certain you're never billed.

**Setup (10 minutes)**
1. Go to **rapidapi.com** → **Sign up** (free).
2. Find APIs: use the hub search, then on an API's page open **Pricing**. Prefer plans marked **Free** or a **Basic** plan that says **Hard Limit**. Click **Subscribe**.
3. Open the API's **Playground/Endpoints** tab. Copy:
   - **X-RapidAPI-Key** — your key (same for every API)
   - **X-RapidAPI-Host** — the API's host, e.g. `jsearch.p.rapidapi.com`
4. Edwin → Settings → **Integrations** → *RapidAPI* → **Setup & settings**:
   - paste the key into **RapidAPI key**
   - add each host to **Approved API hosts** (one per line)
   - set **Max calls per day** (default 50)
   - Save, then switch the integration **on**.

**Test it:** "Use the JSearch API on RapidAPI to find remote project-manager jobs in North Carolina." Edwin reads the API's docs page if he needs the exact endpoint.
**Check usage:** rapidapi.com → My Apps → Analytics.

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

## Phone push alerts (ntfy) — setup guide

**What it does:** Edwin sends notifications to your iPhone or Android (reminders, alerts, background-task results), even when the HUD isn't open. Free, no account.

**Setup (3 minutes)**
1. Install **ntfy** from the App Store or Play Store.
2. Invent a long, random topic name — it works like a password, since anyone who knows it can read your alerts. Example: `edwin-sam-7f3k29xq4p`.
3. In the ntfy app tap **+** → enter the topic → **Subscribe**. (Leave the server as ntfy.sh.)
4. Edwin → Settings → **Integrations** → *Phone push alerts* → **Setup & settings** → enter the same **Topic name** → Save → switch **on**.

**Test it:** "Edwin, send me a test notification."
**Android tip:** in ntfy, enable "instant delivery" for faster alerts. **iPhone:** allow notifications for ntfy when asked.
**Self-hosting:** if you run your own ntfy server, put its address in **Server**.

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

## Discord webhook — setup guide

**What it does:** Edwin posts messages to one Discord channel (always asks you first unless you choose "Just do it").

**Setup (3 minutes)**
1. In Discord, open your server → hover the channel → **⚙ Edit Channel** → **Integrations** → **Webhooks** → **New Webhook**.
2. Name it "Edwin", optionally set an avatar → **Copy Webhook URL**.
3. Edwin → Settings → **Integrations** → *Discord* → paste into **Webhook URL** → Save → switch **on**.

**Test it:** "Post in Discord that the shop opens late tomorrow."
**Note:** anyone with the webhook URL can post to that channel — keep it private. Delete the webhook in Discord to revoke it.

## Slack — setup guide

**What it does:** Edwin posts messages to a Slack channel (asks first).

**Setup (5 minutes)**
1. Go to **api.slack.com/apps** → **Create New App** → *From scratch* → name "Edwin", pick your workspace.
2. **Incoming Webhooks** → turn **on** → **Add New Webhook to Workspace** → choose the channel → **Allow**.
3. Copy the **Webhook URL** (starts with `https://hooks.slack.com/services/…`).
4. Edwin → Settings → **Integrations** → *Slack* → paste into **Webhook URL** → Save → switch **on**.

**Test it:** "Post the weekly sales summary to Slack."
**Note:** if your workspace requires admin approval for apps, ask the admin to approve "Edwin".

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

## Gmail, Google Calendar & Google Sheets — setup guide

**What it does:**
- **Gmail:** search, read and summarise mail; find important unread messages; draft replies to your Drafts folder; **send only after you approve**; archive, star, mark read (asks first); move to Trash (always asks).
- **Calendar:** today/this week, search events, find free time, create/move/rename events and invite people (asks first; deleting always asks).
- **Sheets:** read any range, list tabs, append rows (asks first) — great for business logs.

**Cost:** free. You create your own private Google Cloud app, so your data goes only between Google and your Edwin.

**Setup (10 minutes)**
1. Go to **console.cloud.google.com** and sign in with the Google account Edwin should use (personal Gmail or Google Workspace).
2. Project picker (top bar) → **New project** → name "Edwin" → **Create**, then make sure it's selected.
3. ☰ menu → **APIs & Services → Library** → search and **Enable** each: **Gmail API**, **Google Calendar API**, **Google Sheets API**.
4. ☰ → **Google Auth Platform** (in older consoles: *OAuth consent screen*) → **Get started**:
   - App name: Edwin; User support email: yours → Next
   - **Audience: External** (Workspace users may pick *Internal*, which skips the test-user and 7-day steps) → Next
   - Contact email: yours → agree → **Create**
   - **Audience → Test users → + Add users** → your Gmail address → Save
5. **Clients → + Create client** (older: *Credentials → Create credentials → OAuth client ID*):
   - Application type **Web application**, name "Edwin"
   - **Authorized redirect URIs → + Add URI** → `http://localhost:8750/api/oauth/google/callback`
   - If Edwin runs on a server, also add `https://YOUR-EDWIN-ADDRESS/api/oauth/google/callback` and set that address as **Public URL** in Edwin's Settings → General
   - **Create** → copy the **Client ID** and **Client secret**
6. Edwin → Settings → **Integrations** → *Gmail, Calendar & Sheets* → **Setup & settings** → paste both → **Save** → **Connect Google**.
7. Google warns **"Google hasn't verified this app"** — expected for your own private app. Click **Advanced → Go to Edwin (unsafe)** → tick all permissions → **Continue**. You'll see "Google connected".

**Avoid weekly reconnects:** apps in *Testing* lose access after 7 days. In Google Auth Platform → **Audience** → **Publish app** → confirm. You don't need Google's verification for personal use. (If publishing isn't allowed for your account, stay in Testing and press **Reconnect** weekly.)

**Test it:** "Anything important in my inbox?" · "Summarise unread mail from today" · "Draft a reply to Mike saying Thursday works" · "What's on tomorrow?" · "Find an hour free on Friday afternoon" · "Book lunch with Sam Friday at noon" · "Read the totals column from <sheet link>" · "Add today's sales of 1,240 to my sales sheet"

**Troubleshooting:** *access blocked / 403* → add yourself as a test user (step 4) and make sure all three APIs are enabled (step 3). *redirect_uri_mismatch* → the URI in step 5 must match exactly (including `http` vs `https` and port 8750). To revoke: myaccount.google.com → Security → Third-party access → Edwin → Remove.

## QuickBooks Online — setup guide

**What it does (read-only by default):** profit & loss, balance sheet, cash flow, receivables and payables aging, customer balances, sales by customer/item, vendor expenses; look up invoices, estimates, customers, vendors, bills, items and accounts.
**Optional:** prepare **invoices and estimates (quotes)** — every line and the total is shown to you for approval; they're created in QuickBooks but **not emailed**.
**Never possible:** payments, bill pay, transfers, deposits, journal entries, deleting, voiding, or emailing — Edwin contains no code for these.

**Cost:** free Intuit Developer account.

**Step 1 — create your private Intuit app (10 minutes)**
1. Go to **developer.intuit.com** → **Sign in** with the Intuit account you use for QuickBooks.
2. **Dashboard → Create an app** (or *+ Create*) → **QuickBooks Online and Payments**.
3. Name "Edwin"; scope: tick **com.intuit.quickbooks.accounting** only → **Create app**.
4. **Keys & credentials**:
   - **Development / Sandbox** keys work immediately against a free test company (Dashboard → Sandbox) — good for a trial run.
   - **Production** keys (your real books): Intuit asks you to complete the app profile — host domain, end-user license URL, privacy policy URL — and a short compliance questionnaire. For a private internal tool, simple pages are fine (e.g. a Google Doc published to the web stating "Private assistant for <your company>; data isn't shared"). Then the production Client ID and Secret appear.

**Step 2 — connect Edwin (choose one)**

*Option A — OAuth Playground (best for desktop installs)*
1. In your app → **Keys & credentials (Production)** → **Redirect URIs** → add `https://developer.intuit.com/v2/OAuth2Playground/RedirectUrl` → Save.
2. Open **developer.intuit.com/app/developer/playground** → select your app → choose **Production** keys → tick **Accounting** → **Get authorization code** → sign in → pick your company → **Connect**.
3. **Get tokens** → copy the **Refresh token** and the **Realm ID** (company ID).
4. Edwin → Settings → **Integrations** → *QuickBooks Online* → **Setup & settings**:
   - paste **Client ID** and **Client secret** → set **Environment: production** → **Save**
   - in the *Alternative* box paste the **refresh token** and **realm ID** → **Save** → you should see "QuickBooks connected".

*Option B — direct connect (Edwin on a server with https)*
1. Redirect URI in your Intuit app: `https://YOUR-EDWIN-ADDRESS/api/oauth/quickbooks/callback`.
2. In Edwin: Settings → General → **Public URL** = `https://YOUR-EDWIN-ADDRESS`; paste Client ID/secret → Save → **Connect QuickBooks** → sign in → choose company.

**Step 3 — optional creation**
Tick **Allow creating invoices & estimates (with approval)** → Save. Try it first with **Environment: sandbox** + Development keys if you like.

**Test it:** "Who owes us money?" · "P&L for last quarter" · "Balance sheet as of today" · "Show unpaid invoices over 30 days" · "Which customers bought the most this year?" · "Draft an estimate for Acme: 12 hours design at $95 and materials $430"

**Troubleshooting:** *invalid_grant* → the refresh token expired or was replaced; get a new one in the Playground. *No customer matching* → the name must match the QuickBooks Display Name; ask Edwin to list customers. *No product/service item* → create a "Services" item in QuickBooks (Sales → Products and services).

## Todoist — setup guide

**What it does:** list today's and overdue tasks (or any Todoist filter), add tasks with natural due dates and priorities, complete tasks.

**Setup (2 minutes)**
1. Sign in at **todoist.com** → ⚙ **Settings** → **Integrations** → **Developer** → copy the **API token**.
2. Edwin → Settings → **Integrations** → *Todoist* → paste into **API token** → Save → switch **on**.

**Test it:** "What's on my to-do list today?" · "Add 'renew truck registration' due Friday, priority 1" · "Mark the invoice task done" · "Show my #Work tasks"
**Tip:** for quick household lists (groceries, packing) Edwin's built-in **Lists** need no setup.

## GitHub — setup guide

**What it does:** your notifications, issues assigned to you, pull requests awaiting your review, repository info and searches.

**Setup (3 minutes)**
1. github.com → your avatar → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Name "Edwin", choose an expiry, **Repository access**: the repos you want (or all), **Permissions**: *Issues: Read*, *Pull requests: Read*, *Metadata: Read* (and *Notifications* under account permissions if shown). **Generate** → copy.
3. Edwin → Settings → **Integrations** → *GitHub* → paste into **Token** → Save → switch **on**.

**Test it:** "Any GitHub notifications?" · "What PRs need my review?" · "How many stars does anthropics/anthropic-sdk-python have?"

## Home Assistant — setup guide

**What it does:** control lights (on/off, brightness, colour), switches, thermostats, fans, media players, scenes and scripts; read any sensor (temperature, doors, energy). **Locks, alarm panels and covers/garage doors always ask first.**

**Prerequisite:** a running Home Assistant (home-assistant.io) on your network.

**Setup (3 minutes)**
1. In Home Assistant, click your **profile** (bottom-left) → **Security** tab → **Long-lived access tokens** → **Create token** → name "Edwin" → copy it (shown once).
2. Edwin → Settings → **Integrations** → *Home Assistant*:
   - **URL**: e.g. `http://homeassistant.local:8123` or `http://192.168.1.50:8123` (use your Nabu Casa / external https URL if Edwin runs elsewhere)
   - **Long-lived token**: paste
   Save → switch **on**.

**Test it:** "Lights to 30 percent in the living room" · "Set the thermostat to 70" · "Is the garage door closed?" · "Turn on movie scene" · "What's the temperature outside?"
**With presence:** Settings → Protocols → edit "welcome home" and add a step like "Turn on the entry lights and set the thermostat to 70". Then your phone arriving home does it.

## MCP servers (advanced) — setup guide

**What it does:** any **Model Context Protocol** server becomes part of Edwin's toolset — there are MCP servers for files, Notion, databases, Spotify, Jira, and many more.

**Setup**
1. Install the server's requirements (many use Node.js: install from nodejs.org).
2. Edwin → Settings → **Advanced** → **MCP servers** → enter a JSON list, for example:
   ```json
   [{"name": "files", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/you/Documents"], "confirm": "ask"}]
   ```
   Remote servers: `{"name": "x", "url": "https://example.com/mcp", "headers": {"Authorization": "Bearer …"}}`.
   `confirm`: `ask` (default — approve each use), `never`, or `always`.
3. **Save MCP servers**, then restart Edwin. The status shows next to the box ("connected · 11 tools").

**Test it:** "List the PDFs in my Documents folder" (with the filesystem server above).

## Plugins

Anything not built in can be added as a plugin — written by you, downloaded, or written by Edwin with your approval. See **PLUGINS.md**.
