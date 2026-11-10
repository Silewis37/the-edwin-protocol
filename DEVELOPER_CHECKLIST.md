# Developer checklist: merging `development` into `main`

Follow this every time you ship. It keeps two promises:

- **Every existing user is told about the update.** Each merge produces a new version that every kind of
  install can see.
- **A new user never has to update straight after installing.** The installers people download are always built
  from the exact code on `main`.

---

## How each kind of install gets updates (why the rules below matter)

| Install | Updates from | Notices it |
|---|---|---|
| **Setup.exe, .deb, .run, or a downloaded zip** | The **Latest GitHub Release**. Because the repository is private, these copies need a GitHub token with read access to `the-edwin-protocol` in **Settings → Integrations → GitHub**. | Weekly alert (Friday 10:00 by default), or **Settings → Plugins & updates → Check for updates now** |
| **A git clone on `main`** | Commits on `main` | Same |
| **Your Dev copy** (`development`) | Commits on `development`; it never overwrites your own changes | Same |
| **New users** | Download the **Latest** release's installer | — |

So a merge into `main` only reaches installer users once a **new release** exists. A new release is only built
when the **version number goes up**.

> **Private repo:** only people with access to the repository can download the installers or update. If you want
> other people to install Edwin, make the repository (or a separate releases repository) public first. Until then,
> each person also needs their own GitHub token in Settings → Integrations → GitHub so their copy can update.

## The four rules

1. **Every merge into `main` raises the version**, in **both** `edwin/__init__.py` and `pyproject.toml`. The
   **Version check** on the pull request fails if you forget or if the two files don't match.
2. **Nothing goes onto `main` except through a pull request from `development`.** For extra safety, turn on
   GitHub → Settings → Branches → add rule for `main` → *Require a pull request before merging* and
   *Require status checks: Version check*.
3. **Don't tell anyone about a version until its release is finished.** The "Build apps" run must be green, and
   the release must show all 4 files.
4. **Never reuse or lower a version number, and never delete a release people may have installed.** Installed
   copies only ever move up, so a fix always gets a *new, higher* number.

**Version numbers** are `MAJOR.MINOR.PATCH`:

| Change | Example |
|---|---|
| Fixes only | 1.20.4 → **1.20.5** |
| New features | 1.20.5 → **1.21.0** |
| A big redesign or anything that breaks old settings | 1.21.0 → **2.0.0** |

---

## A. On `development`, before opening the pull request

- [ ] **Bring in anything new from `main`:** run `git pull origin main`, fix any conflicts, and commit.
- [ ] **Run every test**, with nothing failing:
  - Linux/Mac: `for t in tests/test_*.py; do python "$t" || echo "FAILED: $t"; done`
  - Windows: `Get-ChildItem tests\test_*.py | % { python $_.FullName }`
- [ ] **Try it in your Dev copy** (http://localhost:8751). After Python changes, restart it; after HUD changes,
  press Ctrl+F5.
  - [ ] The HUD loads with no blank screen, and the reactor and panels look right at your screen size.
  - [ ] A typed message gets a reply, and a spoken one ("Edwin, …") works.
  - [ ] Standby and wake, Settings opens, switching agents works, and an agent page (`/agent/forge`) loads.
  - [ ] Saying and typing "Forge, …" opens a new Forge chat (title has Forge's colour), and "Edwin, …" goes back to the chat from before.
  - [ ] Anything you changed works: phone, Discord, Google, widgets, and so on. Test with a separate bot or number
    if you have one.
  - [ ] `data/edwin.log` shows no new errors.
- [ ] **Raise the version** in `edwin/__init__.py` (`__version__ = "X.Y.Z"`) **and** `pyproject.toml`
  (`version = "X.Y.Z"`), using the same number in both.
- [ ] **Update the docs** if setup steps or settings changed (README, INSTALL.md, the guides in
  `edwin/data/guides/`).
- [ ] **Commit and push:** `git add -A`, then `git commit -m "X.Y.Z: what changed"`, then `git push`.

## B. Open and review the pull request

- [ ] On GitHub, go to **Pull requests → New pull request**, set **base: `main`** and **compare:
  `development`**, then **Create**.
- [ ] Wait for **Version check ✓**. If it shows ✗, its message says what to fix. Fix it on `development` and push,
  and the check runs again.
- [ ] Read **Files changed** and make sure:
  - [ ] Nothing from `data/` is included (settings, memories, keys).
  - [ ] No secrets are pasted in code. Search the diff for `sk-`, `ghp_`, `github_pat_`, `xoxb-`, `AC` followed by
    32 characters (a Twilio SID), `password =`.
  - [ ] There are no stray debug files or large files.

## C. Merge

- [ ] Press **Merge pull request**. Use **"Create a merge commit"**, not *Squash* or *Rebase*. Squashing makes
  `development` and `main` look different, and the next pull request then shows old changes again or conflicts.
- [ ] When GitHub offers **"Delete branch"**, **don't**. `development` stays.

## D. Confirm the release is finished, before telling anyone

- [ ] Open **Actions → Build apps**. The run for your merge should be green (about 1–2 minutes). If it's red, see
  *If something goes wrong*.
- [ ] Open **Releases**. **vX.Y.Z** should be marked **Latest** and have **4 files**:
  `The-EDWIN-Protocol-Setup.exe`, `the-edwin-protocol_all.deb`, `The-EDWIN-Protocol-Linux.run` and
  `SHA256SUMS.txt`. It stays a draft, invisible to users, until every file is uploaded.
- [ ] Download `The-EDWIN-Protocol-Setup.exe` and check that Windows Defender accepts it and it installs. To test
  a clean install without touching your PC, use Windows Sandbox (Windows Pro: "Turn Windows features on or off →
  Windows Sandbox").

## E. Confirm existing installs see it

- [ ] On your normal Edwin, open **Settings → Plugins & updates → Check for updates now**. It should say
  "vX.Y.Z is available". Press **Update**. After the restart, the Systems panel shows **vX.Y.Z**.
- [ ] On a copy installed from Setup.exe, the same check should work. If it says it can't see the releases, add
  the GitHub token in Settings → Integrations → GitHub.

## F. Keep `development` in step

- [ ] In your Dev copy, run `git pull origin main` and then `git push`. This brings `main`'s merge commit into
  `development`, so the next pull request only shows new work.

---

## If something goes wrong

| Problem | What to do |
|---|---|
| **Version check ✗** | Raise the version in both files on `development`, then push. |
| **Build apps ✗** | Open the run and read the red step. If it looks like a GitHub hiccup, press **Re-run jobs**. If it's a real error, fix it on `development`, **raise the version again** (for example X.Y.Z+1), push, and open a new pull request. Nobody was offered the broken version, because the release stays a draft until the build succeeds. |
| **A bad version reached users** | On the merged pull request, press **Revert**. That makes a new pull request that undoes it. Raise the version **higher** (never back down), then merge. Every install moves forward to the fixed version. One person can also use **Settings → Plugins & updates → Roll back last update**. |
| **Defender flags the new Setup.exe** | Report it as incorrectly detected at microsoft.com/wdsi/filesubmission. Meanwhile, people can install from source with `Install-Edwin.bat`. Signing the installer is the lasting fix. |
| **Urgent fix needed** | Use the same route: fix on `development`, raise the PATCH number, open a pull request and merge. It takes a few minutes and keeps every install in step. |
