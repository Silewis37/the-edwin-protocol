"""Plugins: drop a .py file in data/plugins/ and Edwin gains new tools, integrations and protocols.

A plugin is a normal Python file:

    NAME = "Coffee shop"                 # shown in Settings → Plugins
    DESCRIPTION = "Orders my usual."     # optional
    REQUIREMENTS = ["some-package>=1.0"] # optional, installed automatically
    INTEGRATION = {                      # optional: a card in Settings → Integrations with its own settings
        "id": "coffee", "name": "Coffee shop", "category": "Plugins", "description": "...",
        "fields": [{"key": "coffee_api_key", "label": "API key", "type": "secret"}],
        "setup": "Where to get the key…",
    }
    PROTOCOLS = {"coffee run": ("Order the usual", ["Call coffee_order with my usual", "Tell me the ETA"])}

    from edwin.tools.base import Tool, schema

    def tools(edwin):
        async def order(args, ctx):
            key = edwin.plugin_setting("coffee_api_key")
            ...
            return "Ordered."
        return [Tool("coffee_order", "Order a coffee", schema({"size": {"type": "string"}}), order,
                     group="coffee", confirm="ask")]

Plugins live in data/, so updates never overwrite them. They run with Edwin's permissions — only install
plugins you wrote or trust.
"""
from __future__ import annotations

import importlib.util
import json
import logging
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from . import integrations as integ

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.plugins")

TEMPLATE = '''"""{name} — an Edwin plugin."""
NAME = "{name}"
DESCRIPTION = "{description}"
REQUIREMENTS = []   # e.g. ["requests>=2.31"]

from edwin.tools.base import Tool, schema


def tools(edwin):
    async def hello(args, ctx):
        return f"Hello from the {name} plugin, {{ctx.person.name}}!"

    return [Tool("{slug}_hello", "Example tool from the {name} plugin.", schema({{}}), hello, group="core")]
'''


class PluginManager:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.dir = edwin.settings.data_path / "plugins"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.loaded: dict[str, dict] = {}

    def disabled(self) -> set[str]:
        return set(self.edwin.db.kv_get("plugins_disabled", []))

    def load_all(self) -> None:
        # forget previous plugin tools/integrations, then load fresh (hot reload)
        for info in self.loaded.values():
            for t in info.get("tools", []):
                self.edwin.tools.tools.pop(t, None)
            iid = info.get("integration")
            if iid:
                integ.CATALOG[:] = [i for i in integ.CATALOG if i.id != iid]
                integ.BY_ID.pop(iid, None)
        self.loaded.clear()
        off = self.disabled()
        for path in sorted(self.dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            info = {"file": path.name, "status": "off" if path.stem in off else "", "tools": [], "error": ""}
            self.loaded[path.stem] = info
            if path.stem in off:
                continue
            try:
                raw = path.read_bytes()
                if b"\r" in raw:   # repair files saved by older versions (CR CR LF line endings)
                    self.save_code(path, raw.decode("utf-8", "replace"))
                mod_name = f"edwin_plugin_{path.stem}"
                spec = importlib.util.spec_from_file_location(mod_name, path)
                mod = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = mod
                spec.loader.exec_module(mod)  # type: ignore[union-attr]
                info["name"] = getattr(mod, "NAME", path.stem)
                info["description"] = getattr(mod, "DESCRIPTION", "")
                if hasattr(mod, "INTEGRATION"):
                    d = dict(mod.INTEGRATION)
                    fields = [integ.F(**f) for f in d.pop("fields", [])]
                    i = integ.Integration(fields=fields, **{k: v for k, v in d.items()
                                                            if k in ("id", "name", "category", "description",
                                                                     "cost", "needs", "default_on", "setup",
                                                                     "tools_hint")})
                    i.category = i.category or "Plugins"
                    integ.CATALOG.append(i)
                    integ.BY_ID[i.id] = i
                    info["integration"] = i.id
                for t in (mod.tools(self.edwin) if hasattr(mod, "tools") else []):
                    self.edwin.tools.add(t)
                    info["tools"].append(t.name)
                for pname, (desc, steps) in getattr(mod, "PROTOCOLS", {}).items():
                    self.edwin.db.execute(
                        "INSERT INTO protocols(name,description,steps,builtin,created) VALUES(?,?,?,0,?) "
                        "ON CONFLICT(name) DO UPDATE SET description=excluded.description, steps=excluded.steps",
                        (pname.lower(), desc, json.dumps(steps), time.time()))
                info["status"] = "loaded"
            except Exception as ex:
                info["status"] = "error"
                info["error"] = f"{type(ex).__name__}: {ex}"
                log.warning("plugin %s failed: %s", path.name, ex)

    def list(self) -> list[dict]:
        return [{"id": k, **v} for k, v in self.loaded.items()]

    def set_enabled(self, pid: str, on: bool) -> None:
        off = self.disabled()
        off.discard(pid) if on else off.add(pid)
        self.edwin.db.kv_set("plugins_disabled", sorted(off))
        self.load_all()

    @staticmethod
    def clean(code: str) -> str:
        """One newline style. Windows' text mode turned uploaded CRLF files into CR CR LF, which breaks lines that
        end with a backslash continuation (SyntaxError on load)."""
        import re
        return re.sub(r"\r+\n", "\n", code.lstrip("\ufeff")).replace("\r", "\n")

    @classmethod
    def save_code(cls, path: Path, code: str) -> None:
        path.write_bytes(cls.clean(code).encode("utf-8"))   # bytes: no newline translation on Windows

    def write(self, name: str, code: str) -> Path:
        import re
        slug = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")[:40] or "plugin"
        path = self.dir / f"{slug}.py"
        code = self.clean(code)
        compile(code, str(path), "exec")  # syntax check before saving
        self.save_code(path, code)
        return path

    def remove(self, pid: str) -> bool:
        p = self.dir / f"{pid}.py"
        if p.exists():
            p.rename(p.with_suffix(".py.removed"))
            self.load_all()
            return True
        return False
