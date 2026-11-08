# Running Edwin entirely on your own PC with Ollama

This guide sets up **Ollama** on your Windows PC and makes Edwin use it for **everything**. No Claude, no API key, no per-request cost; your conversations never leave your computer.

> Edwin can also mix the two: everyday requests on your PC and heavy work on Claude (**Smart** mode), or Claude normally with your PC as backup (**Fallback**). Those use the same setup; only step 6 differs. To run Ollama on your Ubuntu server instead of this PC, see [INSTALL.md → Local AI](INSTALL.md#14b-local-ai-with-ollama-your-own-server).

---

## What "Local only" gives you

**Everything still works.** Edwin keeps all his tools and features: weather, briefings and every protocol (morning, diagnostics, situation report, welcome home…), headlines, reminders and lists, apps and games, VPN, Gmail and Calendar, presence, audio switching, standby, clap-to-wake and updates.

- **Web search:** Claude's web search isn't available, so Edwin gives the local model its own (DuckDuckGo) plus a web-page reader.
- **Choosing tools:** for each step Edwin offers the model the ~32 most relevant of his ~100 tools, so smaller models stay accurate. Nothing is switched off.
- **Speech recognition** (Whisper) already ran on your PC and still does.

**What's different:**
- **Quality and speed depend on your hardware.** A local model is good at everyday assistant work. It's weaker than Claude at long writing, deep research, tricky reasoning and code.
- **Voice output:** Edwin's default voice (Edge "Ryan") is a free Microsoft *online* service. For a voice that is 100% offline, see [step 8](#8-optional-a-fully-offline-voice).
- **Memory:** the model takes several GB of RAM or graphics memory while it's loaded. See [step 9](#9-gaming-on-the-same-pc) if you game on this PC.

---

## 1. Check your PC

Press **Ctrl + Shift + Esc** → **Performance**:

- **Memory:** the total in the top right, e.g. *32.0 GB*.
- **GPU:** click your graphics card (NVIDIA / AMD, not "Intel UHD") and read **Dedicated GPU memory**, e.g. *12.0 GB*. That's your **VRAM**, and it's what makes models fast.

Or in PowerShell:
```powershell
(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB
nvidia-smi        # NVIDIA cards: the memory total is on the right, e.g. 12282MiB
```

## 2. Pick your models

Model speed depends on how many parameters it uses **per word** ("active"). The *mixture-of-experts* (MoE) models below are large but only use ~3–4 billion at a time, so they're nearly as fast as small models.

| Your PC | Main model | Download | Notes |
|---|---|---|---|
| No graphics card, 8 GB RAM | `granite4:3b` | 2.1 GB | Trained for tool use; slow-ish on CPU |
| No graphics card, 16 GB RAM | `qwen3.5:4b` | 3.4 GB | Best small all-rounder |
| 6–8 GB VRAM | `qwen3.5:9b` | 6.6 GB | Noticeably smarter |
| 12 GB VRAM | `gemma4:12b` | 7.7 GB | Google, native tool calling |
| 16 GB VRAM | `gpt-oss:20b` | 14 GB | MoE, fast |
| 24 GB VRAM (e.g. RTX 3090/4090/5090) | `qwen3:30b` | 19 GB | MoE, ~3B active: big-model quality at small-model speed |
| 24 GB VRAM, alternatives | `nemotron-3.5-lightning:30b`, `gemma4:26b` | 17–19 GB | Also MoE; Nemotron is built for always-on assistants |

**Always add the helper:** `qwen3.5:0.8b` (1.2 GB). It handles chat titles, suggestions and summaries instantly.

Leave headroom: Edwin, speech recognition and the browser use another 2–4 GB. If the model is about the size of your VRAM, pick one tier smaller. The model should fit **entirely** on the GPU; anything that spills into normal RAM runs roughly 10× slower.

## 3. Install Ollama

1. **Graphics driver first:** NVIDIA needs driver **551.61 or newer** (GeForce Experience / NVIDIA App → Drivers). AMD Radeon cards work with a current Adrenalin driver.
2. Download **OllamaSetup.exe** from **[ollama.com/download](https://ollama.com/download)** and run it. It needs no administrator rights and installs for your user.
3. Ollama starts in the background with a **llama icon** in the system tray, at the same address Edwin uses: `http://localhost:11434`.
4. Check it: open **PowerShell** and run `ollama --version`.

## 4. (Optional) Speed and storage settings

Quit Ollama (tray icon → Quit), then Windows **Settings** → search **"environment variables"** → **Edit environment variables for your account** → **New…** for each one you want:

| Variable | Value | Why |
|---|---|---|
| `OLLAMA_MODELS` | e.g. `D:\Ollama\models` | Keep models on a bigger drive |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | Halves the memory used for conversation context |
| `OLLAMA_FLASH_ATTENTION` | `1` | Faster and leaner on supported GPUs |

Click OK, then start **Ollama** again from the Start menu.

Edwin itself tells Ollama how long to keep the model loaded (30 minutes by default) and how much context to use (16,384 tokens), so you don't need `OLLAMA_KEEP_ALIVE` or `OLLAMA_CONTEXT_LENGTH`.

## 5. Download the models

In PowerShell (replace with your pick from step 2):
```powershell
ollama pull qwen3:30b
ollama pull qwen3.5:0.8b
```
Or do it from Edwin later: Settings → **Local AI** → **Download** buttons, with a progress bar.

**Test speed and GPU use:**
```powershell
ollama run qwen3:30b "Say hello in one sentence." --verbose
ollama ps
```
- **eval rate** is your speed: 20+ tokens/s feels snappy for voice, 8–15 is fine, under 5 feels slow.
- **`ollama ps` → PROCESSOR** should say **100% GPU**. A split like *30%/70% CPU/GPU* means the model is too big: pick a smaller one.

## 6. Point Edwin at it

1. Open Edwin → **Settings → Local AI**. The top should say **✓ Connected to Ollama … at http://localhost:11434**.
2. **Main local model:** your model (e.g. `qwen3:30b`). **Helper model:** `qwen3.5:0.8b`.
3. **Mode:** **Local only — never use Claude**.
4. **Save changes**.

Or from the Edwin folder in a terminal:
```powershell
.venv\Scripts\edwin ollama use qwen3:30b --helper qwen3.5:0.8b --mode local --url http://localhost:11434
```
Then reload the Edwin window.

**Your Anthropic key:** Local only never calls Claude, even if a key is saved. You can leave it in place, so switching to Smart later is one click, or delete it in Settings → General.

## 7. Check it's working

- The model chip at the top of the screen reads **Local · qwen3:30b**.
- Try: *"What's the weather?"* · *"Run the morning protocol."* · *"Situation report."* · *"Run diagnostics."* · *"Any headlines?"* · *"Remind me at 9 to call the shop."* · *"Launch Steam."*
- Settings → Advanced → **Spend**: local requests are logged as `ollama:…` at **$0.00**.
- `ollama ps` shows the model loaded while Edwin is in use.

## 8. (Optional) A fully offline voice

Settings → **Voice** → **Voice engine** → **Browser voice (offline)** → Save. Then under **Browser voice (this device)**, pick a voice marked **(offline)**, such as *Microsoft George – English (United Kingdom)*. Offline voices are installed in Windows and need no internet; voices marked *(online)* (e.g. "Google UK English Male") don't work offline. To add more voices: Windows Settings → Time & language → **Speech** → **Add voices**. With *Automatic*, Edwin picks an offline British voice himself.

## 9. Gaming on the same PC

A loaded model holds its memory until Edwin has been idle for the keep-alive time (30 minutes by default).
- Before a heavy game: `ollama stop qwen3:30b` (Edwin loads it again on the next request, which takes a few seconds).
- Or set **Settings → Local AI → Keep the model loaded for** to `5m` so it unloads quickly on its own. Use `-1` instead to keep it loaded permanently for instant replies.

## 10. Tuning

| Setting (Settings → Local AI) | Try this when… |
|---|---|
| **Tools offered per step** (32) | A small model picks the wrong tool → lower it to 16–20. A big model on 24 GB → 0 (all tools). |
| **Context window** (16384) | Out of memory or slow first replies → 8192. Long chats losing track → 32768 if you have the VRAM. |
| **Let thinking models reason** | Answers are careless → turn on (smarter, but much slower). Keep it off for voice. |
| **Keep the model loaded for** | First reply after a pause is slow → longer, or `-1`. |

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| Settings → Local AI says **"Ollama isn't reachable"** | Make sure the llama tray icon is running (start Ollama from the Start menu), and the address is `http://localhost:11434`. |
| Replies are very slow | `ollama ps`: if it isn't 100% GPU, use a smaller model. Close other GPU-heavy apps. Update the graphics driver. |
| Edwin answers but never uses tools (makes up the weather) | The model lacks tool support. Use one from the table; the **Test speed** button shows "tools: yes/no". |
| "out of memory" / Ollama crashes | Smaller model, context window 8192, and `OLLAMA_KV_CACHE_TYPE=q8_0`. |
| Web searches return nothing | DuckDuckGo may be rate-limiting. Wait a minute; the news, weather and Wikipedia tools still work. |
| Logs | `%LOCALAPPDATA%\Ollama\server.log` (Ollama) and `data\edwin.log` (Edwin; tray icon → View log) |

**Switching back:** Settings → Local AI → Mode **Smart** (local for everyday requests, Claude for heavy lifting), **Fallback** (Claude first), or **Off**.

---

*Model picks were checked against the Ollama library in October 2026. New models arrive often; `edwin ollama recommend` (run on the machine with Ollama) and the Settings → Local AI list are kept up to date with Edwin's updates.*

## Is it really running locally? (AI engine monitor)

- **Every reply is labelled** with the AI that wrote it: a green **Local · qwen3.5:9b** badge, or a blue **Claude · …** badge. Old replies keep their label.
- **Settings → Local AI → AI engine monitor**, or click **AI core** / **Local AI** in the Systems panel. It refreshes every 3 seconds and shows:
  - whether Ollama is online, plus the mode, main and helper models, average speed, and **Claude calls today** (it should stay at 0 in Local only mode);
  - the model loaded in memory and how much of it is on the **GPU vs CPU**. Anything below 100% GPU means part of the model runs on the processor, which is much slower. Choose a smaller model or a shorter context window;
  - every request Edwin sent to Ollama: time to first word, total time, tokens in and out, tokens per second, and the tools the model called;
  - **Ollama's own server log.** Edwin reads it from `%LOCALAPPDATA%\Ollama\server.log` (Windows), `~/.ollama/logs/server.log` (macOS) or `journalctl -u ollama` (Linux). On Ubuntu, let Edwin's user read the journal once: `sudo usermod -aG systemd-journal $USER`, then restart Edwin. If Ollama runs on another machine, the card says where to look;
  - Edwin's own local-AI log.
- If you ask a local model "what are you?", it now answers truthfully with its own name. Earlier versions told it "you are powered by Claude", so it repeated that.
- **Guest voice:** if the top bar shows *Guest voice*, Edwin didn't recognise your voice and treats you as a guest, who gets only a few tools. Train your voice in People & voices.
