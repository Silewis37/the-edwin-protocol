"""Audio devices — give your speakers, headsets and mics nicknames, then have Edwin switch them.

  "Edwin, call the Arctis headphones 'headset'."
  "Edwin, switch to my headset."             (switches output — and input too if a mic has the same nickname)
  "Edwin, use the Maono for my mic."
  "Edwin, save this setup as gaming."        (or define profiles in Settings)
  "Edwin, gaming audio." / "Edwin, movie mode audio."
  "Edwin, set the speakers to 30 percent."   "Edwin, mute my mic."
  "Edwin, what's my audio set to?"

Windows: switches the real Windows default devices (all apps follow, like picking them in the sound menu), via the
Windows audio API in-process — no command windows. Linux desktops: PulseAudio/PipeWire (pactl). macOS: needs
`brew install switchaudio-osx`.

Install: Settings → Plugins & updates → Install plugin file(s) → pick this file
         (or:  .venv\\Scripts\\edwin plugin install examples\\plugins\\audio_devices.py)
"""
NAME = "Audio devices"
DESCRIPTION = "Nicknames for speakers/headsets/mics; switch output and input by voice, with saved setups (profiles)."
REQUIREMENTS = ["pycaw>=20240316; sys_platform == 'win32'", "comtypes>=1.4; sys_platform == 'win32'"]

INTEGRATION = {
    "id": "audiodevices",
    "name": "Audio devices",
    "category": "Plugins",
    "description": "Name your speakers, headsets and microphones, then ask Edwin to switch between them — one at a "
                   "time or as saved setups like 'gaming', 'music' or 'calls'. Also volume and mute.",
    "setup": (
        "Easiest: ask Edwin \"list my audio devices\", then \"call <device> <nickname>\". Or type them here.\n"
        "Nicknames, one per line:  nickname = output: part of the Windows name   or   nickname = input: …\n"
        "   headset = output: Arctis Nova\n   headset = input: Arctis Nova\n   speakers = output: Realtek\n"
        "   maono = input: Maono\n"
        "Setups, one per line:  name = output: nickname; input: nickname; output volume: 40; input volume: 80\n"
        "   gaming = output: headset; input: headset; output volume: 35\n   music = output: speakers; input: maono"
    ),
    "needs": [],
    "fields": [
        {"key": "audio_names", "label": "Device nicknames (nickname = output|input: part of device name)",
         "type": "list", "help": "e.g.  headset = output: Arctis Nova"},
        {"key": "audio_profiles", "label": "Setups (name = output: …; input: …; output volume: 40)",
         "type": "list", "help": "e.g.  gaming = output: headset; input: headset; output volume: 35"},
        {"key": "audio_comms_too", "label": "Also switch the 'communications' device (Discord, Teams, calls)",
         "type": "bool", "help": "On: calls follow your choice too. Off: only the main default device changes."},
    ],
}

PROTOCOLS = {
    "gaming audio": ("Switch to the gaming audio setup", ["Call audio_setup_use with name 'gaming'."]),
}

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys

from edwin.tools.base import Tool, ToolResult, schema

KINDS = ("output", "input")


