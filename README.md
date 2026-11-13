<h1 align="center">The E.D.W.I.N. Protocol</h1>

<p align="center">
  <img src="docs/assets/edwin-banner.png" alt="The E.D.W.I.N. Protocol — Edwin, your personal AI assistant" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version%201.21-8fe3ff?style=for-the-badge" alt="version 1.21"> <img src="https://img.shields.io/badge/Python%203.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+"> <img src="https://img.shields.io/badge/Windows%20%C2%B7%20Mac%20%C2%B7%20Linux-0b2233?style=for-the-badge" alt="Windows · Mac · Linux"> <img src="https://img.shields.io/badge/Powered%20by%20Claude-D97757?style=for-the-badge&logo=claude&logoColor=white" alt="Powered by Claude">
</p>

<p align="center">
  <b>Edwin is a personal AI butler that lives on your own computer.</b><br>
  He listens for his name, knows who's talking, answers in a natural voice, makes real phone calls,<br>
  runs your day, your home and your business, and shows it all on a holographic HUD.
</p>

<p align="center">
  <a href="INSTALL.md"><b>Install</b></a> ·
  <a href="#-what-edwin-can-do"><b>Features</b></a> ·
  <a href="#-works-with"><b>Integrations</b></a> ·
  <a href="#-things-to-say"><b>Things to say</b></a> ·
  <a href="LOCAL_AI.md"><b>Local AI</b></a> ·
  <a href="PLUGINS.md"><b>Plugins</b></a> ·
  <a href="DEVELOPMENT.md"><b>Develop</b></a>
</p>

<p align="center">
  <img src="docs/assets/hud.png" alt="Edwin's HUD: systems, presence, contacts, monitor and chat" width="100%">
</p>

---

## ⚡ Download the app

| Windows 10 / 11 | Ubuntu · Debian · Mint · Pop!_OS | Any Linux |
|:---:|:---:|:---:|
| **[The-EDWIN-Protocol-Setup.exe](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/The-EDWIN-Protocol-Setup.exe)** | **[the-edwin-protocol_all.deb](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/the-edwin-protocol_all.deb)** | **[The-EDWIN-Protocol-Linux.run](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/The-EDWIN-Protocol-Linux.run)** |
| Double-click it and follow the steps | Double-click it (or `sudo apt install ./the-edwin-protocol_all.deb`), then open it from your apps | `chmod +x` it, then run it |

Every installer gets Python and Edwin's libraries for you (a few minutes, needs internet), adds **The E.D.W.I.N. Protocol** to your Start menu or apps, and opens it. Running a newer installer later updates Edwin and keeps your settings, memories and passwords. All versions: **[Releases](https://github.com/Silewis37/the-edwin-protocol-releases/releases)**.

**From the source code instead:** Windows: double-click **`Install-Edwin.bat`** · Mac: right-click **`Install-Edwin.command`** → Open · Linux / server: `./install.sh`. Full walkthrough: **[INSTALL.md](INSTALL.md)**.

**Programming Edwin yourself:** the **`development`** branch installs as a separate copy next to your normal one (own data, port 8751, "(Dev)" shortcuts). See **[DEVELOPMENT.md](DEVELOPMENT.md)**, and **[DEVELOPER_CHECKLIST.md](DEVELOPER_CHECKLIST.md)** before merging into `main`.

---

## ✨ What Edwin can do

<table>
<tr>
<td width="33%" valign="top">

### 🎙️ Voice
- Wake word, push-to-talk or hands-free conversation
- **Knows who's speaking**: each person gets their own memories, contacts and permissions
- Natural neural voices, starts talking in about a second
- Meeting mode (transcript → summary and action items) and dictation
- Clap twice to wake him from standby
- **Call him anything**: Jarvis, Friday, Orion… Each person can even have their own name for him

</td>
<td width="33%" valign="top">

### 📞 Calls & texts
- **Calls businesses for you** and reports back, even **in Spanish or 20 other languages** (English captions on the HUD)
- **Text him** from your phone; he texts back, reads photos, and passes on messages from strangers
- **Screens unknown callers**: Pick up, Take a message or Block from a live card
- **Call notes** with to-dos after every call
- **Answers his own number**: family, partner and staff each get their own access, checked by number, PIN or voice

</td>
<td width="33%" valign="top">

