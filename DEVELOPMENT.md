# Developing Edwin (the `development` branch)

`main` is the version your normal Edwin runs and updates from, and every version bump on `main` builds the
downloadable apps. **`development`** is where you add features and program Edwin by hand. It installs as a
**second, separate copy** next to your normal one: its own folder, data, port (8751), shortcuts and conversations.
Nothing you do in it touches your everyday Edwin until you merge it into `main`.

## 1. Get the development copy

**With git (recommended — lets you save and push your work):**

```powershell
git clone -b development https://github.com/Silewis37/the-edwin-protocol.git "Edwin-Dev"
cd Edwin-Dev
```

**Without git:** download https://github.com/Silewis37/the-edwin-protocol/archive/refs/heads/development.zip
and unzip it somewhere other than your normal Edwin folder. (You'll need git later to push changes back.)

## 2. Install it next to your normal Edwin

Windows (PowerShell, in the dev folder):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Dev
```

Linux / macOS:

```bash
./scripts/install.sh --dev
```

`-Dev` / `--dev` means: desktop mode, **port 8751** (the HUD is http://localhost:8751), shortcuts named
**The E.D.W.I.N. Protocol (Dev)**, its own `data` folder, and it never starts at login. Use `-Port 8760`
(`--port 8760`) for a different port. Both copies can run at the same time.

It starts empty: add your API key (or point it at your Ollama server) in its Settings. To copy your real setup,
stop the dev copy and copy your normal Edwin's `data\settings.json` into the dev folder's `data\` —
then set its port back: `.venv\Scripts\python -m edwin settings set port 8751`. Keep Discord, Telegram and the
phone line switched **off** in the dev copy (or use a separate test bot / number): two Edwins on one bot token or
Twilio number fight over the messages.

## Using VS Code

If you cloned with VS Code, the code is there but nothing is installed yet. Once:
**Terminal → Run Task… → "Edwin: set up this copy"** (creates `.venv`, installs everything, port 8751, own data).
Then **F5** (Run and Debug → *Edwin (dev)*) starts it at http://localhost:8751 — breakpoints work, Shift+F5 stops it.
Tasks also has **"Edwin: run tests"** and **"Edwin: check this install (doctor)"**. Install the *Python* extension
if VS Code offers it.

## 3. Run it while you work

From the dev folder:

```powershell
.venv\Scripts\python -m edwin serve --open        # Windows (Ctrl+C to stop; restart after Python changes)
```

```bash
.venv/bin/python -m edwin serve --open            # Linux / macOS
```

- **Python changes** (anything in `edwin/*.py`, `edwin/tools/*.py`): stop and start it again.
- **HUD changes** (`edwin/web/js`, `edwin/web/css`, `edwin/web/*.html`): just reload the browser page (Ctrl+F5).
- Logs: `data/edwin.log` · health check: `python -m edwin doctor`.

## 4. Where things are

| You want to… | Look in |
|---|---|
| Add a tool Edwin can use (a new skill) | `edwin/tools/` — copy a small module like `agents_tools.py`, then add its name to the list in `edwin/tools/__init__.py`. Or write a plugin: **PLUGINS.md** |
| Change how he thinks / his prompt | `edwin/prompts.py`, `edwin/agent.py`, `edwin/app.py` (`dynamic_context`) |
| Agents and modes (Forge, Ledger…) | `edwin/modes.py` (call-outs open a chat: `open_thread` / `return_thread`, setting `agent_new_chat` = new / reuse / off; the agent is stored in the chat's meta, kv `agent_threads` and `pre_callout_thread` per person; `VoicePipeline.callout` moves the HUD with a `thread_opened` event) |
| A new setting | `edwin/config.py` (the `Settings` class), and `edwin/integrations.py` for Settings → Integrations fields |
| An API endpoint the HUD calls | `edwin/server.py` |
| The HUD | `edwin/web/index.html`, `edwin/web/js/app.js`, `edwin/web/css/hud.css`; customizer `hud_custom.js`; widgets & agents `widgets_ui.js`; reactor drawing `reactor.js` |
| HUD widgets | `edwin/widgets.py` (data) + `widgets_ui.js` (display) |
| Voice | `edwin/voice/` |
| Phone, texts | `edwin/phone.py`, `edwin/sms.py` |
| Discord / Telegram | `edwin/discord_bot.py`, `edwin/telegram_bot.py` |
| Automations, morning brief | `edwin/routines.py` |

Rules worth keeping when you add things: secrets never go to the model; anything risky (spending, deleting,
sending, calling) uses `confirm=` on the tool so you get an Approve/Decline prompt; GitHub and QuickBooks stay
read-only / no payments.

## 5. Test before you save

```bash
python -m pip install -e .            # once, inside the dev copy's .venv
for t in tests/test_*.py; do python "$t" || echo "FAILED: $t"; done
```

On Windows PowerShell: `Get-ChildItem tests\test_*.py | ForEach-Object { python $_.FullName }`.
`tests/test_web_syntax.py` catches a JavaScript mistake that would blank the HUD.

## 6. Save and share your work

```powershell
git add -A
git commit -m "Describe what you changed"
git push                                  # goes to the development branch on GitHub
```

`data/` is never committed (it holds your keys and memories).

**Updating the dev copy:** `git pull` — or Settings → Plugins & updates → Update. On `development` the updater
only fast-forwards: if you have uncommitted changes it stops and tells you, and it never overwrites your code.
(On `main` it replaces local edits, because that copy is meant to be managed by Edwin.)

**Getting the latest `main` into development:** `git pull origin main` (fix any conflicts, then commit).

## 7. Ship it to your normal Edwin

Follow **[DEVELOPER_CHECKLIST.md](DEVELOPER_CHECKLIST.md)** step by step. The short version:

When a feature is ready, open a pull request on GitHub from **development → main**
(github.com/Silewis37/the-edwin-protocol → Pull requests → New → base `main`, compare `development`) and merge it.
To build new downloadable apps, bump the version in **both** `edwin/__init__.py` and `pyproject.toml` in that
merge — a version change on `main` runs the release build. Your normal Edwin then offers the update as usual.
