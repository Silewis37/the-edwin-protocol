# Research notes: J.A.R.V.I.S. → Edwin

How Edwin's features were derived: (1) J.A.R.V.I.S.'s on-screen behaviour across the Marvel films, (2) the best open-source "Jarvis" assistant projects, (3) the signature features of the major AI apps. All descriptions are my own summaries; no scripts or code were copied.

## 1. J.A.R.V.I.S. in the films — behaviours and the Edwin feature for each

Sources: the films themselves plus fan-wiki and Wikipedia plot summaries ([Marvel Database](https://marvel.fandom.com/wiki/J.A.R.V.I.S._(Earth-199999)), [Wikipedia](https://en.wikipedia.org/wiki/J.A.R.V.I.S.), [Iron Man Wiki — Mark II](https://ironman.fandom.com/wiki/Mark_II), and an essay breaking down his capabilities on [Medium](https://medium.com/@danieljsmit/iron-man-jarvis-capabilities-3fc263395d9e)).

### Iron Man (2008)

| Scene behaviour | What it shows | Edwin feature |
|---|---|---|
| Greets Tony as he comes home and runs the house's climate and systems | An ambient presence that knows when you arrive and manages the home | Presence zones → **welcome home protocol**; Home Assistant control; time-aware greetings |
| Workshop diagnostics on the hot rod and suit | Analysis on demand, numbers on a display | `system_status`/**diagnostics protocol**; `python_run` analysis; HUD charts |
| Imports designs, renders and iterates in the workshop | Building things collaboratively, visually | **Artifacts** (interactive HUD pages), files in the workspace, holographic display cards |
| Before the first flight: weather and air-traffic check, monitoring ground control | Pre-flight checklist from live data | **Departure protocol** (weather + next event + drive time when your phone leaves home); weather alerts; aircraft overhead |
| Warns about icing and altitude risk; Tony overrules; test completes | Proactive warnings, then defers to the owner | Persona rule: warn once, then defer; metric **alerts**; risky-action confirmations |
| Powers down and begins diagnostics after the test | Wraps up tasks without being asked | Background tasks report back; evening/journal protocol |
| Dry wit throughout | Personality | British-butler persona (switchable), honorific ("sir") |

### Iron Man 2

| Scene behaviour | What it shows | Edwin feature |
|---|---|---|
| Analyses an opponent mid-fight to find weaknesses | Fast research under pressure | Web search + **dossier protocol** |
| Helps reconstruct Howard Stark's expo model and research a new element from old notes and film | Deep research over archives | **Research mode** (cited report saved to file), Wikipedia/knowledge tools, file reading (PDF/Word/Excel) |
| Background-checks a new employee | Due diligence on a person/company | **Dossier protocol** (background check) |
| Traces a hijacked drone signal | Tracking a moving data source | **Watchers** (track any number/page on a schedule), website monitors |
| Holographic interface Tony manipulates by hand | Visual, manipulable output | HUD display cards: charts, tables, images, artifacts; browser live view |

### The Avengers (2012)

| Scene behaviour | What it shows | Edwin feature |
|---|---|---|
| Announces a visitor; blocks them on Tony's order (and gets overridden) | Gatekeeping who gets access | **People & roles** (owner/member/guest), voice recognition, privacy lockdown |
| Pulls and decrypts files while Tony talks to others | Multitasking in the background | **Background tasks**, parallel tool calls, "third person in the room" listening |
| Real-time tactical updates and power levels during the battle | Situational awareness, resource gauges | **Situation report protocol**; HUD **Power** meter (API budget); notifications |
| Tries to place a call to Pepper | Communications | Telegram, ntfy push, email/Slack/Discord, Gmail |

### Iron Man 3

| Scene behaviour | What it shows | Edwin feature |
|---|---|---|
| Rebuilds a crime scene as a 3-D hologram and walks Tony through it | Reconstructing events from evidence | **Reconstruct protocol** (timeline from news, mail, calendar, activity, files) |
| Searches databases for a pattern of attacks | Cross-referencing sources | Research mode, focus modes (news/academic), public API catalogue |
| Flies Tony to a flight plan drawn from his research | Acting on prior work | Scheduled tasks, protocols that chain tools |
| Runs low on power and has to "sleep" | Honest about limits | Budget meter + warnings; diagnostics report degraded systems plainly |
| Comes back online after the mansion attack: "systems restored" | Resilience; state survives | Everything persists in SQLite; HUD auto-reconnects; "All systems online" greeting |
| "House Party Protocol", "Clean Slate Protocol" | Named, voice-triggered routines | **Protocols** (built-in and your own), trigger phrases, scheduled protocols |
| Calls Tony out (gently) on his behaviour | A voice of reason | Persona: honest disagreement, then defer |

### Avengers: Age of Ultron

| Scene behaviour | What it shows | Edwin feature |
|---|---|---|
| Survives by distributing himself across the network and blocks a missile-code hack | Distributed presence, security | **Nodes** on other computers; tool permission model; no money-moving code at all |
| Integration with the Iron Legion | Coordinating multiple devices | Nodes (VPN control, presence scanning) on desktop/laptop |

### Capabilities checklist (from the analysis essay) → Edwin

Understanding vague commands ✔ (Claude) · remembering preferences ✔ (per-person memory) · sensing the environment ✔ (presence, screen/camera sharing, Home Assistant sensors) · using tools and software ✔ (80+ tools, browser, MCP) · applying expertise ✔ · analysing data ✔ (tracking, Python) · multitasking ✔ (background tasks, parallel tools) · acting autonomously ✔ (scheduled tasks, autonomy setting) · proactive reasoning ✔ (alerts, departure check, briefings) · interrupting appropriately ✔ (barge-in, "stop", cool-downs) · judging when to act/ask ✔ (confirmation tiers) · working in the physical world ✔ (Home Assistant, VPN, devices) · deferring when overruled ✔ (persona rule).

## 2. Open-source Jarvis-style assistants reviewed

| Project | Notable ideas | Taken into Edwin |
|---|---|---|
| [isair/jarvis](https://github.com/isair/jarvis) | Assistant as a "third person in the room" that can weigh in on recent discussion; local diary/memory; dictation hotkey; task centre; MCP tools | **Ambient room context** (opt-in, RAM only), **daily journal**, **Dictate mode**, background task list, MCP bridge |
| [PanPenek/JarvisAi](https://github.com/PanPenek/JarvisAi) | Wake word, streaming TTS, tool chaining, Iron-Man web HUD with arc-reactor states, quick actions, live tool log, one-click install | Arc-reactor HUD with listening/thinking/speaking states, **quick-action buttons**, live tool feed, one-click installers |
| [sukeesh/Jarvis](https://github.com/sukeesh/Jarvis) | Dozens of small utilities: sports, recipes, unit conversion, jokes, stock/crypto, system info | Built-in sports/markets/weather + **2,500-API catalogue** for the long tail; Claude handles conversions |
| [leon-ai/leon](https://github.com/leon-ai/leon) | Layered memory, controlled vs agent modes, remote "satellite" | Per-person memory + session summaries; **nodes** |
| [microsoft/JARVIS](https://github.com/microsoft/JARVIS) (HuggingGPT) | A controller model planning across many specialist tools | Claude as planner over Edwin's tool registry |
| [OpenVoiceOS](https://github.com/OpenVoiceOS/ovos-core), [Rhasspy](https://github.com/rhasspy/rhasspy3), [Willow](https://github.com/toverainc/willow) | Offline wake/STT pipelines, satellites | Offline Whisper STT, offline voiceprints, browser-side VAD |
| Common pain point: assistant hears itself and mis-triggers "stop" | Echo | Echo cancellation + barge-in threshold while speaking |

## 3. Signature features of public AI apps → Edwin (Claude-only)

See INTEGRATIONS.md → "Signature features from other AI apps" for the full table. Summary: Perplexity (focus modes, cited research, related questions); ChatGPT (custom GPTs → personas, custom instructions, memory, projects, temporary chat, tasks, record mode, agent browsing, code interpreter, canvas); Gemini (Gems, Audio Overview, Live camera/screen); Claude (artifacts, research, extended thinking); Grok (real-time search, playful mode). Image generation is intentionally excluded.

## 4. Device & presence research

- iPhones randomise Bluetooth addresses (privacy), so BLE distance needs pairing and is approximate; Android works with name/address or a beacon app. GPS geofences via Shortcuts (iPhone) or MacroDroid/Tasker (Android) are the reliable cross-platform source; Wi-Fi presence is a strong "home" signal but phones sleep Wi-Fi, hence the "away after N minutes" debounce.
- Distance from RSSI uses the log-distance path-loss model with a per-phone 1-metre calibration.

## 5. VPN research

- Proton VPN's Windows app has no CLI; Proton offers downloadable WireGuard configs, which WireGuard for Windows can start/stop as tunnel services (`/installtunnelservice`, `/uninstalltunnelservice`; admin required).
- macOS WireGuard app tunnels are controllable with `scutil --nc start|stop|status`.
- Linux: `wg-quick` (root) or NetworkManager (`nmcli connection up|down`).
- Temporary drops auto-revert on the node itself, so a laptop that reaches Edwin through the VPN always comes back.
