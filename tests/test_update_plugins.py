"""Plugins, updates (zip + rollback) and Discord trigger parsing."""
from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def test_discord_triggers():
    sys.path.insert(0, str(HERE))
    from edwin.discord_bot import match_trigger, split_message
    tr = ["edwin -", "edwin ~", "edwin,", "edwin:"]
    assert match_trigger("Edwin - what's the weather?", tr) == "what's the weather?"
    assert match_trigger("edwin~ hi", tr) == "hi"
    assert match_trigger("Edwin — turn it up", tr) == "turn it up"
    assert match_trigger("EDWIN ~ yo", tr) == "yo"
    assert match_trigger("Edwin, play music", tr) == "play music"
    assert match_trigger("hey everyone, edwin - is cool", tr) is None
    assert match_trigger("Edwina - hello", tr) is None
    parts = split_message("a" * 5000)
    assert all(len(p) <= 2000 for p in parts) and "".join(parts) == "a" * 5000
    code = "intro\n\n```\n" + "x = 1\n" * 500 + "```\n\nend"
    parts = split_message(code)
    assert all(p.count("```") % 2 == 0 for p in parts), [p.count("```") for p in parts]


def test_plugins_and_update():
    # work on a disposable copy of the project
    work = Path(tempfile.mkdtemp()) / "Edwin"
    shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("data", "__pycache__", ".venv"))
    data = work / "data"
    os.environ.update({"EDWIN_DATA_DIR": str(data), "EDWIN_STT_PROVIDER": "browser", "EDWIN_SPEAKER_ID": "false",
                       "EDWIN_PRESENCE_LAN_SCAN": "false"})
    for m in [m for m in sys.modules if m == "edwin" or m.startswith("edwin.")]:
        del sys.modules[m]
    sys.path.insert(0, str(work))
    from edwin.config import load_settings
    s = load_settings()
    plugdir = s.data_path / "plugins"
    plugdir.mkdir(parents=True, exist_ok=True)
    (plugdir / "coffee.py").write_text('''
NAME = "Coffee"
DESCRIPTION = "Test plugin"
INTEGRATION = {"id": "coffee", "name": "Coffee shop", "category": "Plugins", "description": "Orders coffee",
               "needs": ["coffee_api_key"], "fields": [{"key": "coffee_api_key", "label": "Key", "type": "secret"}]}
PROTOCOLS = {"coffee run": ("Get coffee", ["Order the usual"])}
from edwin.tools.base import Tool, schema
def tools(edwin):
    async def order(a, ctx):
        return "ordered with " + str(edwin.plugin_setting("coffee_api_key"))
    return [Tool("coffee_order", "Order coffee", schema({}), order, group="coffee")]
''')
    (plugdir / "broken.py").write_text("def tools(edwin):\n    raise RuntimeError('boom')\n")
    from edwin.app import Edwin
    e = Edwin(s)
    st = {p["id"]: p for p in e.plugins.list()}
    assert st["coffee"]["status"] == "loaded" and st["broken"]["status"] == "error", st
    assert e.tools.get("coffee_order") is None            # integration needs its key first
    from edwin.config import update_settings
    update_settings({"coffee_api_key": "K123"})
    assert e.tools.get("coffee_order") is not None
    assert e.settings.public_dict()["coffee_api_key"] is True   # secret masked
    from edwin import protocols
    assert protocols.find(e.db, "coffee run")
    e.plugins.set_enabled("coffee", False)
    assert e.tools.tools.get("coffee_order") is None
    e.plugins.set_enabled("coffee", True)
    assert e.tools.tools.get("coffee_order") is not None

    # update from a zip that bumps the version, then roll back
    from edwin import updater
    (work / "edwin" / "obsolete_module.py").write_text("x = 1\n")
    newzip = io.BytesIO()
    with zipfile.ZipFile(newzip, "w") as z:
        for f in (HERE / "edwin").rglob("*"):
            if f.is_file() and "__pycache__" not in f.parts:
                arc = "New Edwin/" + f.relative_to(HERE).as_posix()
                data_bytes = f.read_bytes()
                if f.name == "__init__.py" and f.parent.name == "edwin":
                    data_bytes = b'__version__ = "9.9.9"\n'
                z.writestr(arc, data_bytes)
        z.writestr("New Edwin/README.md", "new readme")
        z.writestr("New Edwin/data/settings.json", "{}")   # must be ignored
    zpath = Path(tempfile.mkdtemp()) / "New-Edwin.zip"
    zpath.write_bytes(newzip.getvalue())
    settings_before = (data / "settings.json").read_text()
    b = updater.backup()
    updater.fetch(str(zpath))
    assert updater._read_version() == "9.9.9"
    assert not (work / "edwin" / "obsolete_module.py").exists()       # package replaced wholesale
    assert (work / "README.md").read_text() == "new readme"
    assert (data / "settings.json").read_text() == settings_before      # data untouched
    assert (plugdir / "coffee.py").exists()
    updater._apply_zip_from_backup(b)
    assert updater._read_version() != "9.9.9"
    print("PLUGINS + UPDATE OK")


if __name__ == "__main__":
    test_discord_triggers()
    print("DISCORD OK")
    test_plugins_and_update()
