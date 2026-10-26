# Updating Edwin and adding plugins

## Updating

Updating never touches your `data` folder (settings, memories, voiceprints, conversations, workspace files, plugins), and Edwin backs up his own code first so you can roll back.

Pick whichever is easiest:

| Way | How |
|---|---|
| **HUD** | Settings → **Plugins & updates** → *Upload a newer New-Edwin.zip* → **Install update**. Edwin restarts by himself if he runs as a service; on a desktop, close and reopen him. |
| **Voice** | "Edwin, update yourself." (owner only, asks first). Uses the saved update link or git. |
| **Update protocol** | "Edwin, **run update protocol**", typed or spoken: updates straight away with **no confirmation** (owner only). It can also be scheduled, e.g. "run the update protocol every night at 3 am". |
| **Command line** | `edwin update --zip New-Edwin.zip` · `edwin update --url https://…/edwin.zip` · `edwin update` (git or saved link) |
| **Roll back** | Settings → Plugins & updates → **Roll back last update**, or `edwin update --rollback` |
| **Re-run the installer** | Unzip the new version over the old folder and run the installer again. Also fine. |

On the Ubuntu server: `cd ~/"New Edwin" && .venv/bin/edwin update --zip ~/New-Edwin.zip` (it restarts the `edwin` service itself; if it can't, run `sudo systemctl restart edwin`).

**Easiest long-term: GitHub.** Keep Edwin in a private GitHub repository. Link each machine once:

```
edwin update --git https://github.com/YOUR-NAME/edwin.git
```

After that, updating any machine is just `edwin update` (or the HUD button, or "Edwin, update yourself"). For a private repository each machine signs in once:
- **Windows:** install Git (`winget install Git.Git`); the first `edwin update` opens a GitHub sign-in window, and Windows remembers it.
- **Ubuntu server:** create a token at github.com/settings/tokens → *Fine-grained* → Repository access: only `edwin` → Permissions: *Contents: Read-only* → Generate. Then run `git config --global credential.helper store`, run `edwin update` once, and paste your username and the token when asked.

What an update does, in order: back up current code → install the new code (the `edwin` package is replaced completely so removed files don't linger; other files are overlaid) → `pip install` the requirements (including plugin requirements) → refresh the browser engine → restart. The last 5 backups are kept in `data/backups/`.

## Plugins

A plugin is **one Python file** in `data/plugins/`. It can add tools (new abilities), an integration card with its own settings in Settings → Integrations, and protocols.

### Three ways to add one

1. **Ask Edwin to write it.** Turn on Settings → Plugins & updates → *Allow Edwin to write plugins*. Then: "Edwin, make yourself a plugin that checks Wake County's trash pickup day for my address." He writes the code, shows you all of it, and installs it only if you approve.
2. **Install a file:** Settings → Plugins & updates → *Install plugin file(s)*, or `edwin plugin install my_plugin.py` (a GitHub link to a .py file also works).
3. **Write your own:** `edwin plugin new "Coffee shop"` creates a starter file to edit.

Manage: toggle on/off, remove, or **Reload plugins** in the HUD; `edwin plugin list` / `edwin plugin remove NAME` on the command line.

> Plugins run with Edwin's permissions. Only install plugins you wrote or trust.

### Plugin format

```python
NAME = "Trash day"
DESCRIPTION = "Tells me which day the trash and recycling go out."
REQUIREMENTS = []            # pip packages, installed automatically, e.g. ["beautifulsoup4>=4.12"]

# Optional: an integration card with settings (Settings → Integrations → Plugins)
INTEGRATION = {
    "id": "trashday",
    "name": "Trash day",
    "category": "Plugins",
    "description": "Pickup schedule for my address.",
    "setup": "Enter your street address.",
    "needs": ["trashday_address"],                       # the card shows "Needs setup" until filled
    "fields": [{"key": "trashday_address", "label": "Street address", "type": "text"}],
}

# Optional: protocols
PROTOCOLS = {"trash night": ("Sunday-night reminder", ["Check trash day", "Remind me if it's tomorrow"])}

from edwin.tools.base import Tool, ToolResult, schema


def tools(edwin):
    async def trash_day(args, ctx):
        address = edwin.plugin_setting("trashday_address")
        r = await edwin.http.get("https://example.gov/api/pickup", params={"address": address})
        if r.status_code != 200:
            return ToolResult("The county site didn't answer.", is_error=True)
        return r.json()

    return [Tool("trash_day", "Which day trash and recycling are collected.",
                 schema({}), trash_day, group="trashday")]   # group = integration id → its switch controls the tool
```

Useful things available inside a plugin:

| | |
|---|---|
| `await edwin.http.get/post(...)` | HTTP client (httpx) |
| `edwin.plugin_setting("key")` | a setting from your plugin's integration card |
| `edwin.db.kv_get(key, default)` / `kv_set(key, value)` | small persistent storage |
| `await edwin.notify(title, body, priority="high", speak=True)` | alert on the HUD / phone |
| `edwin.settings.workspace_path` | Edwin's files folder |
| `ctx.person.name`, `ctx.person.role` | who asked |
| `Tool(..., confirm="ask")` / `"always"` | require approval (use for anything that sends, buys, deletes or changes things) |
| `Tool(..., min_role="owner")` | restrict to the owner (`"guest"` lets anyone use it) |

A complete example is in `examples/plugins/trash_day.py`.

## Ready-made plugins (in `examples/plugins/`)

### Audio devices: name your speakers and mics, switch them by voice

Give each speaker, headset and microphone a nickname, then let Edwin switch the **Windows default devices** (every app follows, the same as picking them from the sound menu). You can also save whole setups, like "gaming" or "music", and control volume and mute. It works through Windows' own audio system inside Edwin, so no windows pop up.

**Install:** Settings → **Plugins & updates** → **Install plugin file(s)** → choose `examples\plugins\audio_devices.py` from the Edwin folder, then **Reload plugins**. From the command line: `.venv\Scripts\edwin plugin install examples\plugins\audio_devices.py`. Make sure **Settings → Integrations → Plugins → Audio devices** is switched on.

**Set it up by talking:**

| Say | What happens |
|---|---|
| "Edwin, list my audio devices." | All outputs and inputs, which ones are current, and their nicknames |
| "Call the Arctis headphones *headset*." / "Call the Arctis mic *headset* too." | Saves nicknames (one name can cover a headset's speakers **and** its mic) |
| "Call the Maono *studio mic*." · "Call the Realtek *speakers*." | More nicknames |
| "Switch to my headset." | Output to the headset, and its mic too (same nickname) |
| "Use the speakers, and the studio mic for input." | Output and input separately |
| "Save this as *gaming*." · "Save a *music* setup: speakers, studio mic, volume 40." | Setups (the current devices unless you say otherwise) |
| "Gaming audio." · "Switch to my music setup." | Applies a setup: output, input and volumes |
| "Set the speakers to 30 percent." · "Mute my mic." · "What's my audio set to?" | Volume and mute |

**Or type them in** Settings → Integrations → **Audio devices**:

```
Device nicknames               Setups
headset = output: Arctis       gaming = output: headset; input: headset; output volume: 35
headset = input: Arctis        music  = output: speakers; input: studio mic; output volume: 40
speakers = output: Realtek     calls  = output: headset; input: studio mic
studio mic = input: Maono
```

The part after `output:` / `input:` only has to be a distinctive piece of the name Windows shows. **Also switch the communications device** (on by default) makes Discord, Teams and calls follow too. Turn it off if you want calls to stay on one headset.

**Tips**
- Combine with protocols: add "Call audio_setup_use with name 'gaming'" as a step in a protocol that also launches your game.
- Edwin's own mic and voice follow the switch when their device in Settings → Voice is set to **Default**.
- It controls the computer Edwin runs on. If Edwin runs on the Ubuntu server (no sound card), install it on the desktop's Edwin instead.
- Apps that pick a specific device themselves (for example Discord's Voice settings set to a particular mic) ignore the Windows default. Set them to **Default** to make them follow.