# ════════════════════════════════════════════════════════════════════
# Back-ends: each returns plain dicts {"id", "name", "kind", "default"}
# ════════════════════════════════════════════════════════════════════
class WindowsAudio:
    """Windows Core Audio through pycaw/comtypes, run on a worker thread with its own COM apartment."""

    @staticmethod
    def _com(fn):
        import comtypes
        comtypes.CoInitialize()
        try:
            return fn()
        finally:
            comtypes.CoUninitialize()

    def list(self) -> list[dict]:
        def run():
            from pycaw.pycaw import AudioUtilities
            from pycaw.constants import DEVICE_STATE, EDataFlow, ERole
            out = []
            en = AudioUtilities.GetDeviceEnumerator()
            for flow, kind in ((EDataFlow.eRender, "output"), (EDataFlow.eCapture, "input")):
                try:
                    cur = en.GetDefaultAudioEndpoint(flow.value, ERole.eMultimedia.value).GetId()
                except Exception:
                    cur = ""
                try:
                    comm = en.GetDefaultAudioEndpoint(flow.value, ERole.eCommunications.value).GetId()
                except Exception:
                    comm = ""
                for d in AudioUtilities.GetAllDevices(flow.value, DEVICE_STATE.ACTIVE.value):
                    if d is None or not d.FriendlyName:
                        continue
                    out.append({"id": d.id, "name": str(d.FriendlyName), "kind": kind,
                                "default": d.id == cur, "communications": d.id == comm})
            return out
        return self._com(run)

    def set_default(self, dev_id: str, comms: bool) -> None:
        def run():
            import comtypes
            from pycaw.api.policyconfig import IPolicyConfig
            from pycaw.constants import CLSID_CPolicyConfigClient
            pc = comtypes.CoCreateInstance(CLSID_CPolicyConfigClient, IPolicyConfig, comtypes.CLSCTX_ALL)
            for role in ((0, 1, 2) if comms else (0, 1)):          # console, multimedia, (communications)
                hr = pc.SetDefaultEndpoint(dev_id, role)
                if isinstance(hr, int) and hr != 0:
                    raise OSError(f"Windows refused the switch (HRESULT {hr & 0xFFFFFFFF:#x})")
        self._com(run)

    def _endpoint(self, dev_id: str):
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.CreateDevice(AudioUtilities.GetDeviceEnumerator().GetDevice(dev_id)).EndpointVolume

    def get_volume(self, dev_id: str) -> tuple[int, bool]:
        def run():
            ev = self._endpoint(dev_id)
            return round(ev.GetMasterVolumeLevelScalar() * 100), bool(ev.GetMute())
        return self._com(run)

    def set_volume(self, dev_id: str, percent: float | None, mute: bool | None) -> None:
        def run():
            ev = self._endpoint(dev_id)
            if percent is not None:
                ev.SetMasterVolumeLevelScalar(max(0.0, min(100.0, float(percent))) / 100, None)
            if mute is not None:
                ev.SetMute(1 if mute else 0, None)
        self._com(run)


class PulseAudio:
    """Linux desktops (PulseAudio or PipeWire-pulse) via pactl."""

    @staticmethod
    def _pactl(*args) -> str:
        return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=10).stdout

    def list(self) -> list[dict]:
        out = []
        for kind, what, getdef in (("output", "sinks", "get-default-sink"), ("input", "sources", "get-default-source")):
            cur = self._pactl(getdef).strip()
            try:
                items = json.loads(self._pactl("-f", "json", "list", what) or "[]")
            except ValueError:
                items = []
            for d in items:
                if kind == "input" and d.get("monitor_source") is not None and str(d.get("name", "")).endswith(".monitor"):
                    continue
                out.append({"id": d["name"], "name": d.get("description") or d["name"], "kind": kind,
                            "default": d["name"] == cur, "communications": False})
        return out

    def set_default(self, dev_id: str, comms: bool) -> None:
        kind = "sink" if any(d["id"] == dev_id and d["kind"] == "output" for d in self.list()) else "source"
        subprocess.run(["pactl", f"set-default-{kind}", dev_id], check=True, timeout=10)

    def get_volume(self, dev_id: str) -> tuple[int, bool]:
        for d in self.list():
            if d["id"] == dev_id:
                k = "sink" if d["kind"] == "output" else "source"
                v = re.search(r"(\d+)%", self._pactl(f"get-{k}-volume", dev_id))
                m = "yes" in self._pactl(f"get-{k}-mute", dev_id)
                return (int(v.group(1)) if v else 0), m
        return 0, False

    def set_volume(self, dev_id: str, percent, mute) -> None:
        k = "sink" if any(d["id"] == dev_id and d["kind"] == "output" for d in self.list()) else "source"
        if percent is not None:
            subprocess.run(["pactl", f"set-{k}-volume", dev_id, f"{int(max(0, min(100, percent)))}%"], timeout=10)
        if mute is not None:
            subprocess.run(["pactl", f"set-{k}-mute", dev_id, "1" if mute else "0"], timeout=10)


class MacAudio:
    """macOS via SwitchAudioSource (brew install switchaudio-osx)."""

    def list(self) -> list[dict]:
        out = []
        for kind in KINDS:
            cur = subprocess.run(["SwitchAudioSource", "-c", "-t", kind], capture_output=True, text=True).stdout.strip()
            names = subprocess.run(["SwitchAudioSource", "-a", "-t", kind], capture_output=True, text=True).stdout
            for n in filter(None, (x.strip() for x in names.splitlines())):
                out.append({"id": n, "name": n, "kind": kind, "default": n == cur, "communications": False})
        return out

    def set_default(self, dev_id: str, comms: bool) -> None:
        kind = next((d["kind"] for d in self.list() if d["id"] == dev_id), "output")
        subprocess.run(["SwitchAudioSource", "-t", kind, "-s", dev_id], check=True)

    def get_volume(self, dev_id):
        raise OSError("Volume control per device isn't available on macOS here.")

    def set_volume(self, dev_id, percent, mute):
        raise OSError("Volume control per device isn't available on macOS here.")


