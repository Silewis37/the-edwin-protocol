"""Audio devices plugin: nicknames, switching, setups and volume against a fake sound system."""
import asyncio
import importlib.util
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("audio_devices", ROOT / "examples/plugins/audio_devices.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class Fake:
    def __init__(self):
        self.devs = [
            {"id": "o1", "name": "Speakers (Realtek(R) Audio)", "kind": "output", "default": True, "communications": True},
            {"id": "o2", "name": "Headphones (Arctis Nova 7)", "kind": "output", "default": False, "communications": False},
            {"id": "o3", "name": "LG ULTRAGEAR (NVIDIA High Definition Audio)", "kind": "output", "default": False, "communications": False},
            {"id": "i1", "name": "MIC In 1/2 (Maono ProStudio 2x2 lite)", "kind": "input", "default": True, "communications": True},
            {"id": "i2", "name": "Microphone (Arctis Nova 7)", "kind": "input", "default": False, "communications": False},
            {"id": "i3", "name": "Microphone (C920 HD Pro Webcam)", "kind": "input", "default": False, "communications": False},
        ]
        self.vol = {}

    def list(self):
        return [dict(d) for d in self.devs]

    def set_default(self, dev_id, comms):
        kind = next(d["kind"] for d in self.devs if d["id"] == dev_id)
        for d in self.devs:
            if d["kind"] == kind:
                d["default"] = d["id"] == dev_id
                if comms:
                    d["communications"] = d["id"] == dev_id

    def get_volume(self, dev_id):
        return self.vol.get(dev_id, (50, False))

    def set_volume(self, dev_id, p, m):
        v, mu = self.get_volume(dev_id)
        self.vol[dev_id] = (round(p) if p is not None else v, m if m is not None else mu)


fake = Fake()
mod.backend = lambda: fake


class Hub:
    events = []
    def broadcast_nowait(self, e): self.events.append(e)


class Edwin:
    def __init__(self): self.s = {"audio_comms_too": True}; self.hub = Hub()
    def plugin_setting(self, k, d=None): return self.s.get(k, d)
    def on_settings_changed(self): pass


ed = Edwin()
mod.save = lambda edwin, k, lines: edwin.s.__setitem__(k, lines)
T = {t.name: t for t in mod.tools(ed)}


def run(_tool, **a):
    out = asyncio.run(T[_tool].handler(a, None))
    return out if isinstance(out, str) else (("ERROR: " if out.is_error else "") + str(out.content))


def cur(kind):
    return next(d["name"] for d in fake.devs if d["kind"] == kind and d["default"])


print(run("audio_devices"))
assert "Arctis" in run("audio_nickname", kind="output", device="arctis", nickname="headset")
assert "Arctis" in run("audio_nickname", kind="input", device="arctis", nickname="headset")
assert "Realtek" in run("audio_nickname", kind="output", device="realtek", nickname="speakers")
assert "Maono" in run("audio_nickname", kind="input", device="maono", nickname="Maono")
r = run("audio_nickname", kind="input", device="microphone", nickname="x")
assert r.startswith("ERROR") and "several" in r, r                     # ambiguous
print(run("audio_switch", output="headset"))
assert "Arctis" in cur("output") and "Arctis" in cur("input")         # output nickname also switched the mic
print(run("audio_switch", output="speakers", input="maono"))
assert "Realtek" in cur("output") and "Maono" in cur("input")
print(run("audio_switch", output="LG"))                               # part of a name
assert "LG" in cur("output")
r = run("audio_switch", output="bluetooth earbuds")
assert r.startswith("ERROR") and "Connected" in r, r
print(run("audio_setup_save", name="Gaming", output="headset", input="headset", output_volume=35))
print(run("audio_switch", output="speakers", input="webcam"))
print(run("audio_setup_use", name="gaming"))
assert "Arctis" in cur("output") and "Arctis" in cur("input") and fake.vol["o2"][0] == 35
print(run("audio_setup_save", name="music"))                           # save current
assert "music" in ed.s["audio_profiles"][-1] and "headset" in ed.s["audio_profiles"][-1]
print(run("audio_volume", percent=20)); print(run("audio_volume", kind="input", mute=True))
assert fake.vol["i2"][1] is True
r = run("audio_setup_use", name="party")
assert r.startswith("ERROR") and "Gaming" in r
print(run("audio_devices"))
assert ed.hub.events and ed.hub.events[-1]["type"] == "audio_devices"
# HUD-edited lines with curly apostrophes / "mic:" spelling
ed.s["audio_names"].append("Sam’s cam = mic: C920")
print(run("audio_switch", input="sam's cam")); assert "C920" in cur("input")
print("audio plugin: all checks passed")
