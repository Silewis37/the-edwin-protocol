"""'Run update protocol': starts an update immediately with no confirmation, owner only."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["EDWIN_DATA_DIR"] = tempfile.mkdtemp()

from edwin import updater  # noqa: E402
from edwin.app import Edwin  # noqa: E402
from edwin.voice import pipeline  # noqa: E402

STARTED, SAID = [], []
updater.start_background = lambda args, log, hub=None: (STARTED.append(args), log.write_text("@@STEP backup\n"))


async def fake_say(e, cid, text):
    SAID.append(text)


class Client:
    id = "c1"; session_id = "main"; speaker = None; kind = "hud"; voice_out = True; speak_typed = False


async def main():
    e = Edwin()
    pipeline.say = fake_say
    async def no_model(*a, **k): raise AssertionError("the update protocol must not need Claude")
    e.agent.respond = no_model
    async def emit(ev, **kw): pass
    e.hub.emit = emit
    owner, c = e.people.owner(), Client()

    await e.voice.handle_text(c, "Edwin, run update protocol", owner, mode="wake", source="voice")
    assert len(STARTED) == 1 and STARTED[0][-1] == "update", STARTED
    assert "Update protocol engaged" in SAID[-1], SAID
    # a second request while it's running doesn't start another
    await e.voice.run_turn(c, "run the update protocol", owner, source="text")
    assert len(STARTED) == 1
    # typed, later (previous one finished)
    (e.settings.data_path / "update.log").write_text("@@STEP backup\n@@DONE 9\n@@STEP restart\n")
    await e.voice.run_turn(c, "Engage the update protocol.", owner, source="text")
    assert len(STARTED) == 2
    # not the owner → refused
    from edwin.people import Person
    guest = Person(id=None, name="Guest", role="guest")
    (e.settings.data_path / "update.log").write_text("@@STEP restart\n")
    await e.voice.run_turn(c, "run update protocol", guest, source="text")
    assert len(STARTED) == 2 and "Only the owner" in SAID[-1]
    # Claude engaging it through the protocol tool (looser wording) also starts it directly
    from edwin.tools import core
    from edwin.tools.base import ToolContext
    T = {t.name: t for t in core.tools(e)}
    ctx = ToolContext(edwin=e, session_id="main", person=owner, client_id="c1")
    out = await T["protocol_run"].handler({"name": "update"}, ctx)
    assert "Update started" in str(out) and len(STARTED) == 3
    print("update protocol: all checks passed")

asyncio.run(main())