### 🧠 Brains
- Claude for real thinking, with **Deep** and **Research** modes
- **Local AI** with Ollama: run free and private on your own hardware, with Claude for the heavy lifting
- Web search with sources, his own browser, Python, files, charts
- **Modes & agents**: Coding (Forge), Business (Ledger), Research (Atlas), Home (Hearth) or your own, each with its own name, instructions, tools, AI and **reactor colour**. Your 3 most recent agents stand around the main reactor; tap one, or just call it: *"Forge, run the tests"*
- **Missions board**: give Edwin a longer job (*"research heat pumps and give me a shortlist"*, *"go through this week's invoices and draft follow-ups"*) and he works on it in the background, step by step. Watch each step, answer his questions, steer him mid-way, pause, stop or open the conversation and take over. Risky actions still ask for your approval
- **Forward to Edwin**: drop or paste a screenshot, photo or text into the HUD, share from your Android phone, or forward an email to *you+edwin@gmail.com*. Edwin finds the events, reminders, contacts and notes in it and adds each one with a tap (or automatically)
- **Agents everywhere**: each agent has its **own app page** (`/agent/forge`, install it like its own app), and on **Discord one bot speaks as every agent**, each under its own name and icon (`Forge - …`, or give an agent its own channel). Agents hand work to each other, and none of it changes the agent active on your HUD
- **Live vision**: keep your camera or screen open and just talk about what he sees
- **Memory you can see**: edit or forget anything, tidied up every night
- Every reply labelled with the AI that wrote it

</td>
</tr>
<tr>
<td valign="top">

### 📍 Where everyone is
- Track phones **anywhere in the world**, like Life360 but private (OwnTracks)
- Live map, named places, arrive/leave alerts
- "Where's my phone?" · "Where was I yesterday?"
- Wi-Fi and Bluetooth presence at home: welcome-home greetings

</td>
<td valign="top">

### 🔐 Passwords & contacts
- **Password vault** per person, encrypted on your machine
- "Log me in to Netflix": he types it into the window you're using after **Windows Hello** or a **webcam face check**
- His AI never sees your passwords
- Personal contact lists that follow whoever's speaking

</td>
<td valign="top">

