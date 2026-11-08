"""Weekly update alert: Fridays (configurable), once per week, only when a newer version is waiting."""
import asyncio
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin import updater  # noqa: E402
from edwin.app import Edwin  # noqa: E402


async def main():
    e = Edwin()
    S = e.scheduler
    notes = []

    async def notify(title, body, **k):
        notes.append((title, body))
    e.notify = notify
    fri = datetime(2026, 11, 13, 10, 30, tzinfo=e.tz)          # a Friday
    assert fri.weekday() == 4
    clock = {"now": fri}
    e.now = lambda: clock["now"]
    assert S.update_alert_due(fri)
    assert not S.update_alert_due(fri.replace(hour=9))           # before 10 am
    assert not S.update_alert_due(fri - timedelta(days=1))        # Thursday
    # a newer version is waiting → one alert with what's new
    updater.check = lambda: {"available": True, "current": "1.11.0", "latest": "1.12.0", "commits": 3,
                             "changes": ["phone echo fix", "weekly update alerts", "faster local AI"]}
    await S.check_for_update()
    assert len(notes) == 1 and "v1.12.0" in notes[0][0] and "phone echo fix" in notes[0][1] and "update protocol" in notes[0][1]
    assert not S.update_alert_due(fri.replace(hour=15))           # already done this week
    assert S.update_alert_due(fri + timedelta(days=7))            # next Friday
    # nothing new → no alert, but the week still counts as checked
    clock["now"] = fri + timedelta(days=7)
    updater.check = lambda: {"available": False, "current": "1.12.0", "latest": "1.12.0", "commits": 0, "changes": []}
    await S.check_for_update()
    assert len(notes) == 1 and not S.update_alert_due(fri + timedelta(days=7, hours=2))
    # another day and hour, or switched off
    e.settings.update_alert_day, e.settings.update_alert_hour = "monday", 8
    mon = datetime(2026, 11, 23, 8, 5, tzinfo=e.tz)
    assert S.update_alert_due(mon) and not S.update_alert_due(fri + timedelta(days=14))
    e.settings.update_alerts = False
    assert not S.update_alert_due(mon)
    # voice: "any updates?"
    updater.check = lambda: {"available": True, "current": "1.11.0", "latest": "1.12.0", "commits": 1, "changes": ["echo fix"]}
    out = await e.tools.tools["update_check"].handler({}, None)
    assert "v1.12.0" in out and "echo fix" in out
    # the real check against this repository works and changes nothing
    import importlib
    importlib.reload(updater)
    info = updater.check()
    assert "current" in info and ("error" in info or "available" in info), info
    print("update alert: all checks passed", {k: info.get(k) for k in ("current", "latest", "available", "error")})

asyncio.run(main())
