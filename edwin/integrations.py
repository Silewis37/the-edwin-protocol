"""Catalog of optional integrations ("plugins").

Every integration has a description, cost, setup steps and its own settings fields, rendered by the
HUD's Integrations tab. Each can be toggled from the HUD, the CLI (`edwin integrations …`) or by voice.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class F:
    """A settings field shown on the integration's card."""
    key: str
    label: str
    type: str = "text"          # text | secret | bool | number | list | select
    help: str = ""
    options: list = field(default_factory=list)


@dataclass
class Integration:
    id: str
    name: str
    category: str
    description: str
    cost: str = "Free"
    needs: list[str] = field(default_factory=list)   # settings that must be filled before it works
    default_on: bool = True
    setup: str = ""
    fields: list[F] = field(default_factory=list)
    tools_hint: str = ""                             # example voice commands

    def configured(self, settings) -> bool:
        get = getattr(settings, "get", None)
        return all(bool(get(n, "") if get else getattr(settings, n, "")) for n in self.needs)

    def enabled(self, settings) -> bool:
        flag = (settings.integrations or {}).get(self.id)
        on = self.default_on if flag is None else bool(flag)
        return on and self.configured(settings)


CATALOG: list[Integration] = [
    # ── Everyday (no account needed) ────────────────────────────────
    Integration("weather", "Weather", "Everyday",
                "Current conditions, hourly rain chances, 16-day forecasts, air quality, UV, pollen, sunrise/sunset "
                "(Open-Meteo) and official US severe-weather alerts (National Weather Service).",
                setup="Nothing to set up. Put your city in Settings → General so 'the weather' means home.",
                fields=[F("units", "Units", "select", options=["imperial", "metric"])],
                tools_hint="“What's the weather this weekend?” · “Any storm warnings?” · “Pollen today?”"),
    Integration("sports", "Sports", "Everyday",
                "Live scores, schedules, standings and news: NFL, NBA, MLB, NHL, WNBA, college, MLS, Premier League, "
                "La Liga, Champions League, F1, NASCAR, golf, UFC, tennis (ESPN public data).",
                setup="Nothing to set up. Add favourite teams so morning briefings include them.",
                fields=[F("sports_teams", "Favourite teams", "list", "One per line, e.g. Carolina Panthers")],
                tools_hint="“Did the Panthers win?” · “NBA standings” · “When do the Hurricanes play next?”"),
    Integration("markets", "Markets & money", "Everyday",
                "Stock, ETF and index quotes and charts (Yahoo/Stooq public data), crypto prices (CoinGecko), "
                "currency conversion (European Central Bank rates via Frankfurter).",
                setup="Nothing to set up. Optional watchlist; optional free Alpha Vantage key as a backup source.",
                fields=[F("stock_watchlist", "Watchlist", "list", "Tickers, e.g. AAPL, ^GSPC"),
                        F("alphavantage_key", "Alpha Vantage key (optional)", "secret")],
                tools_hint="“How's the market?” · “Chart Tesla for 6 months” · “100 dollars in euros”"),
    Integration("news", "News", "Everyday",
                "Top stories or any topic (Google News RSS), any RSS feeds you add, and Hacker News.",
                fields=[F("news_feeds", "Extra RSS feeds", "list", "One feed URL per line")],
                tools_hint="“Headlines” · “News about Raleigh” · “What's top on Hacker News?”"),
    Integration("knowledge", "Wikipedia & dictionary", "Everyday",
                "Encyclopedia summaries in any language and dictionary definitions with pronunciation.",
                tools_hint="“Who was Nikola Tesla?” · “Define ‘sesquipedalian’”"),
    Integration("maps", "Maps & commute", "Everyday",
                "Address lookup, distance and typical drive/bike/walk times, and route planning with several stops, "
                "the best order, when to leave, and a Google Maps link you can text or email (OpenStreetMap, OSRM). "
                "No live traffic in the times; the Google Maps link shows it.",
                tools_hint="“How long to drive to Charlotte?” · “Plan a route to Lowe's, the bank and Costco and text it to me” · "
                           "“When do I leave to be at the airport by 6?”"),
    Integration("world", "World & sky", "Everyday",
                "Public holidays (Nager.Date), earthquakes (USGS), ISS position, NASA picture of the day, aircraft "
                "overhead (OpenSky).",
                fields=[F("api_keys", "NASA key (optional; DEMO_KEY works lightly)", "apikey:api.nasa.gov:param:api_key")],
                tools_hint="“Next holiday?” · “What planes are overhead?” · “Where's the space station?”"),
    Integration("tv", "TV schedules", "Everyday", "Tonight's schedule, show info and next-episode dates (TVmaze).",
                tools_hint="“What's on tonight?” · “When's the next episode of Severance?”"),
    Integration("public_apis", "Public API catalog (2,500+ APIs)", "Everyday",
                "The community lists public-apis/public-apis and public-api-lists/public-api-lists merged: 2,503 "
                "APIs in 54 categories, 1,203 free with no account. Edwin finds a fitting API, reads its docs and calls "
                "it. GET requests run freely; anything that sends data needs approval. Each category can be switched "
                "off below. Run `edwin apis verify` once to hide APIs that have gone offline.",
                setup="Nothing to set up. Free API keys for specific services can be added below.",
                fields=[F("api_categories_off", "Categories switched off", "categories"),
                        F("api_keys", "API keys per host", "apikeys")],
                tools_hint="“Tell me a dad joke” · “Find a free API for recipes” · “Look up this book's ISBN”"),
    Integration("rapidapi", "RapidAPI marketplace", "Everyday",
                "Call APIs you've subscribed to on RapidAPI with one key. Edwin only calls hosts on your approved "
                "list, GET only, with a daily cap — he never subscribes to anything himself.",
                cost="Free plans available; some 'free' plans need a card and can bill overage — pick plans marked Hard Limit",
                needs=["rapidapi_key"], default_on=False,
                setup="rapidapi.com → sign up → open an API → Pricing → subscribe to a Basic plan that shows a hard "
                      "limit → copy your key (X-RapidAPI-Key) and the API's host (X-RapidAPI-Host) here.",
                fields=[F("rapidapi_key", "RapidAPI key", "secret"),
                        F("rapidapi_hosts", "Approved API hosts", "list", "e.g. jsearch.p.rapidapi.com"),
                        F("rapidapi_daily_cap", "Max calls per day", "number")]),
    Integration("monitor", "Website monitor", "Business",
                "Checks whether sites are up and how fast they respond; schedule it to watch your sites and alert you.",
                tools_hint="“Is our website up?” · “Check the store site every 10 minutes and tell me if it goes down”"),

    # ── Talk to Edwin from anywhere / send messages ─────────────────
    Integration("telegram", "Telegram", "Messaging",
                "Chat with Edwin from your phone anywhere through your own private Telegram bot — text or voice "
                "notes (voice notes are transcribed and speaker-identified). Edwin can also message you there.",
                needs=["telegram_bot_token"],
                setup="In Telegram, message @BotFather → /newbot → paste the token below. Message your bot once; "
                      "Edwin shows your chat ID in the activity feed — add it to Allowed chats.",
                fields=[F("telegram_bot_token", "Bot token", "secret"),
                        F("telegram_allowed_chats", "Allowed chat IDs", "text", "Comma-separated")]),
    Integration("phone", "Phone calls & texts", "Messaging",
                "Edwin makes real phone calls: books tables and appointments for you (he says he's an AI, stays within "
                "your brief and checks with you before agreeing to anything else, and can speak the business's "
                "language), rings your phone for reminders, screens calls, writes call notes, and answers when you "
                "call or text his number — the full Edwin by voice or text, from anywhere.",
                cost="≈ $1.75/month with SignalWire (number $0.50 + about 1¢ a minute); Twilio ≈ $3",
                needs=["phone_account_sid", "phone_auth_token", "phone_number"], default_on=True,
                setup="SignalWire (cheapest) or Twilio: buy a number, copy the IDs below, give Edwin an https Public URL, "
                      "and point the number's incoming-call webhook at the address shown. Full steps in the guide.",
                fields=[F("phone_provider", "Provider", "select", options=["signalwire", "twilio"]),
                        F("signalwire_space", "SignalWire space URL", "text", "e.g. yourname.signalwire.com (SignalWire only)"),
                        F("phone_account_sid", "Project ID (SignalWire) / Account SID (Twilio)"),
                        F("phone_auth_token", "API token (SignalWire) / Auth Token (Twilio)", "secret"),
                        F("phone_number", "Edwin's phone number", "text", "e.g. +19195550100"),
                        F("owner_phone", "Your mobile number", "text", "Reminder calls go here; calls from it reach the full Edwin"),
                        F("phone_allowed_callers", "Your other numbers (they count as you)", "list", "Family, partner and staff: add their numbers in People & voices → Access instead"),
                        F("phone_pin", "PIN when you call in (optional)", "secret", "Protects against caller-ID spoofing"),
                        F("phone_reminder_calls", "Ring my phone for reminders", "bool", "Missed calls fall back to the normal alert"),
                        F("phone_owner_fast", "Use the fast model on my calls (cheaper, quicker)", "bool"),
                        F("phone_max_minutes", "Longest call (minutes)", "number"),
                        F("phone_calls_per_hour", "Most calls per hour", "number"),
                        F("phone_allow_international", "Allow international calls", "bool"),
                        F("phone_keep_transcripts", "Keep call transcripts", "bool", "Off: only the summary is kept"),
                        F("phone_screening", "Screen unknown callers", "bool", "A live card with Pick up · Ask who · Take a message · Block"),
                        F("call_notes", "Call notes after every call", "bool", "Summary and to-dos, searchable (“what did the plumber say?”)"),
                        F("sms_enabled", "Answer text messages", "bool", "Set the number's “A message comes in” webhook to the address shown below"),
                        F("sms_auto_reply", "Reply to unknown texters once a day", "bool", "“I've passed your message on”"),
                        F("sms_unlock_minutes", "After a texted PIN, stay verified for (minutes)", "number"),
                        F("sms_per_hour", "Most texts Edwin may send per hour", "number"),
                        F("public_base_url", "Public URL (https)", "text", "How the phone company reaches Edwin — see the guide"),
                        F("sms_business_name", "Texting registration: business name", "text",
                          "US carriers only deliver texts from a registered number (A2P 10DLC). This fills in the public "
                          "pages the registration asks for: <Public URL>/legal/terms, /legal/privacy and /legal/sms"),
                        F("sms_business_desc", "Texting registration: what the business does", "text",
                          "One sentence, e.g. “Residential HVAC repair and installation in Raleigh, NC.”"),
                        F("sms_contact_email", "Texting registration: contact email", "text", "Shown on those pages")],
                tools_hint="“Call Luigi's and book a table for three at 7” · “Call the taquería in Spanish” · “Text Ana I'm running late” · “What did the plumber say?”"),
    Integration("ntfy", "Phone push alerts (ntfy)", "Messaging",
                "Edwin pushes alerts to your iPhone/Android via the free ntfy app. No account needed.",
                needs=["ntfy_topic"],
                setup="Install ntfy (App Store / Play Store) → subscribe to a long random topic name → enter it here.",
                fields=[F("ntfy_topic", "Topic name", "text", "Long and random — it's like a password. Letters, numbers, - and _ only (no dots or spaces)."),
                        F("ntfy_server", "Server", "text")]),
    Integration("discord_bot", "Discord bot", "Messaging",
                "Edwin joins your Discord servers as his own bot. Anyone in an allowed channel starts a message with "
                "“Edwin -” or “Edwin ~” (or @mentions him, or DMs him) and he replies there. People you map get their "
                "own role and memories; everyone else is a guest with an hourly limit.",
                needs=["discord_bot_token"], default_on=True,
                setup="discord.com/developers → New Application → Bot → Reset Token → copy it here; turn on MESSAGE "
                      "CONTENT INTENT; then use the invite link Edwin shows to add him to your server.",
                fields=[F("discord_bot_token", "Bot token", "secret"),
                        F("discord_triggers", "Trigger phrases", "list", "One per line. Default: Edwin - · Edwin ~ · Edwin, · Edwin:"),
                        F("discord_reply_prefix", "Start every reply with", "text", "Optional, e.g. Edwin ~ "),
                        F("discord_channels", "Only listen in these channel IDs", "list", "Empty = every channel he can see"),
                        F("discord_guest_hourly_limit", "Messages per hour for unmapped people", "number"),
                        F("discord_dms", "Answer direct messages", "bool"),
                        F("discord_agents", "Agents answer by name and post as themselves (Forge -, Ledger ~ …)", "bool"),
                        F("discord_channel_agents", "Agent channels", "discordagents"),
                        F("discord_users", "Known Discord users", "discordusers")],
                tools_hint="In Discord: “Edwin - what's the weather?” · “Forge - why is the build red?” · "
                           "“Ledger ~ invoices due this week” · @Edwin"),
    Integration("discord", "Discord webhook", "Messaging", "Post messages to a Discord channel (webhook).",
                needs=["discord_webhook_url"], setup="Channel → Edit Channel → Integrations → Webhooks → New → Copy URL.",
                fields=[F("discord_webhook_url", "Webhook URL", "secret")]),
    Integration("slack", "Slack", "Messaging", "Post messages to a Slack channel (incoming webhook).",
                needs=["slack_webhook_url"], setup="api.slack.com/apps → Create app → Incoming Webhooks → Add → Copy URL.",
                fields=[F("slack_webhook_url", "Webhook URL", "secret")]),
    Integration("email", "Email (SMTP)", "Messaging", "Send plain emails from any mailbox (always asks first).",
                needs=["smtp_host", "smtp_user", "smtp_password"],
                setup="Gmail: smtp.gmail.com, port 587, user = your address, password = an App Password "
                      "(myaccount.google.com → Security → App passwords).",
                fields=[F("smtp_host", "SMTP host"), F("smtp_port", "Port", "number"), F("smtp_user", "Username"),
                        F("smtp_password", "Password / app password", "secret"), F("smtp_from", "From address")]),

    # ── Business ───────────────────────────────────────────────────
    Integration("google", "Gmail, Calendar & Sheets", "Business",
                "Search, read and summarise mail; draft replies; send with your approval. View, create and move "
                "calendar events; find free time. Read and append rows in Google Sheets. Connect several accounts "
                "(e.g. Main office, AP, Personal) — each with its own nickname.",
                needs=["google_client_id", "google_client_secret"],
                setup="One-time, ~10 minutes, free — see INSTALL.md → Google. Then press Connect Google.",
                fields=[F("google_client_id", "OAuth client ID"), F("google_client_secret", "OAuth client secret", "secret"),
                        F("public_base_url", "Public URL (only if Edwin runs on a server)")],
                tools_hint="“Anything important in my inbox?” · “What's on tomorrow?” · “Book lunch with Sam Friday at noon”"),
    Integration("quickbooks", "QuickBooks Online", "Business",
                "Read profit & loss, balance sheet, receivables aging, invoices, estimates, customers, vendors and "
                "bills. Optionally create invoices and estimates — always shown to you in full for approval first. "
                "Edwin cannot pay, transfer, delete, or email anything in QuickBooks.",
                needs=["quickbooks_client_id", "quickbooks_client_secret"], default_on=True,
                setup="Free Intuit Developer account — see INSTALL.md → QuickBooks. Then press Connect QuickBooks.",
                fields=[F("quickbooks_client_id", "Client ID"), F("quickbooks_client_secret", "Client secret", "secret"),
                        F("quickbooks_environment", "Environment", "select", options=["production", "sandbox"]),
                        F("quickbooks_allow_create", "Allow creating invoices & estimates (with approval)", "bool")],
                tools_hint="“Who owes us money?” · “P&L this quarter” · “Draft an estimate for Acme: 10 hours consulting at $95”"),
    Integration("todoist", "Todoist", "Business", "Read, add and complete tasks.", needs=["todoist_token"],
                setup="Todoist → Settings → Integrations → Developer → copy API token.",
                fields=[F("todoist_token", "API token", "secret")]),
    Integration("github", "GitHub", "Business", "Your repositories, issues, pull requests, commits, files, releases, "
                "Actions runs and notifications.",
                needs=["github_token"], setup="github.com/settings/tokens → **Fine-grained token**: Repository access = "
                "*All repositories* (or pick some), Permissions → Contents, Issues, Pull requests, Metadata and Actions = "
                "*Read-only*. Or a **classic token** with the `repo` scope (add `notifications` to read your GitHub "
                "inbox; fine-grained tokens can't). Paste it below, Save, then press **Test**.",
                fields=[F("github_token", "Token", "secret")]),

    # ── Home ────────────────────────────────────────────────────────
    Integration("homeassistant", "Home Assistant", "Home",
                "Control lights, switches, thermostats, locks, covers and scenes; read any sensor. Locks, alarms and "
                "garage doors always ask first.",
                needs=["homeassistant_url", "homeassistant_token"],
                setup="Home Assistant → your profile → Security → Long-lived access tokens → Create.",
                fields=[F("homeassistant_url", "URL", "text", "e.g. http://homeassistant.local:8123"),
                        F("homeassistant_token", "Long-lived token", "secret")],
                tools_hint="“Lights to 30 percent” · “Is the garage closed?” · “Movie scene”"),
]

BY_ID = {i.id: i for i in CATALOG}


def status(settings) -> list[dict]:
    out = []
    for i in CATALOG:
        flag = (settings.integrations or {}).get(i.id)
        out.append({
            "id": i.id, "name": i.name, "category": i.category, "description": i.description, "cost": i.cost,
            "needs": i.needs, "setup": i.setup, "configured": i.configured(settings),
            "switched_on": i.default_on if flag is None else bool(flag), "enabled": i.enabled(settings),
            "hint": i.tools_hint,
            "fields": [{"key": f.key, "label": f.label, "type": f.type, "help": f.help, "options": f.options}
                       for f in i.fields],
        })
    return out


def find(query: str) -> Integration | None:
    q = query.strip().lower()
    if q in BY_ID:
        return BY_ID[q]
    for i in CATALOG:
        if q in i.name.lower() or q in i.id or i.id in q:
            return i
    return None
