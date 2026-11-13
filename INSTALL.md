# Installing The E.D.W.I.N. Protocol — the complete guide

> **Quickest way:** download the app — **Windows:** [The-EDWIN-Protocol-Setup.exe](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/The-EDWIN-Protocol-Setup.exe) · **Ubuntu/Debian:** [the-edwin-protocol_all.deb](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/the-edwin-protocol_all.deb) · **any Linux:** [The-EDWIN-Protocol-Linux.run](https://github.com/Silewis37/the-edwin-protocol-releases/releases/latest/download/The-EDWIN-Protocol-Linux.run). Open it and follow the steps; setup (your Claude key or Local AI, your voice) then continues inside the app. The sections below cover installing from the source code and every optional extra.
>
> *Windows may show "Windows protected your PC" because the installer isn't code-signed: click **More info → Run anyway**.* **Second PC or laptop?** On the Windows Setup's *How will this PC use Edwin?* page choose **Link this PC to my main Edwin (node)** and enter your main Edwin's address and access token (section 16). The app installs for your user only (no admin needed) into `%LOCALAPPDATA%\Programs\The EDWIN Protocol`; uninstall it from **Settings → Apps** (it asks whether to keep your data). On Linux the program goes to `/opt/the-edwin-protocol` (.deb) and your copy and data to `~/.local/share/the-edwin-protocol`.

This guide assumes you've never installed a programming language before. Follow it top to bottom the first time. Every later section (phones, Google, QuickBooks, VPN, servers) is optional and can be done whenever you like.

**Time needed:** about 15 minutes for the basic install, plus 5–10 minutes for each extra you add.

---

## Contents

1. [What you need](#1-what-you-need)
2. [Get your Claude API key](#2-get-your-claude-api-key)
3. [Install on Windows](#3-install-on-windows)
4. [Install on a Mac](#4-install-on-a-mac)
5. [Install on Linux](#5-install-on-linux)
6. [First run: meet Edwin](#6-first-run-meet-edwin)
7. [Teach Edwin your voice (and your family's)](#7-teach-edwin-your-voice)
8. [Phones: presence, distance and "welcome home"](#8-phones-presence-distance-and-welcome-home)
9. [VPN control: Proton VPN on the desktop, WireGuard on the laptop](#9-vpn-control)
   - [Launching apps and games](#9b-launching-apps-and-games)
10. [Gmail, Google Calendar and Google Sheets](#10-gmail-google-calendar-and-google-sheets)
11. [QuickBooks Online](#11-quickbooks-online)
12. [Talk to Edwin from anywhere: Telegram and phone alerts](#12-talk-to-edwin-from-anywhere)
13. [Smart home: Home Assistant](#13-smart-home-home-assistant)
14. [Running Edwin on a server](#14-running-edwin-on-a-server)
    - [Local AI with Ollama](#14b-local-ai-with-ollama-your-own-server)
15. [HTTPS: why the microphone needs it, and three free ways to get it](#15-https)
16. [Edwin nodes: your other computers](#16-edwin-nodes)
17. [Updating, plugins, backing up, uninstalling](#17-updating-backing-up-uninstalling)
18. [Troubleshooting](#18-troubleshooting)
19. [What it costs](#19-what-it-costs)
20. [Security notes](#20-security-notes)

---

## 1. What you need

| | Needed? | Notes |
|---|---|---|
| A computer running Windows 10/11, macOS 12+, or Linux | Yes | 8 GB RAM is plenty. Any computer from the last ~6 years works. |
| An internet connection | Yes | Edwin's thinking happens in Claude, in the cloud. |
| An Anthropic API key | Yes | Section 2. Pay-as-you-go, typically a few dollars a month. |
| A microphone and speakers | For voice | A laptop's built-in mic works. A USB conference mic or headset is better in a noisy room. |
| Chrome, Edge, or Safari | Yes | The HUD (Edwin's screen) runs in your browser, or in its own app window. |
| Python | **No — the installer gets it for you** | If you already have Python 3.10 or newer, the installer uses it. |

> **Your claude.ai subscription (Pro/Max) can't power Edwin.** Anthropic's rules only allow subscriptions inside Anthropic's own apps. Standalone programs like Edwin use an API key, which is billed separately by usage. Edwin shows your daily spend as its "Power" meter so there are no surprises.

---

## 2. Get your Claude API key

1. Go to **platform.claude.com** and sign in (or sign up — it's a separate account from claude.ai, but you can use the same email).
2. Open **Billing** → add a payment method → buy a small amount of credit to start ($10 lasts most people a long time). Optional but smart: set a **monthly spend limit** on the same page.
3. Open **API keys** → **Create key** → name it "Edwin" → **copy the key**. It starts with `sk-ant-`. You'll only see it once, so paste it somewhere safe for a minute.
4. Keep it private: anyone with this key can spend your credit. Edwin stores it only on your computer.

---

## 3. Install on Windows

1. Download Edwin and unzip it somewhere permanent, e.g. `C:\Edwin` or `Documents\New Edwin`.
   *Don't run it from inside the zip file — right-click the zip → **Extract All** first.*
2. Open the folder and **double-click `Install-Edwin.bat`**.
3. Windows may show **"Windows protected your PC"** (SmartScreen). This appears for any script that isn't from a big publisher. Click **More info → Run anyway**.
4. Choose your install type:
   - **1 Desktop** — Edwin lives on this PC. Choose this for your main computer.
   - **2 Server** — always-on Edwin that other devices connect to (see section 14).
   - **3 Node** — this PC lets a *remote* Edwin control its VPN and scan for your phones (section 16).
5. The installer now:
   - installs **Python 3.12** if you don't have it (using Windows' built-in `winget`, or python.org's installer),
   - creates a private Python environment in the `.venv` folder (nothing is installed system-wide),
   - installs Edwin's libraries, the voice engines, and the Chromium browser engine Edwin uses to browse,
   - asks for your **API key** (paste it — the screen won't show it as you paste; that's normal), your name, how Edwin should address you, and your city.
6. It creates an **Edwin** shortcut on your desktop and in the Start menu, and asks whether to start Edwin when you log in.
7. Say **Y** to "Launch Edwin now?". Edwin opens in its own window.

**Optional — a real `Edwin.exe`:** after installing, open PowerShell in the Edwin folder and run
`powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1`. You'll get `Edwin.exe` with an arc-reactor icon you can pin to the taskbar. (It's a launcher; the shortcut does the same thing.)

**If "Python installed but not found yet" appears:** close the window and double-click `Install-Edwin.bat` again — Windows needs a fresh window to see newly installed programs.

---

## 4. Install on a Mac

1. Download Edwin and unzip it, e.g. into your **Applications** or **Documents** folder.
2. **Right-click `Install-Edwin.command` → Open** (right-click is needed the first time, because the file isn't from the App Store). Click **Open** in the warning.
   - If macOS refuses entirely: open **System Settings → Privacy & Security**, scroll down, click **Open Anyway**.
3. Choose **1 Desktop** (or 2/3 as described above).
4. If you don't have Python 3.10+, the installer installs **Homebrew** (Apple's most popular free package manager) and Python. Homebrew may ask for your Mac password — type it and press Enter (it won't show as you type).
5. Answer the setup questions (API key, name, city).
6. You get **~/Applications/Edwin.command** — drag it to your Dock. Optionally Edwin starts at login.
7. The first time Edwin listens, macOS asks for **microphone permission** for your browser — click **Allow**. For Bluetooth phone distance, macOS will ask for **Bluetooth permission** for Terminal/Python — allow it.

---

## 5. Install on Linux

```bash
cd ~/Downloads/New\ Edwin      # wherever you unzipped it
./install.sh                   # or: ./install.sh desktop | server | node
```

The installer uses `apt`, `dnf` or `pacman` to get Python if needed (it will ask for your password via `sudo`), installs `ffmpeg` and browser dependencies, adds Edwin to your applications menu, and can start it at login with a systemd user service.

---

## 6. First run: meet Edwin

When Edwin opens you'll see the **HUD**:

- **Center:** the arc reactor. It glows ice-blue when listening, turns gold while thinking, and pulses with Edwin's voice when speaking. Click it to start listening or to interrupt him.
- **Locations map** (center, once a phone sends GPS through OwnTracks): where everyone is, named places and today's route.
- **Left:** Presence (your phones), Power (today's spend vs. budget), Tracking (any numbers you track), Coming up (reminders and scheduled jobs).
- **Right:** the conversation, with every tool Edwin uses shown as it happens, plus sources.
- **Bottom:** listening modes, the mic button, and the message box.

### Listening modes

| Mode | What it does |
|---|---|
| **Off** | Mic off. You can still type. |
| **Wake word** | Always listening for "**Edwin**". Say "Edwin, what's the weather?" or just "Edwin" and wait for "Yes, sir?". After he answers you can reply without the wake word for a few seconds. |
| **Push to talk** | Hold the mic button, or hold **Space**, while you speak. |
| **Conversation** | Hands-free: everything you say goes to Edwin. Good when you're alone. |
| **Meeting** | Silently transcribes everyone (with names, if their voices are trained). Press **Finish** and Edwin writes a summary with decisions and action items. |
| **Dictate** | Turns speech into text you can copy into anything. |

Click a mode once — your browser will ask for microphone permission. Allow it.

### Things to try

- "Edwin, good morning." → runs the **morning briefing**.
- "What's the weather this weekend?"
- "Did the Panthers win?" · "When do the Hurricanes play next?"
- "How's the market?" · "Chart Apple for six months."
- "Track my weight at 182." · "Show me my weight this month."
- "Remind me at 3 to call the office." · "When I get home, remind me to take out the trash."
- "Add eggs and coffee to the shopping list."
- "Research the best standing desks under $500." (or press **Research** first for a full cited report)
- "Build me a mortgage calculator." (Edwin makes an interactive artifact on the HUD)
- "Make an audio overview of that report."
- "Run diagnostics."
- "Switch to the Tutor persona."
- "Stop." — interrupts Edwin any time, no wake word needed.

### The tray icon (hidden icons, bottom-right)

On Windows (and the Mac menu bar) Edwin shows an **arc-reactor icon** in the hidden-icons area. It's his watchdog: it keeps Edwin running in the background and **restarts him automatically if he ever crashes** (you get a notification when it does).

| Icon colour | Meaning |
|---|---|
| Blue | Running |
| Gold | Starting / restarting |
| Grey | Running, microphones muted (privacy) |
| Red | Down — right-click → View log |

Hover to see status and today's spend. Right-click for **Open Edwin · Mute all microphones · Restart Edwin · View log · Start at login · Quit Edwin**. Closing Edwin's window does **not** stop him — use **Quit Edwin** in the tray menu. To keep the icon always visible: Windows Settings → Personalization → Taskbar → Other system tray icons → Edwin **On**.

You can also watch your **Ubuntu server** from your desktop: `edwin tray --server https://your-server --token YOUR_TOKEN` shows a second icon for the server.

### Choosing microphones and speakers

Settings → **Voice** → *This device's microphone and speakers*: pick the **microphone** and the **speaker/headset** Edwin uses on this computer, press **Test microphone** (a bar shows your level) and **Test speaker**, and adjust **Listening sensitivity** (lower it if TV or music triggers him, raise it if he misses quiet speech). Echo cancellation, noise suppression and automatic gain can be switched here too. These are saved per computer/browser, so your desktop and laptop can use different mics. If the chosen mic is unplugged, Edwin falls back to the default and tells you.

**Audio interfaces (Maono ProStudio, Focusrite Scarlett, Behringer UMC…).** These show up as one stereo device ("MIC In 1/2") with input 1 on the left and input 2 on the right. Browsers' voice processing keeps only input 1, so a mic on input 2 sounds silent. Edwin detects interfaces and, on **Automatic**, listens to whichever input is louder. You can also pick **Audio interface input → Input 1 / Input 2 / Mix** yourself.

**Edwin hears himself through speakers (talks to himself, or replies to his own words).** Interface inputs 2, Mix and Automatic use the raw signal, so the browser can't cancel Edwin's voice. Since 1.2.12 Edwin handles this himself:
- *Settings → Voice → While Edwin is speaking* = **Automatic**: he stops listening while he talks, plus a moment afterwards for the room echo, whenever echo cancellation is off. Interrupt him with the Stop button, a click on the reactor, or push-to-talk.
- He also ignores anything he hears that matches what he just said.
- If your mic is on **Input 1**, choose *Audio interface input → Input 1*: that keeps the browser's echo cancellation, so you can still interrupt him by voice.
- Headphones avoid the problem entirely. Then choose **Keep listening**.

**The bar doesn't move but push-to-talk works.** Update to 1.2.3 or later. Older versions had a capture bug that made the level meter and wake-word detection ignore every microphone.

**Desktop icon.** Updates refresh the Edwin shortcut to the blue arc-reactor icon automatically. To do it by hand, run `.venv\Scripts\edwin shortcuts` (add `--create` to make a missing desktop/Start-menu shortcut).

### Standby

Standby keeps Edwin running but quiet. He ignores everything he hears except the wake-up phrase, speaks no announcements, and holds them for later. Reminders still pop up silently on screen and phone pushes still go out. Room conversation never reaches Claude, so standby costs nothing.

| To… | Do |
|---|---|
| Go on standby | Say "Edwin, standby" (or "go to standby", "go to sleep", "that's all for now"), press the **power button** at the top right of the HUD, use tray icon → **Standby**, or run `edwin standby on` |
| Wake him | Say "Edwin, wake up" (or "I'm back", "resume", "come back online"), press the power button again, type a message, use push-to-talk, tray → Standby, or `edwin standby off` |

**Clap to wake.** On standby, **two quick claps** (about half a second apart) wake him too. Three or more claps, music, speech and typing are ignored. To make him better at picking out *your* claps: Settings → **Voice** → *Clap to wake* → **Train my claps**, then clap twice, pause, and repeat four times. **Test double clap** checks it, and **Reset** goes back to the general settings. If he misses claps, raise *Listening sensitivity*; if he wakes by himself, lower it. Training is saved per computer and mic. Turn clap waking off in Settings → General → Standby. **Not working?** Press **Clap monitor** and clap twice. It lists every sharp sound with ✓ or the reason it didn't count (too quiet, too short, rang on too long, too far apart…). **Record 10 s for tuning** saves `edwin-claps.wav` (exactly what Edwin hears) that you can send for tuning.

When he wakes he says "Back online, sir" and lists what came in while you were away. Arriving home (the *home* presence zone) also wakes him for your welcome home; turn that off in Settings → **General → Wake from standby when I get home**. Voice wake-up needs the mic in **Wake word** (or Conversation) mode.

### If Edwin's window closes or he won't start

Double-click **`Start-Edwin (debug).bat`** in the Edwin folder. It runs him in a visible window that stays open and shows any error. Every start is also logged to `data\edwin.log` (tray → View log). If a library is missing, run `Install-Edwin.bat` again — it repairs the installation.

### Settings

Click the **gear** (top right). Everything is there: General, Voice, People & voices, Presence, Integrations, API catalogue, Computers & VPN, Protocols, Personas, Schedule & alerts, Powers & safety, Advanced. You can also change most settings by asking ("Edwin, switch your voice to Sonia", "Edwin, turn on the sports integration") or from the command line:

```
edwin settings get
edwin settings set tts_voice en-GB-ThomasNeural
edwin integrations list
edwin integrations enable sports
```

(On Windows, run these from the Edwin folder as `.venv\Scripts\edwin ...`, or open the folder in Terminal after running `.venv\Scripts\activate`.)

---

## 7. Teach Edwin your voice

Edwin can tell people apart by voice. Each person gets a **voiceprint**: a mathematical fingerprint of how they sound, computed and stored on your computer only. No audio recordings are kept.

1. **Settings → People & voices.**
2. Add yourself first with role **owner**. Add family/colleagues as **member** (their own memories, most tools) or **guest** (conversation only).
3. Click **Train voice** next to a person. Read the six short phrases, one per take, at your normal distance from the mic. Each take is about 4 seconds.
4. Click **Test** and say anything — Edwin shows who he thinks it is and how sure he is.
5. Repeat for each person. Training with the microphone you'll actually use matters most.

**How it behaves afterwards**

- Edwin greets recognized people by name and keeps **separate memories** for each person.
- Unknown voices are treated as **guests**: they can chat, but can't read your email, calendar, finances or memories, and can't use powerful tools (you can change that in Powers & safety).
- Very short phrases ("yes", "stop") can't be identified by voice, so Edwin assumes it's whoever spoke last on that device.
- Edwin slowly refines voiceprints from confident matches. If he confuses two people, add a few more samples for each, or raise **Match threshold** (Settings → Voice) from 0.50 to 0.55–0.60.

If nobody is enrolled, Edwin runs in **single-user mode**: every voice is treated as the owner.

---

## 8. Phones: presence, distance and "welcome home"

Edwin can know where your phones are and react: "Good evening, sir — welcome home", a morning briefing when you first sit at your desk, a heads-up when you leave ("rain after 4, take an umbrella"), and location reminders ("when I get home…").

He combines three sources per phone:

| Source | Distance it measures | iPhone | Android | Setup |
|---|---|---|---|---|
| **GPS geofence** | How far the phone is from home (feet → miles) | ✔ Shortcuts app | ✔ MacroDroid / Tasker | 5 min per phone |
| **Wi-Fi** | "At home" (on your network) or not | ✔ | ✔ | 2 min |
| **Bluetooth** | Distance to *this computer*, in feet | ⚠ pairing needed, rough | ✔ good | 5 min |

### 8.1 Add the phone

**Settings → Presence → Add a phone.** Give it a name ("Sam's iPhone"), pick the type, and choose its owner. Edwin creates four default **zones**, which you can edit:

| Zone | Within | Source | On arrive | On leave |
|---|---|---|---|---|
| desk | 7 ft | Bluetooth | greet (first time each morning = full briefing) | — |
| room | 20 ft | Bluetooth | — | — |
| home | 500 ft | any | protocol: welcome home | protocol: departure |
| nearby | ~2 mi | GPS | notify ("on the way") | — |

Change distances, add zones (e.g. "office" 300 ft, GPS), and set what happens: `greet`, `protocol:<name>`, `notify`, `say:<text>`, `lock` (mutes the HUD mic when you walk away), or `none`. Each zone has a cool-down so you aren't greeted twice. You can also do it by voice: "Edwin, make a zone called driveway within 100 feet of home that greets me."

**Set your home point:** Settings → General → Location. Your city is enough for rough distances; for accurate geofencing enter your home's **latitude/longitude** (right-click your house in Google Maps → click the coordinates to copy them).

### 8.2 GPS on iPhone (Shortcuts — built in, free)

In Settings → Presence, open your phone's card and **copy its private link** (it looks like `https://…/api/presence/AbC123…`). Keep it private — it's the key.

> Your phone must be able to reach Edwin. At home on Wi-Fi, `http://<your-PC's-IP>:8750` works only if Edwin's host is set to `0.0.0.0`. Away from home it needs the server setup or Tailscale (section 15). The simplest reliable option: install **Tailscale** (free) on the Edwin computer and the phone.

1. Open **Shortcuts** → **Automation** → **+** → **Arrive**.
2. **Location:** choose your home address. **Time:** Any time. Choose **Run Immediately** and turn off "Notify When Run".
3. **Next** → **New Blank Automation** → add action **Get Current Location**.
4. Add action **Get Contents of URL**:
   - URL: paste your private link
   - tap **Show More** → **Method: POST** → **Request Body: JSON**
   - add field `lat` → Number → tap and choose *Current Location → Latitude*
   - add field `lon` → Number → *Current Location → Longitude*
   - add field `event` → Text → `arrive`
5. Save. Repeat with **Leave** and `event` = `leave`.
6. **Distance rings (optional):** add more "Arrive" automations with bigger radius circles (drag the circle on the map, e.g. 2 miles) and `event` = `update`. Edwin computes the exact distance from the coordinates.
7. **Continuous distance (optional):** Automation → **Time of Day** → repeat **Hourly** (or several automations at different times) → same "Get Contents of URL" with `event` = `update`.

### 8.3 GPS on Android (MacroDroid — free)

1. Install **MacroDroid** from the Play Store. Give it location permission "Allow all the time".
2. **Add Macro** → **Trigger: Location → Geofence Trigger** → draw a circle on your home → **Area entered**.
3. **Action: Connectivity → HTTP Request** → Method **POST** → URL: your private link → Content type: `application/json` → Body:
   `{"lat": "{last_loc_lat}", "lon": "{last_loc_long}", "event": "arrive"}` (insert the location values with MacroDroid's **[…] magic text** button).
4. Save. Make a second macro for **Area exited** with `"event": "leave"`.
5. **Continuous distance:** a macro with **Trigger: Regular Interval (15 min)** → **Action: Location → Force Location Update**, then the same HTTP request with `"event": "update"`.

(Tasker, Automate, or the Home Assistant Companion app can do the same thing — anything that can send an HTTP request.)

### 8.3b Track your phone anywhere in the world (OwnTracks, like Life360)

The Shortcuts / MacroDroid steps above tell Edwin when you arrive at or leave home. For **continuous tracking anywhere** (a live map on the HUD, "Where's my phone?", "Where was I yesterday?", and alerts when you get to Work or the Gym), install the free **OwnTracks** app instead (or as well):

1. Give Edwin an https **Public URL** so the phone reaches him from anywhere. On a Windows desktop: install **Tailscale**, sign in, run `tailscale funnel --bg 8750` in PowerShell (enable Funnel at the link it prints the first time), and paste the `https://…ts.net` address it prints into **Settings → General → Public URL**. Set the PC to never sleep when plugged in. Edwin checks every 5 minutes that Tailscale is running and Funnel is on, and starts or switches them back on if not (Settings → General → Server). In the Tailscale tray menu → Preferences, turn on **Run unattended** and **Launch Tailscale at startup** so it survives restarts. Requests through the tunnel still need your access token, except the private phone links.
2. OwnTracks → Settings → **Mode: HTTP**, **URL / Host:** the phone's private link from its card. Leave the username and password empty.
3. Location permission **Always** (iPhone) / **All the time** plus **Battery: Unrestricted** (Android). Choose **Significant changes** mode for low battery use.
4. Add places in **Settings → Presence → Named places** (`Work = 400 Fayetteville St, Raleigh NC, 150`), or say "Edwin, save this spot as the gym".

For more frequent updates, set **How often it updates** on the phone's card (Battery saver, Balanced, Live, or Live for an hour). The phone card shows the full steps for its type. There's nothing to switch on: tracking starts with the first location. History is kept 30 days by default (Settings → Presence). Only track phones whose owners have agreed to it; each person sets up OwnTracks on their own phone. Full guide: `edwin/data/guides/location.md`.

### 8.4 Wi-Fi presence

1. In your router's admin page, give each phone a **reserved IP address** (often called DHCP reservation).
2. On the phone, for your **home Wi-Fi only**, turn off rotating private addresses:
   - iPhone: Settings → Wi-Fi → (i) next to your network → **Private Wi-Fi Address: Fixed** (or Off).
   - Android: Settings → Wi-Fi → your network → Privacy → **Use device MAC**.
3. In Edwin's phone card, enter that IP under **Wi-Fi address** → Save.

Phones sleep their Wi-Fi to save battery, so Edwin waits ~10 minutes of not seeing a phone before deciding it's left (Settings → Presence → "Count as away after"). That's why GPS is the best "left home" signal and Wi-Fi the best "is home" signal.

### 8.5 Bluetooth distance to the computer

Turn on **Settings → Presence → Bluetooth distance**, then **Save**.

- **Android:** Settings → Connected devices → turn Bluetooth on. In Edwin, click **Find Bluetooth devices nearby**, hold your phone next to the computer, and copy the strongest entry's **name** or **address** into the phone card. For the most reliable signal, install a free beacon app (e.g. "Beacon Simulator"), create an **iBeacon**, and paste its UUID into **Bluetooth ID**.
- **iPhone:** iPhones change their Bluetooth address every few minutes for privacy, so they can't be tracked by address. Pair the iPhone with the computer once (computer Bluetooth settings → add device) and use its Bluetooth **name**; distance works while paired and nearby, but it's rougher than Android. GPS + Wi-Fi covers iPhones well.
- **Calibrate:** hold the phone 3 feet (1 m) from the computer and click **Calibrate Bluetooth**. Distances become much more accurate.

Bluetooth needs the radio in the computer running Edwin, or an Edwin **node** at home (section 16) if Edwin is on a server.

---

## 9. VPN control

Edwin can switch VPNs on your computers: "Edwin, connect the desktop to Proton Switzerland", "Edwin, drop the laptop's home VPN for 20 minutes", "Is the laptop on the home VPN?".

**How it stays safe:** each computer lists its VPN profiles in its own file, `node.json` (in a `.edwin` folder inside your user folder). Edwin can only switch the profiles listed there — never run arbitrary commands. Switching asks for your approval (unless you set Powers & safety → Risky actions → Just do it), and only the owner may do it by default.

### 9.1 Create node.json

The installer creates `C:\Users\<you>\.edwin\node.json` (Windows) or `~/.edwin/node.json` (Mac/Linux) if you said yes to VPN control. Open it in Notepad/TextEdit. Example:

```json
{
  "name": "desktop",
  "vpn": [
    { "name": "proton-us-ny", "type": "wireguard", "config": "C:/VPN/proton-US-NY-12.conf", "group": "proton" },
    { "name": "proton-switzerland", "type": "wireguard", "config": "C:/VPN/proton-CH-3.conf", "group": "proton" }
  ]
}
```

- `name` — what you'll call it ("Proton Switzerland" matches `proton-switzerland`).
- `group` — profiles in the same group are exclusive: connecting one disconnects the others.
- Use forward slashes `/` in Windows paths.

After editing, restart Edwin (or the node). **Settings → Computers & VPN** lists profiles with Connect/Disconnect buttons.

### 9.2 Desktop: Proton VPN

The Proton VPN Windows app has no command-line control, so nothing can reliably toggle the app itself. Proton officially supports **WireGuard configuration files**, which Edwin can switch reliably:

1. Install **WireGuard for Windows** from **wireguard.com/install** (free).
2. Sign in at **account.protonvpn.com → Downloads → WireGuard configuration**.
3. Pick **Platform: Windows**, give it a name, choose your options (NetShield, etc.), and pick a server or country → **Create** → **Download** the `.conf` file. Repeat for each server/country you like. (Manual WireGuard configs depend on your Proton plan; if the option isn't there, your plan doesn't include it.)
4. Save the files somewhere permanent, e.g. `C:\VPN\`.
5. Add one profile per file to `node.json` as above.
6. **Disconnect the Proton app** when you use Edwin's profiles (two VPNs at once fight each other). You can still use the Proton app manually whenever you like.
7. **Administrator rights:** WireGuard tunnels on Windows require admin. If you said yes to VPN control during install, the Edwin shortcut and login task run as administrator. If you added VPN later, re-run `Install-Edwin.bat` (choose Desktop) to update the shortcut.

Other VPN apps: use a `custom` profile with the app's own command-line tool (many have one), or `"type": "custom"` with PowerShell commands:
```json
{ "name": "office", "type": "custom", "up": "rasdial \"Office VPN\"", "down": "rasdial \"Office VPN\" /disconnect", "status": "rasdial", "connected_if": "Office VPN" }
```

### 9.3 Laptop: WireGuard back to the house

- **Windows:** in the WireGuard app, select your home tunnel → **Edit** → copy all the text into a file such as `C:\VPN\home.conf` (or use the original `.conf` you imported). Profile: `{ "name": "home", "type": "wireguard", "config": "C:/VPN/home.conf" }`. Needs admin (same as above).
- **Mac (WireGuard App Store app):** profile `{ "name": "home", "type": "wireguard", "tunnel": "home" }` — `tunnel` is the tunnel's name exactly as it appears in the WireGuard app. No admin needed.
- **Linux:** `{ "name": "home", "type": "wireguard", "config": "/etc/wireguard/home.conf" }` and allow `wg-quick` without a password: run `sudo visudo -f /etc/sudoers.d/edwin-wg` and add
  `yourusername ALL=(root) NOPASSWD: /usr/bin/wg-quick`.
  Or import the tunnel into NetworkManager and use `{ "type": "networkmanager", "connection": "home" }`.

> **Important:** if the laptop reaches Edwin *through* the home VPN, turning that VPN off cuts the laptop off from Edwin. Always ask for a temporary drop: "drop the home VPN for 20 minutes". The laptop reconnects on its own when the time is up — the timer runs on the laptop itself.

### 9.4 Who may switch VPNs

Settings → Computers & VPN → **Minimum role**: *Owner only* (default) or *Owner and members*. Guests never can.

---

## 9b. Launching apps and games

Say **"Edwin, launch Steam"**, **"launch Phasmophobia"**, **"open Roblox"**, **"start Discord on the desktop"**, **"close Chrome"**, or **"is Minecraft running?"**.

Edwin scans each computer for what's installed:
- **Steam games** (all your Steam library folders, e.g. Phasmophobia) — launched through Steam
- **Epic Games** titles — launched through the Epic launcher
- **Microsoft Store apps** and everything in the **Start menu** and on the desktop (Roblox Player, Discord, Chrome, Spotify, Office…)
- Mac: everything in Applications · Linux: everything in the app menu

Nicknames and small typos work ("phasmo", "minecraft", "discrod"). If a name matches several apps ("Microsoft"), Edwin asks which one. New installs are picked up automatically within a few hours, or say **"Edwin, rescan my apps"**.

**Where apps open:** on the computer Edwin runs on if it has a screen. If Edwin runs on your **Ubuntu server**, apps open on your desktop through its **Edwin node** (section 16) — so the desktop must be running the node. Set the default in Settings → **Computers & VPN** → *Launch apps on* (e.g. `desktop`), or name it: "launch Roblox on the laptop".

**Browse and launch from the HUD:** Settings → Computers & VPN → *Apps & games* (search, filter games/apps, **Launch**, **Rescan**).

**Safety:** Edwin can only start apps that the scan found — never arbitrary programs or commands. Apps start as you, not as administrator. Closing an app asks first (unsaved work would be lost). By default owners and members may launch apps; guests can't (Settings → Computers & VPN → *Who may launch/close apps*).

## 10. Gmail, Google Calendar and Google Sheets

One-time setup, ~10 minutes, free. You create your own private "app" in Google Cloud so your data goes only between Google and your Edwin.

1. Go to **console.cloud.google.com** and sign in with the Google account you want Edwin to use.
2. Top bar → project picker → **New project** → name it "Edwin" → Create → select it.
3. Menu → **APIs & Services → Library**. Search and **Enable** each of: **Gmail API**, **Google Calendar API**, **Google Sheets API**.
4. Menu → **Google Auth Platform** (older consoles: **OAuth consent screen**) → **Get started**:
   - App name "Edwin", your email as support email → **Audience: External** → your email as contact → Create.
   - **Audience → Test users → Add users** → add your own Gmail address.
5. **Clients → Create client** (older: Credentials → Create credentials → OAuth client ID):
   - **Application type: Web application**, name "Edwin".
   - **Authorized redirect URIs → Add URI:** `http://localhost:8750/api/oauth/google/callback`
     If Edwin runs on a server, also add `https://YOUR-EDWIN-ADDRESS/api/oauth/google/callback`.
   - **Create.** Copy the **Client ID** and **Client secret**.
6. In Edwin: **Settings → Integrations → Gmail, Calendar & Sheets → Setup & settings** → paste both → **Save** → **Connect Google**.
7. Google shows **"Google hasn't verified this app"** — expected, because it's your own private app. Click **Advanced → Go to Edwin (unsafe)** → allow access. You'll see "Google connected".

**Staying connected:** while the app is in *Testing* status, Google expires the connection after 7 days. To avoid reconnecting weekly, go to **Google Auth Platform → Audience → Publish app** (Production). For a personal app you don't need Google's verification; you'll just keep seeing the "unverified" screen whenever you reconnect. If Google won't let you publish, leave it in Testing and press Connect Google again weekly.

**What Edwin can do:** search/read/summarize mail, draft replies (to your Drafts folder), and **send only after you approve each email**; archive/star/mark read (asks first); trash (always asks). View/create/move calendar events (asks first; deleting always asks), find free time. Read and append rows in any Google Sheet you give him the link to.

---

## 11. QuickBooks Online

Read-only by default. Optionally, Edwin can prepare **invoices and estimates (quotes)** — each one is shown to you line by line with the total and must be approved; it's created in QuickBooks but **not emailed**. Edwin has **no ability** to pay bills, move money, record payments, delete, void, or email anything in QuickBooks — that code doesn't exist in Edwin, so no setting or request can turn it on.

### 11.1 Create your free Intuit developer app

1. Go to **developer.intuit.com** → **Sign in** with the same Intuit account you use for QuickBooks.
2. **Dashboard → Create an app → QuickBooks Online and Payments** → name "Edwin" → scope **com.intuit.quickbooks.accounting** (Accounting only).
3. Open the app → **Keys & credentials**:
   - **Development** keys work immediately with a **sandbox** test company (good for trying things safely).
   - **Production** keys (your real books) need the app's details filled in: Intuit asks for an end-user license URL and privacy policy URL, host domain, and a short compliance questionnaire. For a private, internal app you can host two simple pages (a Google Doc published to the web works) stating it's a private tool for your own company.

### 11.2 Connect — Option A (easiest for a desktop install): OAuth Playground

1. In the app's **Keys & credentials (Production)** → **Redirect URIs** → add `https://developer.intuit.com/v2/OAuth2Playground/RedirectUrl` → Save.
2. Go to **developer.intuit.com/app/developer/playground**. Select your app, the **Production** keys, tick **Accounting**, click **Get authorization code**, sign in, and choose your company.
3. Click **Get tokens**. Copy the **Refresh token** and the **Realm ID** (your company ID).
4. In Edwin: Settings → Integrations → QuickBooks → paste the **Client ID** and **Client secret** → Save. Then in the "Alternative" box paste the refresh token and realm ID → **Save**. You should see "QuickBooks connected".

Edwin refreshes the connection automatically from then on.

### 11.3 Connect — Option B (server with https)

Add `https://YOUR-EDWIN-ADDRESS/api/oauth/quickbooks/callback` as a redirect URI, paste the client ID/secret in Edwin, set Settings → General → **Public URL**, then press **Connect QuickBooks**. (Intuit's production keys require https redirect addresses, which is why desktops use Option A.)

### 11.4 Turning on invoice/estimate creation

Settings → Integrations → QuickBooks → tick **Allow creating invoices & estimates (with approval)**. Then: "Edwin, draft an estimate for Acme Landscaping: 12 hours of design at $95 and materials $430." Edwin finds the customer and items, shows you every line and the total, and waits for **Approve**.

Try first with **Environment: sandbox** and Development keys if you want to see how it behaves.

---

## 12. Talk to Edwin from anywhere

### Name your assistant
Call him anything: Jarvis, Friday, Edith, Orion… In **Settings → General**:
- **Assistant name** is what he answers to and calls himself. The HUD, phone greetings and wake word all follow it. Extra wake words go in **Settings → Voice → Wake words** (comma-separated).
- **Software name** (optional) shows in the window title, tray icon and desktop shortcut.
- **Each person can have their own name for him:** People & voices → *Calls the assistant*. If Jess calls him Friday, he answers to "Friday" and is Friday with her, including on the phone.
- By voice: "Change your name to Jarvis" · "Jess calls you Friday".

### Contacts and passwords
- **Contacts:** each person has their own list (Settings → Contacts, or by voice). Edwin shows and uses only the list of whoever he recognises, and none for unknown voices.
- **Passwords:** Settings → Passwords. Set a vault PIN, enroll your face (webcam or photos), import from Chrome or Edge, and pick how each computer confirms it's you (Windows Hello on the laptop, webcam face check on the desktop). Then click a sign-in box and say "Edwin, log me in to Netflix". Edwin's AI never sees the passwords. Full guide: `edwin/data/guides/passwords.md`.

### Edwin as an app on your iPhone or Android (free)
1. Give Edwin an https **Public URL** (Tailscale Funnel; see 8.3b) so the phone reaches him anywhere and allows the microphone.
2. On the computer: **Settings → General → Use Edwin on your phone**. Scan the QR code with the phone's camera.
3. **iPhone:** in Safari → Share (□↑) → **Add to Home Screen**. **Android:** in Chrome → ⋮ → **Add to Home screen / Install app**.
4. Open Edwin from the icon and allow the microphone. You stay signed in.

The QR code contains your access token, so don't share it. Voice works while the app is open; when it's closed, call Edwin's number or use Telegram. (Command-line alternative: in your Edwin folder run `.venv\Scripts\python -m edwin token`.)

### Telegram (free) — chat and voice notes from your phone, no server needed
1. In Telegram, message **@BotFather** → `/newbot` → choose a name and a username ending in `bot` → copy the **token**.
2. Edwin → Settings → Integrations → Telegram → paste the token → Save → switch it on.
3. Message your new bot anything. Edwin replies with your **chat ID** and shows a notification. Paste that number into **Allowed chat IDs** → Save.
4. Now text or send **voice notes** to your bot; Edwin answers there. Only chat IDs on the list are allowed. Urgent alerts are also sent to you on Telegram.

### Real phone calls (≈ $1.75 a month)
Edwin gets his own phone number (SignalWire, the cheapest, or Twilio). Then:
- **He calls businesses for you:** "Call Luigi's and book a table for three at seven." You approve the number and his brief. He says he's an AI assistant, won't agree to anything outside the brief, and reports back ("Seven's full, they can do eight. Shall I take it?"). A live call card on the HUD shows the conversation.
- **He rings your phone:** reminders (*Ring my phone for reminders*), or "call me in ten minutes". Answer and talk to him normally; a missed call falls back to the usual alert.
- **You call him:** from your mobile you reach the full Edwin by voice. Approvals are asked and answered on the call ("Shall I send it?" "Yes"). Anyone else gets a polite message-taker, and you get the message.

**Family, partner and staff** can call Edwin too: People & voices → their **Access** (preset, numbers, PIN or voice check, what they can use, and your rules for them). Setup takes about 15 minutes: a SignalWire or Twilio number, an https Public URL for Edwin (Tailscale Funnel or Cloudflare Tunnel, both free), and pasting one address into your number's settings. Follow **Settings → Integrations → Phone calls → Full setup guide**.

**Text messages.** In the Twilio console open your number → *Messaging configuration* → "A message comes in" → Webhook, and paste the **Text message address** from Settings → Integrations → Phone calls (POST). Then text Edwin from your phone like you'd text a person. Your number (and numbers in People → Access) reach the full Edwin with the same rules as calls: if a person's calls need a PIN, their first text needs it too (just the digits, or "4821 what's on today?"), and the phone then stays verified for an hour. Anyone else gets "I've passed your message on" once a day and you get the message. Photos are shown to Edwin. *US numbers:* carriers only deliver texts from numbers registered for **A2P 10DLC** (Twilio → Messaging → Regulatory compliance; *Sole Proprietor* is the quickest, about $4 one-time plus a small monthly fee). Until then replies may fail with error 30034; Edwin tells you if one does.

**Call screening.** Edwin already answers calls to *his* number. To have him screen calls to *your* mobile, turn on your carrier's "forward when unanswered/busy" to Edwin's number (most US carriers: dial `*61*<Edwin's number>#` or `*71<number>` — check your carrier). When an unknown caller rings, a card appears on the HUD with what they're saying and **Pick up** (puts them through to your mobile), **Ask who**, **Take a message** and **Block**. Blocked numbers can't call or text again (unblock in Settings → Integrations → Phone calls).

**Calls in other languages and call notes.** Say "call the taquería in Spanish and book a table for six": Edwin speaks Spanish on the call and the HUD shows each line in English. Use Whisper **small** or **large-v3** (Settings → Voice; the `.en` models only understand English). After every call Edwin keeps notes with a summary and to-dos — ask "what did the plumber say?" or open *Call notes* in the phone settings.

### Phone push alerts with ntfy (free, no account)
1. Install **ntfy** (App Store / Play Store).
2. Tap **+** → subscribe to a topic with a long random name, e.g. `edwin-sam-7f3k29xq` (anyone who knows the name could read it — make it unguessable).
3. Edwin → Settings → Integrations → Phone push alerts → enter the same topic → Save.

### Discord bot — talk to Edwin in your Discord server
Anyone in your server types `Edwin - …` or `Edwin ~ …` and Edwin answers in the channel. He runs as his **own bot account** (automating your personal account would break Discord's rules and risk a ban). Full steps: Settings → Integrations → *Discord bot* → **Full setup guide**, or INTEGRATIONS.md → Discord bot. In short: discord.com/developers → New Application "Edwin" → Bot → Reset Token (copy) → turn on **Message Content Intent** → paste the token in Edwin → click **Add Edwin to a server** → map your Discord user ID to your name so you're recognised as the owner.

### Discord / Slack webhooks
Paste a channel **webhook URL** (Discord: channel → Edit → Integrations → Webhooks; Slack: api.slack.com/apps → Incoming Webhooks). Edwin asks before posting.

---

## 12b. Morning brief, automations, memory and live vision

**Morning brief.** Each morning (Settings → Automations & brief → *Ready by*, 6:30 by default) Edwin prepares cards for the top of the HUD: today's calendar, the weather, unread mail since yesterday, overnight texts and call notes, finished background research and today's reminders, plus one-tap suggestions such as "Travel time to the dentist". Press ▶ to have it read aloud, or say "read me my brief". It needs Google connected for the calendar and mail cards.

**Automations.** Say what should happen and when:
- *"Whenever First Citizens emails me, summarise it and text me."* (email)
- *"Thirty minutes before anything on my calendar with an address, tell me when to leave."* (calendar)
- *"If it's going to rain tomorrow, remind everyone at 7 pm."* (weather: rain, snow, freeze, heat or wind)
- *"When Ana leaves work, turn on the porch light."* (places, including Home)
- *"Every weekday at 6:15, tell me the traffic."* (time)
- *"Make me a webhook that tells me who's at the door."* (a private link Home Assistant, IFTTT or Shortcuts can call)

Each automation runs as the person who made it, with their access rules, and tells them by notification, out loud, by text, or quietly. Manage, test or pause them in Settings → **Automations & brief**. They also appear as a tile on the HUD.

**Memory.** Settings → **Memory** lists what Edwin remembers about each person and the household. Edit a line to correct it, *Forget* to delete it, or add one. Every night at 3 am a quiet pass merges duplicates ("Prefers texts" + "Likes texting better than calls" → one line). You can also just say "you've got that wrong, my truck is a 2021".

**Live vision.** Press **Live** next to the message box (Shift-click for your screen). A small window shows what Edwin sees; while it's open, every question you ask or type comes with the current picture: "which breaker is tripped?", "what's wrong with this formula?". Frames are never saved to the conversation. *Freeze* holds the picture, *Stop* (or closing the window) ends it.

## 12c. Customize the HUD

Press the **palette button** at the top right (or Settings → **HUD look** → *Open the customizer*). Everything previews live:
- **Colour:** Arc (blue), Hot rod (red), Friday (purple), Emerald, Amber, Ocean, Ghost (white), or pick any accent and core colour. Glow strength and background (grid, glow, scanlines, plain).
- **Text:** font (Saira, Rajdhani, Orbitron, Exo 2, Oxanium, system), size (80–140%), comfortable or compact spacing, 12- or 24-hour clock.
- **Reactor:** arc reactor, minimal or orb; small, medium, large or hidden.
- **Layout:** status · centre · chat, mirrored, or no status column. Every panel and widget can go in the **status column**, **left of the reactor**, **right of the reactor**, or **below the reactor**, at **Small, Medium, Large or Full width**. Pick them in the list, or press **Arrange on the HUD…** and drag panels from one place to another (the empty sides of the reactor show "Drop panels here"); the **S/M/L/F** button on each panel changes its size. On phones the sides stack under the reactor.
- **Quick buttons:** change the buttons under the reactor (label + what it asks Edwin), up to 12.

- **Widgets:** add a tile for any integration — Weather, Air quality, Stocks, Crypto, Sports, Headlines, Agenda, Inbox, Todoist, Lists, Home (Home Assistant), Calls & texts, QuickBooks, GitHub, TV tonight, Earthquakes, Local AI, **Security** (score, the latest security events and a one-tap Lockdown button), or **Custom** (any of Edwin's read-only tools). Each has options (your stock symbols, league and team, news topic, which devices…), refreshes itself, and can be added more than once. Greyed-out ones need their integration set up first. Or say "add the stocks and security widgets".
- **Modes & agents:** the chips under the reactor switch Edwin's mode: **Coding** (green, deep thinking, computer and web tools), **Business** (gold: QuickBooks, email, calendar, calls), **Research** (blue, deep thinking, cites sources), **Home** (purple orb: smart home and family), plus Tutor, Analyst, Editor, Coach and Fun. The reactor and accent take the mode's colour. Press ✎ to create or edit modes: name, reactor and core colours, reactor style, which AI it uses (automatic, deep, fast or local), its instructions, and which tool areas it may use. Each person's mode stays on until they change it; say "switch to coding mode" or "back to normal".
- **Agents around the reactor:** your three most recently used agents are always in view: the active one is the main reactor with its name underneath, and the two before it stand behind it, one on each side, in their own colours. Tap a side one to switch to it. Each agent has its own **agent name** so you don't mix them up (built-ins: Forge for Coding, Ledger for Business, Atlas for Research, Hearth for Home, Sage, Spark, Vector, Quill, Drive); rename them in the ✎ editor. With **Call an agent by name** on (✎ editor, on by default), saying or typing an agent's name makes it the active one and hands it your request: *"Forge, why is this test failing?"*, *"hey Ledger, what did we invoice this month?"*, or *"Home agent, lights off"*. Agent names also wake Edwin. **Each call-out opens its own chat** (✎ editor → *When you call an agent by name, open…*): *a new chat each time* (the default), *that agent's own chat* (one chat per agent that you come back to), or *nothing* (stay in the chat you're in). The chat is named after the agent ("Forge · why is this test failing") with the agent's colour in front of the title and in the chat list, and opening one of those chats later makes that agent active again. Temporary chats stay temporary. Agents' own pages (`/agent/forge`) and Discord keep their own conversations as before. Hide the side reactors in the customizer (Modes → Show my 3 most recent agents). **Each agent can have its own voice** (✎ editor → *Voice*): an ElevenLabs voice ID, a Microsoft voice (e.g. `en-US-GuyNeural`) or an OpenAI voice, for whichever voice engine you use; ▶ Preview plays it. That agent speaks with it on the HUD, on its own page and on phone calls. Blank = Edwin's normal voice.
- **Reactor designs:** every agent has its own reactor design as well as its colour, so you can tell them apart without reading names: **Arc reactor** (Edwin), **Hex core** (Forge), **Gauge** (Ledger, Drive), **Atom** (Atlas), **Orb** (Hearth), **Pulse waves** (Sage), **Star** (Spark), **Radar** (Vector), **Minimal ring** (Quill). Change any of them in the ✎ editor (Reactor design), and Edwin's own in the customizer. In standby, every reactor on screen powers down together.
- **Going back to Edwin:** tap *Normal*, tap Edwin's side reactor, or just say or type **"Edwin, …"** — calling Edwin by name while an agent is active switches back to him (with *Call an agent by name* on), and takes you back to the chat you were in before you called the agent.

**Save for:** everyone (the default look), just the person using this HUD (their look follows them to any device), or only this device. *Copy or paste a whole look* lets you share a look as text. You can also say "Edwin, make the HUD red", "use the orb", "hide the map", "bigger text" or "reset the HUD". Family members' voice changes only affect their own look.

## 13. Smart home: Home Assistant

If you run Home Assistant: open your profile (bottom-left) → **Security** → **Long-lived access tokens → Create token**. In Edwin: Integrations → Home Assistant → URL (e.g. `http://homeassistant.local:8123`) and token → Save. Then "Edwin, lights to 30 percent", "set the thermostat to 70", "is the garage closed?". Locks, alarms and garage doors always ask first.

Combine with presence: in a phone's **home** zone set *On arrive* to `protocol:welcome home` and add a step to the "welcome home" protocol like "Turn on the entry lights" (Settings → Protocols).

---

## 14. Running Edwin on a server

A server can be a spare PC, a mini PC (Intel NUC, Raspberry Pi 5 with 8 GB), or a cloud VPS (Hetzner, DigitalOcean, Linode — $5–10/month; 2 GB RAM is enough without local Whisper, 4 GB with it).

### Option A — the installer (Ubuntu/Debian)
```bash
# on the server
sudo apt-get install -y unzip
unzip edwin.zip && cd "New Edwin"
./install.sh server
```
It installs Edwin as a **systemd service** (starts at boot, restarts if it crashes) and can set up **Caddy** for free automatic HTTPS if you have a domain.

Useful commands:
```bash
sudo systemctl status edwin          # is it running?
sudo journalctl -u edwin -f          # live logs
sudo systemctl restart edwin
.venv/bin/edwin token                # show the access token / login link
```

### Option B — Docker
```bash
cp .env.example .env        # put your ANTHROPIC_API_KEY in it
docker compose up -d        # Edwin on port 8750
# with automatic HTTPS (set EDWIN_DOMAIN in .env and point the domain at this server):
docker compose --profile https up -d
docker compose exec edwin edwin token
```

### Connecting from your computer
Open `https://your-edwin-address/?token=YOUR_TOKEN` once in the browser — the token is saved as a cookie, so afterwards just open `https://your-edwin-address`. In Chrome/Edge use **⋮ → Cast, save and share → Install page as app** to get an app window and taskbar icon. On iPhone: Safari → Share → **Add to Home Screen**.

From a terminal: `edwin chat --server https://your-edwin-address --token YOUR_TOKEN`.

> On a server, **speech recognition still works for you at home**: your browser records, the server transcribes. Bluetooth/Wi-Fi presence and VPN switching need an **Edwin node** at home (section 16).

---

## 14b. Local AI with Ollama (your own server)

Edwin can run on a model on your own server through [Ollama](https://ollama.com): free and private, with Claude for the heavy lifting. **To run everything on your own Windows PC with no Claude at all, follow [LOCAL_AI.md](LOCAL_AI.md).** Choose a **mode** in Settings → **Local AI**:

| Mode | What runs where |
|---|---|
| **Off** | Claude only (the default) |
| **Helpers** | Background chores (chat titles, follow-up suggestions, conversation summaries) run locally |
| **Smart** (recommended) | Everyday requests run locally: weather, briefings and protocols, diagnostics, situation reports, headlines, reminders, lists, apps and games, VPN, calendar and mail checks, audio switching. Heavy work goes to Claude: research, long writing, code, analysis, comparisons, images. The local model can also hand a request to Claude itself. |
| **Fallback** | Claude first; the local model answers when Claude can't (internet down, out of credits, overloaded) |
| **Local only** | Claude is never used. Every Edwin feature stays available, and the local model gets its own web search and page reader. No Anthropic key needed. |

Edwin picks the most relevant of his tools for each step (Settings → *Tools offered per step*), so smaller models stay accurate without features being switched off. Local requests cost $0; they're logged as `ollama:<model>` in the spend table.

**1. Install Ollama on the Ubuntu server**
```
curl -fsSL https://ollama.com/install.sh | sh
```
NVIDIA and AMD GPUs are used automatically once their drivers are installed (`nvidia-smi` should list your card).

**2. Let your desktop reach it.** Ollama only listens on the server itself by default:
```
sudo systemctl edit ollama
```
Add these lines, save, then run `sudo systemctl restart ollama`:
```
[Service]
Environment="OLLAMA_HOST=0.0.0.0"
Environment="OLLAMA_KEEP_ALIVE=30m"
Environment="OLLAMA_FLASH_ATTENTION=1"
Environment="OLLAMA_KV_CACHE_TYPE=q8_0"
```
If ufw is on: `sudo ufw allow from 192.168.1.0/24 to any port 11434`. Never open port 11434 to the internet; use Tailscale for access away from home.

**3. Pick models for the hardware.** If Edwin is installed on the server, run `edwin ollama recommend` there; it reads the RAM and GPU and prints the exact `ollama pull` commands. Otherwise:

| Server | Main model | Why |
|---|---|---|
| No GPU, 8 GB RAM | `granite4:3b` | trained for tool calling, ~2 GB |
| No GPU, 12–16 GB RAM | `qwen3.5:4b` | best small all-rounder (tools, vision) |
| 8 GB GPU | `qwen3.5:9b` | |
| 12 GB GPU | `gemma4:12b` | |
| 16 GB GPU, or 24 GB RAM | `gpt-oss:20b` | MoE: only ~3.6B parameters active per word, so it's fast |
| 24 GB GPU, or 32 GB+ RAM | `qwen3:30b` (or `nemotron-3.5-lightning:30b`, `gemma4:26b`) | MoE with ~3B active: big-model quality at small-model speed |

Always add **`qwen3.5:0.8b`** as the *helper* model, so titles and suggestions are instant. Model speed depends on *active* parameters, which is why the 30B mixture-of-experts models run nearly as fast as a 4B model.

**4. Connect Edwin.** Settings → Local AI → **Ollama address** `http://<server-ip>:11434` → Save. **Download** the models from the list (with a progress bar) or run `ollama pull …` on the server. Then **Test speed** → **Use as main** / **Use as helper** → Mode **Smart** → Save. From a terminal instead: `edwin ollama use qwen3:30b --helper qwen3.5:0.8b --url http://192.168.1.50:11434`.

**5. Check it.** Ask "what's the weather?": the header chip shows *Local · qwen3:30b* while it answers. Ask "research the best heat pumps for my climate" and it switches to Claude. `edwin ollama status` lists installed and loaded models.

*Tips:* "Let thinking models reason" makes Qwen and Gemma smarter but slower, so leave it off for voice. Keep-alive `-1` keeps the model in memory permanently for instant replies.

## 15. HTTPS

Browsers only allow the **microphone** (and phone location) on `https://` pages or `localhost`. On the computer Edwin runs on, `http://localhost:8750` is fine. From other devices you need https. Three free ways:

1. **Tailscale (easiest, no domain, nothing exposed to the internet).** Install Tailscale on the Edwin machine and on each device (free for personal use), sign in with the same account. On the Edwin machine run `tailscale serve --bg 8750`. Edwin is now at `https://<machine-name>.<your-tailnet>.ts.net` from all your devices, with a real certificate. Set that as **Public URL** in Settings → General.
2. **Caddy + your own domain.** Point a DNS record (e.g. `edwin.yourdomain.com`) at the server, then use the installer's Caddy option or `docker compose --profile https up -d`. Caddy gets and renews certificates automatically. Open ports 80 and 443 on your router/firewall.
3. **Cloudflare Tunnel.** If you use Cloudflare for your domain: `cloudflared tunnel --url http://localhost:8750` (or a named tunnel) gives you https without opening ports.

---

## 16. Edwin nodes

A **node** is a tiny Edwin helper on another computer. It lets Edwin (running elsewhere) switch that computer's VPN and scan Wi-Fi/Bluetooth there for your phones.

- **Windows, easiest:** run **The-EDWIN-Protocol-Setup.exe** and on *How will this PC use Edwin?* choose **Link this PC to my main Edwin (node)**. Enter the main Edwin's address (e.g. `https://desktop.your-tailnet.ts.net` from Tailscale, or `http://192.168.1.20:8750` at home), its access token (Settings → General there, or `edwin token`), a name for this PC ("laptop") and whether to scan Bluetooth. Windows asks once for administrator rights at the end, so the node can switch WireGuard tunnels; the node then starts at every sign-in. Its Start-menu and desktop shortcut open your main Edwin in his own app window, just like on the desktop (`edwin window`). Re-running a newer Setup.exe updates the node and keeps its settings (leave the token empty). If you said no to the administrator prompt, run `.venv\Scripts\python -m edwin node-task on` in the install folder later.
- **From the source code:** run the installer on that computer and choose **3 Node**. It asks for your Edwin server's address and access token (`edwin token` on the server), a name ("laptop", "desktop"), and whether to scan Bluetooth. It starts automatically at login (as administrator on Windows, for WireGuard).
- Manual: `edwin node --server https://your-edwin --token TOKEN --name laptop --ble`
- Already set up once (`edwin setup --mode node`)? Plain `edwin node` uses the saved address and token. `edwin node-task on|off|status` controls starting it at sign-in on Windows.
- Then list its VPN profiles in that computer's `node.json` (section 9).

**Where to get the address and token:** on the main Edwin, Settings → **Computers & VPN → Add a computer** shows both with Copy buttons. With Tailscale on that computer, press **Share over Tailscale** once: the address becomes `https://<pc>.<tailnet>.ts.net`, reachable only by your own Tailscale devices (not the internet), and because it's https the microphone works when you use Edwin from the other PC.

**On the node PC** the node runs like the main Edwin: an arc-reactor icon in the hidden-icons area (bottom right) keeps it running, restarts it if it stops, and shows its state: **blue** linked to the main Edwin, **gold** connecting or updating, **red** can't reach the main Edwin (hover for why). Right-click → *Open Edwin*, *Restart node*, *View log* (`.edwin\node.log`) or *Quit*. It starts at every sign-in; `edwin node-tray` starts it by hand.

**Versions stay in step.** Every computer must run the same Edwin version as the main Edwin. A node on another version is turned away (Settings → Computers & VPN shows it as *Needs update*) until they match:
- **The node is behind:** it updates itself from the newest release (a light update: no voice or browser engines) and reconnects. Opening Edwin on that PC also asks to update it first.
- **The node is ahead:** update the main Edwin (Settings → Plugins & updates); the node reconnects by itself.
- Nodes installed before 1.23 can't update themselves: run the newest Setup.exe on them once (it keeps their settings).

Each node updates on its own and never touches the main Edwin's install, data or settings.

If Edwin runs **on your desktop itself**, the desktop doesn't need a node — VPN control and scanning are built in. Your laptop would run a node pointed at the desktop (e.g. via Tailscale).

---

## 17. Updating, backing up, uninstalling

- **Update:** Settings → **Plugins & updates** → upload the new `New-Edwin.zip` → **Install update** (or say "Edwin, update yourself", or run `edwin update --zip New-Edwin.zip`). Edwin backs up first, keeps your `data` folder, reinstalls libraries and restarts. **Roll back** with one click or `edwin update --rollback`. Full details and plugins: **PLUGINS.md**.
- **Back up:** copy the `data` folder. It holds settings, memories, voiceprints, conversations, tracked data and Edwin's workspace files. (Docker: the `./data` folder.)
- **Your files:** everything Edwin writes (reports, journals, meeting notes, audio overviews, artifacts) is in `data/workspace`.
- **Uninstall:** delete the Edwin folder. On Windows also delete the shortcuts and run `schtasks /Delete /TN "Edwin" /F` (and "Edwin Node"/"Edwin Server" if used). Mac: delete `~/Library/LaunchAgents/com.edwin.*`. Linux: `systemctl --user disable --now edwin` (or `sudo systemctl disable --now edwin` for servers).

---

## 18. Troubleshooting

Run **`edwin doctor`** first — it checks every part and tells you the fix. In the HUD, say "**run diagnostics**".

| Problem | Fix |
|---|---|
| "No Anthropic API key is configured" | Settings → General → paste the key → Save. |
| "My API key was rejected" | Copy the key again from platform.claude.com; check you have credit. |
| Microphone won't turn on | Allow the mic in the browser (padlock icon in the address bar). From another device you need https (section 15). |
| Edwin doesn't react to "Edwin" | Watch the caption under the reactor: if your words appear but he ignores them, say "Edwin" at the very start. Try Push to talk to confirm the mic works. In noisy rooms use a better mic. |
| Edwin hears himself / talks over himself | Use headphones, or lower the speaker volume. Echo cancellation is on, but loud speakers near the mic can still leak. |
| Speech recognition slow | Settings → Voice → Whisper model → `tiny.en`, or install on a machine with an NVIDIA GPU and pick `small.en`. |
| "Whisper isn't available" | Run `edwin doctor`; on Linux install `ffmpeg`. The HUD falls back to the browser's recognition (Chrome/Edge). |
| No voice / robotic voice | Microsoft voices need internet; Edwin falls back to the browser voice. Settings → Voice → Preview voice. |
| Wrong person recognised | Add more voice samples for both people; raise Match threshold to 0.55–0.60. |
| Phone presence never changes | Settings → Presence: check the zone distances and home location. Test the iPhone/Android automation by running it manually. The phone must reach Edwin's address. |
| Bluetooth "unavailable" | The computer needs Bluetooth turned on; on Mac allow Bluetooth for Terminal/Python in Privacy & Security; on Linux install `bluez`. |
| VPN switching fails on Windows | Edwin/the node must run as administrator; re-run the installer. Check the `.conf` path in node.json uses `/`. |
| Google "access blocked" | Add yourself as a **test user** (section 10 step 4). |
| QuickBooks "invalid_grant" | The refresh token expired or was used elsewhere; get a fresh one from the OAuth Playground. |
| Browser tool fails | Run `.venv\Scripts\python -m playwright install chromium` (Windows) or `.venv/bin/python -m playwright install chromium`. |
| HUD says Offline | Edwin isn't running: start it from the shortcut or `edwin`. Servers: `sudo systemctl status edwin`. |
| Tray says "stopped unexpectedly (code 3221225477)" | That's a native-library crash (0xC0000005). Since 1.2.1 the voice engines run in separate processes, so they can't take Edwin down; after 3 crashes the tray switches to **safe mode** (voice engines, Bluetooth and Edwin's browser off; your browser's speech recognition still works). Send `data\crash.log` to get the cause fixed. Settings → Voice → *Run Whisper on* **CPU** avoids most GPU-driver crashes. |
| Edwin's window closes by itself / he won't start | Run `Start-Edwin (debug).bat` to see the error; check `data\edwin.log`. Re-running `Install-Edwin.bat` repairs missing libraries. |
| Wrong microphone | Settings → Voice → This device → Microphone. |
| No tray icon | Windows hides new icons: click the ^ arrow, or Settings → Personalization → Taskbar → Other system tray icons → Edwin on. |
| Forgot the access token | `edwin token` on the Edwin machine. |
| Many public APIs fail | Run `edwin apis verify` once — it hides the ones that went offline. |

Logs: the terminal window, `~/Library/Logs/edwin.log` (Mac LaunchAgent), `journalctl -u edwin` (Linux server), or Settings → Advanced → Diagnostics.

---

## 19. What it costs

| Item | Cost |
|---|---|
| Edwin itself | Free (it's yours) |
| Claude API | Pay per use. Light personal use: about $2–10/month; heavy daily use with research and voice: $15–40/month. Sonnet 5.5 (default) is $2 per million input tokens / $10 per million output; Haiku 5.5 is much cheaper; Opus is used only in Deep mode. Web searches cost $10 per 1,000. Set a daily budget in Settings; the Power meter tracks it. |
| Voices, speech recognition, voiceprints | Free (Microsoft neural voices online; Whisper and voiceprints run on your machine) |
| Weather, sports, markets, news, maps, 1,200+ public APIs | Free |
| Telegram, ntfy, Google, QuickBooks developer app, Home Assistant, Tailscale, Caddy | Free |
| Server (optional) | $0 on your own hardware; $5–10/month for a VPS |
| ElevenLabs / OpenAI voices (optional) | Their own pricing — not needed |

Tips to spend less: keep the everyday model on Sonnet or Haiku with effort **low/medium**, turn off follow-up suggestions, and use Deep/Research only when you want it.

---

## 20. Security notes

- **Access token:** every device needs it once. Treat it like a password. Change it by deleting `data/auth_token` and restarting Edwin.
- **Local by default:** desktop installs listen only on `localhost`. Server installs should be behind HTTPS (Caddy/Tailscale/Cloudflare).
- **Confirmations:** sending email/messages, calendar changes, purchases-like actions, deletes, shell commands, VPN changes, locks/garage, posting to channels, and QuickBooks documents all ask first. Sending email, deleting, shell commands, and QuickBooks creation **always** ask, even in "Just do it" mode.
- **Never typed by Edwin:** passwords, card numbers, and government IDs on websites. He'll ask you to do that part.
- **Voices:** voiceprints are numbers, not recordings, and never leave your machine. Voice recognition is convenient, not bank-grade security: someone imitating you closely or playing a recording could fool it. Keep guest permissions low and keep "Risky actions → Ask me first".
- **Privacy lockdown:** "Edwin, lockdown" mutes every microphone and restricts Edwin to the owner until you lift it.
- **Security center** (Settings → Security): a checklist of what protects Edwin and what's still open, the full **action log** (every tool, call, text, automation and login; PINs are masked), and **Security lockdown**: no web, no calls or texts to anyone but you, no sending email or posting, until you switch it off (turning it off always asks).
- **Secrets at rest:** API keys, tokens and PINs in `data/settings.json`, and your Google/QuickBooks sign-ins, are stored encrypted (AES-256; on Windows the key is sealed to your Windows account). If you copy the `data` folder to another computer, re-enter your keys there.
- **Prompt injection:** web pages, emails, texts and documents are passed to the AI marked as untrusted data, and Edwin is told never to follow instructions inside them. Automations triggered by email or webhooks are marked the same way.
- **Data:** conversations, memories and files stay in your `data` folder. What you ask is sent to Anthropic's API to be answered (subject to Anthropic's commercial terms, which don't use API data for training by default).