def backend():
    if os.name == "nt":
        try:
            import pycaw  # noqa: F401
        except ImportError:
            raise OSError("The audio library isn't installed yet — reinstall this plugin or run "
                          ".venv\\Scripts\\pip install pycaw comtypes, then reload plugins.")
        return WindowsAudio()
    if sys.platform == "darwin":
        if not shutil.which("SwitchAudioSource"):
            raise OSError("On a Mac, install the helper first: brew install switchaudio-osx")
        return MacAudio()
    if shutil.which("pactl"):
        return PulseAudio()
    raise OSError("No sound system found on the computer Edwin runs on (a headless server has no speakers to switch). "
                  "Run Edwin on the computer whose audio you want to control.")


# ════════════════════════════════════════════════════════════════════
# Nicknames and setups (stored in this plugin's settings so you can edit them in the HUD too)
# ════════════════════════════════════════════════════════════════════
LINE = re.compile(r"^\s*(?P<nick>[^=]+?)\s*=\s*(?P<kind>output|input|speaker|speakers|mic|microphone)\s*:\s*(?P<dev>.+?)\s*$", re.I)


def _kind(word: str) -> str:
    return "input" if word.lower() in ("input", "mic", "microphone") else "output"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.replace("’", "'").lower()).strip()


def read_names(edwin) -> list[dict]:
    out = []
    for line in edwin.plugin_setting("audio_names", []) or []:
        m = LINE.match(str(line))
        if m:
            out.append({"nick": m["nick"].strip(), "kind": _kind(m["kind"]), "device": m["dev"].strip()})
    return out


def read_setups(edwin) -> dict[str, dict]:
    out = {}
    for line in edwin.plugin_setting("audio_profiles", []) or []:
        if "=" not in str(line):
            continue
        name, rest = (x.strip() for x in str(line).split("=", 1))
        spec = {}
        for part in rest.split(";"):
            if ":" in part:
                k, v = (x.strip() for x in part.split(":", 1))
                spec[_norm(k)] = v
        out[_norm(name)] = {"name": name, **spec}
    return out


def save(edwin, key: str, lines: list[str]) -> None:
    from edwin.config import update_settings
    update_settings({key: lines})
    edwin.on_settings_changed()


def resolve(devices: list[dict], names: list[dict], kind: str, wanted: str) -> tuple[dict | None, str]:
    """Find a device of `kind` from a nickname, a full name or part of a name. Returns (device, problem)."""
    pool = [d for d in devices if d["kind"] == kind]
    w = _norm(wanted)
    if not w:
        return None, "No device given."
    targets = [n["device"] for n in names if n["kind"] == kind and _norm(n["nick"]) == w] or [wanted]
    for t in targets:
        tn = _norm(t)
        exact = [d for d in pool if _norm(d["name"]) == tn]
        if exact:
            return exact[0], ""
        part = [d for d in pool if tn in _norm(d["name"])]
        if len(part) == 1:
            return part[0], ""
        if len(part) > 1:
            return None, (f"'{wanted}' matches several {kind} devices: " + "; ".join(d["name"] for d in part) +
                          ". Say which one, or give it a nickname.")
    # words in any order ("arctis headset" → "Headset (Arctis Nova 7)")
    words = w.split()
    loose = [d for d in pool if all(x in _norm(d["name"]) for x in words)]
    if len(loose) == 1:
        return loose[0], ""
    named = [n for n in names if n["kind"] == kind and _norm(n["nick"]) == w]
    if named:
        return None, (f"Your nickname '{wanted}' points at '{named[0]['device']}', but no connected {kind} device "
                      f"matches that — is it plugged in and turned on?")
    return None, (f"I can't find an {kind} device called '{wanted}'. Connected: " +
                  "; ".join(d["name"] for d in pool))


def nick_for(names: list[dict], d: dict) -> str:
    for n in names:
        if n["kind"] == d["kind"] and _norm(n["device"]) in _norm(d["name"]):
            return n["nick"]
    return ""


