"""App discovery, matching and launching (with fake Steam libraries and .desktop files)."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_apps():
    from edwin import apps
    tmp = Path(tempfile.mkdtemp())
    steam = tmp / "Steam"
    (steam / "steamapps").mkdir(parents=True)
    lib2 = tmp / "Games" / "SteamLibrary"
    (lib2 / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(
        f'"libraryfolders"\n{{\n "0" {{ "path" "{steam}" }}\n "1" {{ "path" "{lib2}" }}\n}}')
    def acf(d, aid, name):
        (d / "steamapps" / f"appmanifest_{aid}.acf").write_text(f'"AppState"\n{{\n "appid" "{aid}"\n "name" "{name}"\n}}')
    acf(steam, 739630, "Phasmophobia")
    acf(lib2, 252950, "Rocket League®")
    acf(lib2, 228980, "Steamworks Common Redistributables")
    found = apps.scan_steam([steam])
    names = {a["name"]: a["target"] for a in found}
    assert names == {"Phasmophobia": "steam://rungameid/739630", "Rocket League®": "steam://rungameid/252950"}, names

    dd = tmp / "applications"
    dd.mkdir()
    (dd / "org.roblox.desktop").write_text("[Desktop Entry]\nType=Application\nName=Roblox Player\nExec=roblox\n")
    (dd / "discord.desktop").write_text("[Desktop Entry]\nType=Application\nName=Discord\nExec=discord\n")
    (dd / "hidden.desktop").write_text("[Desktop Entry]\nType=Application\nName=Hidden\nNoDisplay=true\n")
    (dd / "uninstall.desktop").write_text("[Desktop Entry]\nType=Application\nName=Uninstall Foo\n")
    lin = apps.scan_linux([dd])
    assert sorted(a["name"] for a in lin) == ["Discord", "Roblox Player"]

    idx = apps.AppIndex(tmp / "cache.json")
    idx.apps = found + lin + [{"name": "Google Chrome", "kind": "app", "target": "x", "source": "t"},
                              {"name": "Minecraft Launcher", "kind": "app", "target": "y", "source": "t"},
                              {"name": "Microsoft Excel", "kind": "app", "target": "z", "source": "t"},
                              {"name": "Microsoft Edge", "kind": "app", "target": "e", "source": "t"}]
    import time
    idx.scanned = time.time()
    r = lambda q: (idx.resolve(q)[0] or {}).get("name")  # noqa: E731
    assert r("Phasmophobia") == "Phasmophobia"
    assert r("phasmo") == "Phasmophobia"
    assert r("roblox") == "Roblox Player"
    assert r("rocket league") == "Rocket League®"
    assert r("chrome") == "Google Chrome"
    assert r("minecraft") == "Minecraft Launcher"
    assert r("excel") == "Microsoft Excel"
    assert r("discrod") == "Discord"            # typo
    assert r("photoshop") is None
    best, alts = idx.resolve("microsoft")
    assert best is None and len(alts) >= 2      # ambiguous → ask
    res = apps.handle("launch", {"name": "photoshop"}, idx)
    assert not res["ok"]
    print("APPS OK")


if __name__ == "__main__":
    test_apps()
