# Edwin

**A personal J.A.R.V.I.S. that runs on your own computer or server, powered by Claude.**

Edwin listens for his name, knows who's talking, speaks back in a natural British voice, browses the web, tracks your numbers, runs your routines, watches your phones come and go, switches your VPNs, reads your Gmail, calendar and QuickBooks, and shows it all on a holographic HUD.

> **Install:** Windows → double-click **`Install-Edwin.bat`** · Mac → right-click **`Install-Edwin.command`** → Open · Linux/server → **`./install.sh`**
> The installer gets Python for you. Full walkthrough: **[INSTALL.md](INSTALL.md)**.

---

## What Edwin can do

**Voice, like Jarvis**
- Wake word ("Edwin…"), push-to-talk, hands-free conversation, follow-ups without repeating his name, "stop" any time.
- **Knows who's speaking**: train each person's voice in a minute; separate memories and permissions per person; guests get conversation only.
- Starts speaking about a second after he starts thinking (sentence-by-sentence streaming speech). Free neural voices; ElevenLabs/OpenAI optional.
- **Meeting mode** (silent transcript with speaker names → summary and action items) and **Dictate mode**.
- Optional "third person in the room": "Edwin, what do you think?" about what was just discussed (memory only, never saved).

**Thinks and acts**
- Claude Sonnet 5.5 by default; **Deep** mode uses Opus 5.5; background chores use Haiku 5.5.
- **Real phone calls (optional, ≈ $1.75/month):** Edwin calls businesses for you (book a table, ask a question) and reports back, rings your phone for reminders, and answers when you call his number. See [INSTALL.md → Talk to Edwin from anywhere](INSTALL.md#12-talk-to-edwin-from-anywhere).
- **Find your phone anywhere (like Life360, but private):** the free OwnTracks app sends your location straight to Edwin. You get a live map on the HUD, "Where's my phone?", "Where was I yesterday?", and alerts when you arrive at Work or the Gym. No third party, and you choose how long history is kept. See [INSTALL.md → 8.3b](INSTALL.md#83b-track-your-phone-anywhere-in-the-world-owntracks-like-life360).
- **Local AI (optional):** run everyday requests on your own server with Ollama for free, and keep Claude for the heavy lifting (*Smart* mode). Or use the local model only as a fallback, or run entirely locally. Guides: [your own PC, local only](LOCAL_AI.md) · [a server](INSTALL.md#14b-local-ai-with-ollama-your-own-server).
- Real-time web search and page reading with sources; **Research** mode writes cited reports; **Focus** modes (academic, news, Reddit, YouTube, forums, shopping).
- His own **web browser** for sites that need clicking and typing (never enters passwords or card numbers; risky clicks ask first).
- Python for analysis and charts; files in his workspace (PDF, Word, Excel, CSV).
- **Artifacts**: builds interactive calculators, dashboards and checklists right on the HUD.
- **Audio overviews**: turns any report or document into a two-voice mini podcast.
- **Personas** (Tutor, Fun mode, Analyst, Editor, Coach, your own), custom instructions, per-conversation project instructions, temporary chats, suggested follow-ups.

**Your life and business**
- **Tracking**: log any number by voice, chart it, alert on thresholds; watch prices/values on web pages on a schedule; website up/down monitoring.
- **Reminders** (time, repeating, or **location-based**: "when I get home…"), scheduled tasks, lists, daily journal.
- **Protocols**: named routines — morning briefing, welcome home, departure check, evening wrap-up, diagnostics, dossier, research, reconstruct, situation report, focus, interpreter, meeting summary, clean slate, lockdown — plus your own.
- **Presence**: GPS distance (iPhone Shortcuts / Android MacroDroid), Wi-Fi, and Bluetooth distance to your desk; zones you set in feet or miles trigger greetings, briefings and protocols.
- **Launch apps and games** by voice: Steam (e.g. Phasmophobia), Epic, Roblox, Store apps, anything in the Start menu — on this PC or your other computers.
- **VPN control** on your desktop (Proton VPN via WireGuard configs) and laptop (WireGuard home tunnel), with timed drops that reconnect themselves.
- **Integrations** (each switchable from HUD, CLI or voice): weather, sports, markets, news, Wikipedia, maps, world & sky, TV, a **2,503-API public catalogue**, RapidAPI, Telegram (chat + voice notes from anywhere), **Discord bot** (anyone types “Edwin -” in your server), phone push (ntfy), Discord/Slack webhooks, email, **Gmail/Calendar/Sheets**, **QuickBooks Online** (read-only; optional invoices/estimates with approval; never moves money), Todoist, GitHub, Home Assistant, any MCP server. See **[INTEGRATIONS.md](INTEGRATIONS.md)**.

**Runs anywhere**
- **Desktop**: own app window or browser tab, starts at login if you like.
- **Server**: systemd/Docker, HTTPS via Caddy/Tailscale/Cloudflare; talk to it from your computer, phone (add to home screen), terminal (`edwin chat`) or Telegram.
- **Nodes** on your other computers for VPN control and presence scanning.

**Easy to extend and update**: one-click updates from the HUD, voice or CLI with automatic backup and rollback; **plugins** (one Python file each — write them, download them, or have Edwin write them with your approval). See **[PLUGINS.md](PLUGINS.md)**.

**Safe by design**: access token on every device; risky actions ask first (sending email, deleting, shell, VPN, locks, QuickBooks documents always ask); privacy lockdown; voiceprints are numbers stored only on your machine; no money-moving code exists anywhere.

---

## Things to say

| | |
|---|---|
| "Edwin, good morning." | Morning briefing: weather, calendar, important mail, reminders, metrics, teams, headlines |
| "What's on tomorrow, and how long's the drive to the 2 o'clock?" | Calendar + maps |
| "Anything important in my inbox? Draft a reply to Mike saying Thursday works." | Gmail (draft, not sent) |
| "Who owes us money? P&L for last quarter." | QuickBooks (read-only) |
| "Track today's sales at 1,240." · "Chart sales this month." | Tracking |
| "Watch Bitcoin every 30 minutes and tell me if it drops under 50k." | Watcher + alert |
| "When I get home, remind me to take the trash out." | Location reminder |
| "Launch Phasmophobia." · "Open Roblox on the desktop." · "Close Chrome." | Apps & games |
| "Connect the desktop to Proton Switzerland." · "Drop the laptop's home VPN for 20 minutes." | VPN |
| "Research the best mini-split brands for a 1,200 sq ft shop." | Cited research report |
| "Make an audio overview of that." | Two-voice podcast |
| "Build me a quote calculator for mowing jobs." | Artifact on the HUD |
| "Engage the house party protocol." | Your own protocol |
| "Switch to the Tutor persona." | Persona |
| "Lockdown." | Mics off, owner only |
| "Run diagnostics." | Self-check |

---

## Project layout

```
New Edwin/
├─ Install-Edwin.bat / Install-Edwin.command / install.sh   one-click installers (Desktop · Server · Node)
├─ Start-Edwin.bat                                          launch on Windows
├─ INSTALL.md · INTEGRATIONS.md · JARVIS_RESEARCH.md        guides and research
├─ Dockerfile · docker-compose.yml · deploy/                server deployment (systemd, Caddy)
├─ node.json.example · .env.example
├─ scripts/   install.ps1 · install.sh · build_exe.ps1 · build_api_catalog.py
├─ tests/     unit tests + end-to-end test against a mock Claude API
└─ edwin/
   ├─ agent.py        Claude tool-use loop (streaming, server tools, pause_turn, confirmations, compaction)
   ├─ app.py          wires everything together
   ├─ server.py       FastAPI HTTP + WebSocket API, OAuth callbacks, webhooks
   ├─ prompts.py      persona + per-turn situational context
   ├─ voice/          speech-to-text (Whisper), text-to-speech, voiceprints (sherpa-onnx), voice pipeline
   ├─ presence.py     GPS/Wi-Fi/Bluetooth presence, zones, transitions
   ├─ node.py · nodes.py   device agents (VPN) local and remote
   ├─ scheduler.py    reminders, tasks, watchers, monitors, alerts
   ├─ tools/          every power Edwin has (80+ tools)
   ├─ integrations.py catalogue of switchable integrations
   ├─ data/           public API catalogue + setup guides
   └─ web/            the HUD (no build step)
```

## Command line

```
edwin                         start Edwin and open the HUD
edwin serve [--app|--open]    start (own window / browser)
edwin chat [--server URL --token T]   chat in the terminal
edwin setup [--mode desktop|server|node]
edwin doctor                  check the installation
edwin token                   show the access token / login link
edwin settings get|set KEY VALUE
edwin integrations list|enable|disable|info NAME
edwin apis verify|search|stats|rebuild
edwin people list|add NAME --role owner|member|guest
edwin node --server URL --token T --name laptop [--ble]
edwin update [--zip FILE | --url URL | --rollback]
edwin plugin list | new NAME | install FILE_OR_URL | remove NAME
```

## Tests

```
python tests/test_units.py     # wake word, speech chunking, scheduling, presence maths, voiceprints, XSS safety
python tests/test_e2e.py       # full server + websocket + agent loop against a mock Claude API
```

## Requirements

Python 3.10+ (installed for you), an Anthropic API key (platform.claude.com — billed per use, separate from claude.ai subscriptions), a modern browser. Optional: microphone, Bluetooth, NVIDIA GPU (faster speech recognition).