### 🗓️ Your day & business
- Gmail, Calendar and Sheets across **several Google accounts**
- **QuickBooks** reports (read-only; it can never move money)
- Reminders, lists, tracking with charts, price and website watchers
- **Route planning**: several stops in the best order, when to leave, and a **Google Maps link** he can text or email you ("plan a route to Lowe's, the bank and Costco and text it to me")
- **Saved addresses** for everyone in the house: "save this address as the shop", "save where I am as Grandma's", then "text me directions to Mom's" (contacts' addresses work too)
- **Morning brief** waiting on the HUD: calendar, weather, overnight mail, texts and calls, one-tap suggestions
- **Automations**: "whenever my bank emails me, summarise it and text me" · "if it'll rain tomorrow, tell everyone at 7" · "when Ana leaves work, turn on the porch light"
- **Protocols**: welcome home, diagnostics, situation report, your own

</td>
</tr>
<tr>
<td valign="top">

### 🖥️ Your computers
- Launch apps and games by voice: Steam, Epic, Roblox, anything
- Switch VPNs on your desktop and laptop
- Control the smart home with Home Assistant
- Live system monitor on the HUD

</td>
<td valign="top">

### 📱 Anywhere
- Add the HUD to your **iPhone or Android** home screen
- **Make the HUD yours**: 7 colour themes or any colour, fonts, size, reactor style, layout, drag panels around, your own quick buttons; a different look for each person
- **Widgets** for every integration: weather, stocks, crypto, sports, headlines, agenda, inbox, Todoist, lists, Home Assistant, calls & texts, QuickBooks, GitHub, TV, local AI, security, or any read-only tool
- Telegram, Discord bot, push notifications
- Secure remote access with Tailscale, kept on automatically
- Desktop app, server or Docker

</td>
<td valign="top">

### 🛡️ Safe by design
- Risky actions always ask first
- **Security center**: keys and sign-ins encrypted on disk, a full action log, one-switch **lockdown**
- Web pages, emails and texts are treated as data, so hidden instructions in them are ignored
- Access token on every device; per-person access rules
- Voiceprints and face prints stay on your machine
- One-click updates with automatic backup and rollback

</td>
</tr>
</table>

---

## 🔌 Works with

**🧠 AI**<br>
<img src="https://img.shields.io/badge/Claude-D97757?style=for-the-badge&logo=claude&logoColor=white" alt="Claude"> <img src="https://img.shields.io/badge/Anthropic-191919?style=for-the-badge&logo=anthropic&logoColor=white" alt="Anthropic"> <img src="https://img.shields.io/badge/Ollama%20%28local%20AI%29-1c1c1c?style=for-the-badge&logo=ollama&logoColor=white" alt="Ollama (local AI)"> <img src="https://img.shields.io/badge/OpenAI%20voices-412991?style=for-the-badge" alt="OpenAI voices"> <img src="https://img.shields.io/badge/ElevenLabs-1c1c1c?style=for-the-badge&logo=elevenlabs&logoColor=white" alt="ElevenLabs">

**📧 Google**<br>
<img src="https://img.shields.io/badge/Gmail-EA4335?style=for-the-badge&logo=gmail&logoColor=white" alt="Gmail"> <img src="https://img.shields.io/badge/Google%20Calendar-4285F4?style=for-the-badge&logo=googlecalendar&logoColor=white" alt="Google Calendar"> <img src="https://img.shields.io/badge/Google%20Sheets-34A853?style=for-the-badge&logo=googlesheets&logoColor=white" alt="Google Sheets">

**💼 Business**<br>
<img src="https://img.shields.io/badge/QuickBooks-2CA01C?style=for-the-badge&logo=quickbooks&logoColor=white" alt="QuickBooks"> <img src="https://img.shields.io/badge/Todoist-E44332?style=for-the-badge&logo=todoist&logoColor=white" alt="Todoist"> <img src="https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white" alt="GitHub">

**💬 Messaging**<br>
<img src="https://img.shields.io/badge/Telegram-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram"> <img src="https://img.shields.io/badge/Discord-5865F2?style=for-the-badge&logo=discord&logoColor=white" alt="Discord"> <img src="https://img.shields.io/badge/Slack-4A154B?style=for-the-badge" alt="Slack"> <img src="https://img.shields.io/badge/ntfy%20push-317F6F?style=for-the-badge&logo=ntfy&logoColor=white" alt="ntfy push">

**📞 Phone**<br>
<img src="https://img.shields.io/badge/Twilio-F22F46?style=for-the-badge" alt="Twilio"> <img src="https://img.shields.io/badge/SignalWire-044EF4?style=for-the-badge" alt="SignalWire"> <img src="https://img.shields.io/badge/OwnTracks%20location-3E8CC4?style=for-the-badge" alt="OwnTracks location"> <img src="https://img.shields.io/badge/OpenStreetMap-7EBC6F?style=for-the-badge&logo=openstreetmap&logoColor=white" alt="OpenStreetMap">

**🏠 Home & remote**<br>
<img src="https://img.shields.io/badge/Home%20Assistant-18BCF2?style=for-the-badge&logo=homeassistant&logoColor=white" alt="Home Assistant"> <img src="https://img.shields.io/badge/Tailscale-242424?style=for-the-badge&logo=tailscale&logoColor=white" alt="Tailscale"> <img src="https://img.shields.io/badge/Cloudflare-F38020?style=for-the-badge&logo=cloudflare&logoColor=white" alt="Cloudflare"> <img src="https://img.shields.io/badge/WireGuard-88171A?style=for-the-badge&logo=wireguard&logoColor=white" alt="WireGuard"> <img src="https://img.shields.io/badge/Proton%20VPN-6D4AFF?style=for-the-badge&logo=protonvpn&logoColor=white" alt="Proton VPN">

**🎮 Apps & games**<br>
<img src="https://img.shields.io/badge/Steam-1b2838?style=for-the-badge&logo=steam&logoColor=white" alt="Steam"> <img src="https://img.shields.io/badge/Epic%20Games-313131?style=for-the-badge&logo=epicgames&logoColor=white" alt="Epic Games"> <img src="https://img.shields.io/badge/Roblox-1c1c1c?style=for-the-badge&logo=roblox&logoColor=white" alt="Roblox">

**💻 Runs on**<br>
<img src="https://img.shields.io/badge/Windows-0078D4?style=for-the-badge" alt="Windows"> <img src="https://img.shields.io/badge/macOS-1c1c1c?style=for-the-badge&logo=apple&logoColor=white" alt="macOS"> <img src="https://img.shields.io/badge/Linux-1c1c1c?style=for-the-badge&logo=linux&logoColor=white" alt="Linux"> <img src="https://img.shields.io/badge/Ubuntu-E95420?style=for-the-badge&logo=ubuntu&logoColor=white" alt="Ubuntu"> <img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" alt="Docker"> <img src="https://img.shields.io/badge/iPhone-1c1c1c?style=for-the-badge&logo=apple&logoColor=white" alt="iPhone"> <img src="https://img.shields.io/badge/Android-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android">

<sub>Plus weather, sports, markets, news, Wikipedia, maps, TV listings, a 2,500-API public catalogue, RapidAPI, any MCP server, and plugins you write yourself (or ask Edwin to write). Details: <a href="INTEGRATIONS.md">INTEGRATIONS.md</a>. Product names and logos are trademarks of their owners and are shown only to indicate compatibility; Edwin isn't affiliated with or endorsed by them.</sub>

---

## 💬 Things to say

| Say | Edwin… |
|---|---|
| *"Edwin, good morning."* | gives your briefing: weather, calendar, important mail, reminders, headlines |
| *"Call Luigi's and book a table for three at seven."* | rings the restaurant, talks to them, reports back |
| *"Whenever my bank emails me, summarise it and text me."* | creates an automation that runs on its own |
| *(text)* "What's on my calendar tomorrow?" | texts you back from his own number |
| *"Where's Jess?"* · *"Where was I yesterday afternoon?"* | checks the live map and location history |
| *"Log me in to Netflix."* | confirms it's you, then types the login |
| *"Anything important in my inbox? Draft a reply to Mike."* | reads Gmail and writes a draft (never sends without asking) |
| *"Who owes us money? P&L for last quarter."* | pulls QuickBooks reports |
| *"Track today's sales at 1,240."* · *"Chart sales this month."* | logs and charts any number |
| *"When I get home, remind me to take the trash out."* | sets a location-based reminder |
| *"Launch Phasmophobia."* · *"Drop the laptop's VPN for 20 minutes."* | runs your computers |
| *"Research the best mini-split for a 1,200 sq ft shop."* | writes a cited research report |
| *"Run diagnostics."* · *"Standby."* · *"Lockdown."* | checks himself, sleeps, or locks down |

---

## 💵 What it costs to run

| Piece | Cost |
|---|---|
| Edwin itself | Installed on your own computer |
| Claude (Anthropic API) | Pay as you go, usually cents a day; set a daily cap in Settings |
| Local AI (Ollama) | **Free**, on your own hardware |
| Voice, location, remote access, Telegram, Discord | **Free** |
| Phone line (SignalWire or Twilio) | About **$1.75–3 a month** |

---

<details>
<summary><b>🧰 Command line</b></summary>

```
edwin                         start Edwin and open the HUD
edwin serve [--app|--open]    start (own window / browser)
edwin chat [--server URL --token T]   chat in the terminal
edwin setup [--mode desktop|server|node]
edwin doctor                  check the installation
edwin token                   show the access token / login link
edwin settings get|set KEY VALUE
edwin integrations list|enable|disable|info NAME
edwin people list|add NAME --role owner|member|guest
edwin node --server URL --token T --name laptop [--ble]
edwin ollama recommend|status|pull|use
edwin update [--zip FILE | --url URL | --rollback]
edwin plugin list | new NAME | install FILE_OR_URL | remove NAME
```
On Windows, run these from your Edwin folder as `.venv\Scripts\python -m edwin …`, or use Settings in the HUD.
</details>

<details>
<summary><b>🗂️ Project layout</b></summary>

```
├─ Install-Edwin.bat / .command / install.sh   one-click installers (desktop · server · node)
├─ INSTALL.md · INTEGRATIONS.md · LOCAL_AI.md · PLUGINS.md · DEVELOPMENT.md
├─ Dockerfile · docker-compose.yml · deploy/   server deployment (systemd, Caddy)
├─ tests/                                       unit and end-to-end tests
└─ edwin/
   ├─ agent.py · local_llm.py    Claude and local-AI tool loops
   ├─ server.py · app.py         HTTP + WebSocket API, wiring
   ├─ voice/                     speech recognition, voices, voiceprints
   ├─ phone.py                   phone calls (Twilio / SignalWire)
   ├─ presence.py · locations.py home presence and worldwide location
   ├─ access.py · vault.py · faceid.py · contacts.py   people, permissions, passwords, contacts
   ├─ tools/                     everything Edwin can do (100+ tools)
   └─ web/                       the HUD (no build step)
```
</details>

<details>
<summary><b>🧪 Tests</b></summary>

```
python tests/test_e2e.py      # full server + websocket + agent loop against a mock Claude API
python tests/test_units.py    # wake word, speech chunking, scheduling, presence maths, voiceprints
```
Every feature has its own test in `tests/` (phone, location, vault, access, local AI, tunnel…).
</details>

<details>
<summary><b>📋 Requirements</b></summary>

Python 3.10+ (installed for you), an Anthropic API key from platform.claude.com (billed per use, separate from claude.ai subscriptions; optional in local-only mode), and a modern browser. Optional: microphone, webcam, Bluetooth, an NVIDIA GPU (faster speech recognition and local AI).
</details>

<p align="center"><sub>© 2026 Silewis37. All rights reserved.</sub></p>