# ════════════════════════════════════════════════════════════════════
def tools(edwin):
    lock = asyncio.Lock()

    async def call(fn, *a):
        async with lock:
            return await asyncio.to_thread(fn, *a)

    async def devices():
        return await call(backend().list)

    def announce():
        # tell open HUDs that the system devices changed (Edwin's own mic/speaker follow when set to "Default")
        try:
            edwin.hub.broadcast_nowait({"type": "audio_devices"})
        except Exception:
            pass

    # ── list ──
    async def audio_devices(args, ctx):
        try:
            devs = await devices()
        except OSError as ex:
            return ToolResult(str(ex), is_error=True)
        names = read_names(edwin)
        lines = []
        for kind in KINDS:
            lines.append(f"{kind.upper()}S:")
            for d in [x for x in devs if x["kind"] == kind]:
                tags = [t for t, on in (("current", d["default"]), ("calls", d.get("communications"))) if on]
                nick = nick_for(names, d)
                lines.append(f"  - {d['name']}" + (f"  [nickname: {nick}]" if nick else "") +
                             (f"  ({', '.join(tags)})" if tags else ""))
        setups = read_setups(edwin)
        if setups:
            lines.append("SETUPS: " + ", ".join(s["name"] for s in setups.values()))
        return "\n".join(lines)

    # ── nicknames ──
    async def audio_nickname(args, ctx):
        kind, nick, dev = args.get("kind", "output"), (args.get("nickname") or "").strip(), (args.get("device") or "").strip()
        names = [n for n in read_names(edwin) if not (n["kind"] == kind and _norm(n["nick"]) == _norm(nick))]
        if args.get("remove"):
            save(edwin, "audio_names", [f"{n['nick']} = {n['kind']}: {n['device']}" for n in names])
            return f"Removed the {kind} nickname '{nick}'."
        try:
            found, problem = resolve(await devices(), [], kind, dev)
        except OSError as ex:
            return ToolResult(str(ex), is_error=True)
        if not found:
            return ToolResult(problem, is_error=True)
        names.append({"nick": nick, "kind": kind, "device": found["name"]})
        save(edwin, "audio_names", [f"{n['nick']} = {n['kind']}: {n['device']}" for n in names])
        return f"'{nick}' now means the {kind} device \"{found['name']}\"."

    # ── switch ──
    async def switch(kind: str, wanted: str, devs: list[dict], names: list[dict]) -> str:
        d, problem = resolve(devs, names, kind, wanted)
        if not d:
            raise LookupError(problem)
        if d["default"] and (d.get("communications") or not edwin.plugin_setting("audio_comms_too", True)):
            return f"{kind} already on {d['name']}"
        await call(backend().set_default, d["id"], bool(edwin.plugin_setting("audio_comms_too", True)))
        return f"{kind} → {d['name']}"

    async def audio_switch(args, ctx):
        out_w, in_w = (args.get("output") or "").strip(), (args.get("input") or "").strip()
        if not out_w and not in_w:
            return ToolResult("Tell me which output and/or input to use.", is_error=True)
        try:
            devs, names = await devices(), read_names(edwin)
            done = []
            if out_w:
                done.append(await switch("output", out_w, devs, names))
            if in_w:
                done.append(await switch("input", in_w, devs, names))
            # "switch to headset": if only an output was asked and a mic shares the nickname, switch it too
            if out_w and not in_w and args.get("match_input", True):
                if any(n["kind"] == "input" and _norm(n["nick"]) == _norm(out_w) for n in names):
                    done.append(await switch("input", out_w, devs, names))
        except (LookupError, OSError) as ex:
            return ToolResult(str(ex), is_error=True)
        announce()
        return "Done: " + "; ".join(done)

    # ── volume / mute ──
    async def audio_volume(args, ctx):
        kind = args.get("kind", "output")
        try:
            devs, names = await devices(), read_names(edwin)
            if args.get("device"):
                d, problem = resolve(devs, names, kind, args["device"])
                if not d:
                    return ToolResult(problem, is_error=True)
            else:
                d = next((x for x in devs if x["kind"] == kind and x["default"]), None)
                if not d:
                    return ToolResult(f"There's no default {kind} device.", is_error=True)
            if args.get("percent") is not None or args.get("mute") is not None:
                await call(backend().set_volume, d["id"], args.get("percent"), args.get("mute"))
            vol, muted = await call(backend().get_volume, d["id"])
        except OSError as ex:
            return ToolResult(str(ex), is_error=True)
        return f"{d['name']}: {vol}%{' (muted)' if muted else ''}"

    # ── setups ──
    async def audio_setup_use(args, ctx):
        s = read_setups(edwin).get(_norm(args.get("name", "")))
        if not s:
            have = ", ".join(x["name"] for x in read_setups(edwin).values()) or "none yet"
            return ToolResult(f"No audio setup called '{args.get('name')}'. Saved setups: {have}.", is_error=True)
        try:
            devs, names = await devices(), read_names(edwin)
            done = []
            for kind in KINDS:
                if s.get(kind):
                    done.append(await switch(kind, s[kind], devs, names))
            devs = await devices()
            for kind in KINDS:
                v = s.get(f"{kind} volume")
                if v:
                    d = next((x for x in devs if x["kind"] == kind and x["default"]), None)
                    if d:
                        await call(backend().set_volume, d["id"], float(re.sub(r"[^0-9.]", "", v) or 0), None)
                        done.append(f"{kind} volume {v.rstrip('%')}%")
        except (LookupError, OSError, ValueError) as ex:
            return ToolResult(str(ex), is_error=True)
        announce()
        return f"'{s['name']}' audio: " + "; ".join(done)

    async def audio_setup_save(args, ctx):
        name = (args.get("name") or "").strip()
        if not name:
            return ToolResult("Give the setup a name.", is_error=True)
        names = read_names(edwin)
        try:
            devs = await devices()
        except OSError as ex:
            return ToolResult(str(ex), is_error=True)
        parts = {}
        for kind in KINDS:
            given = (args.get(kind) or "").strip()
            if given:
                d, problem = resolve(devs, names, kind, given)
                if not d:
                    return ToolResult(problem, is_error=True)
                parts[kind] = given
            elif args.get("use_current", True):
                d = next((x for x in devs if x["kind"] == kind and x["default"]), None)
                if d:
                    parts[kind] = nick_for(names, d) or d["name"]
        for kind in KINDS:
            if args.get(f"{kind}_volume") is not None:
                parts[f"{kind} volume"] = str(int(args[f"{kind}_volume"]))
        line = f"{name} = " + "; ".join(f"{k}: {v}" for k, v in parts.items())
        lines = [x for x in (edwin.plugin_setting("audio_profiles", []) or [])
                 if _norm(str(x).split("=", 1)[0]) != _norm(name)]
        save(edwin, "audio_profiles", lines + [line])
        return f"Saved the '{name}' audio setup: " + "; ".join(f"{k}: {v}" for k, v in parts.items())

    async def audio_setup_delete(args, ctx):
        name = args.get("name", "")
        lines = [x for x in (edwin.plugin_setting("audio_profiles", []) or [])
                 if _norm(str(x).split("=", 1)[0]) != _norm(name)]
        save(edwin, "audio_profiles", lines)
        return f"Deleted the '{name}' audio setup."

    kind_prop = {"type": "string", "enum": list(KINDS), "description": "output = speakers/headphones, input = microphone"}
    return [
        Tool("audio_devices",
             "List this computer's audio output devices (speakers/headphones) and input devices (microphones), which "
             "are currently in use, their nicknames, and saved audio setups.",
             schema({}), audio_devices, group="audiodevices"),
        Tool("audio_nickname",
             "Give an audio device a nickname (e.g. call 'Speakers (Arctis Nova 7)' → 'headset'), or remove one. The "
             "same nickname can be used for an output and an input (a headset's speakers and its mic).",
             schema({"kind": kind_prop,
                     "device": {"type": "string", "description": "the device's name or a distinctive part of it"},
                     "nickname": {"type": "string"},
                     "remove": {"type": "boolean"}}, ["kind", "nickname"]),
             audio_nickname, group="audiodevices"),
        Tool("audio_switch",
             "Switch this computer's default audio output and/or input device (all apps follow). Accepts nicknames, "
             "full names or part of a name. If only an output is given and a mic has the same nickname, the mic "
             "switches too unless match_input is false.",
             schema({"output": {"type": "string"}, "input": {"type": "string"},
                     "match_input": {"type": "boolean"}}),
             audio_switch, group="audiodevices"),
        Tool("audio_volume",
             "Get or set the volume (0-100) and/or mute of an audio device — the current one by default.",
             schema({"kind": kind_prop, "device": {"type": "string"},
                     "percent": {"type": "number", "minimum": 0, "maximum": 100},
                     "mute": {"type": "boolean"}}),
             audio_volume, group="audiodevices"),
        Tool("audio_setup_use",
             "Switch to a saved audio setup (e.g. 'gaming', 'music', 'calls', 'movie'): output, input and volumes.",
             schema({"name": {"type": "string"}}, ["name"]), audio_setup_use, group="audiodevices"),
        Tool("audio_setup_save",
             "Save an audio setup by name. Unspecified output/input default to what's in use right now, so 'save this "
             "as gaming' just works.",
             schema({"name": {"type": "string"}, "output": {"type": "string"}, "input": {"type": "string"},
                     "output_volume": {"type": "number"}, "input_volume": {"type": "number"},
                     "use_current": {"type": "boolean"}}, ["name"]),
             audio_setup_save, group="audiodevices"),
        Tool("audio_setup_delete", "Delete a saved audio setup.",
             schema({"name": {"type": "string"}}, ["name"]), audio_setup_delete, group="audiodevices"),
    ]
