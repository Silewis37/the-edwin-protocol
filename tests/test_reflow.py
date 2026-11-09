"""HUD reflow (nothing squeezed on top of its neighbour) and Whisper's 'no no no no…' loops being cut back."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from edwin.voice.stt import clean_transcript, collapse_loops  # noqa: E402

out = collapse_loops("Why did this just say " + "no " * 150)
assert out == "Why did this just say no no…", out
assert collapse_loops("go go go") == "go go go"                         # short real repeats stay
assert collapse_loops("ha ha ha ha ha that is funny") == "ha ha… that is funny"
assert collapse_loops("turn it off, " * 5 + "now").count("turn it off") == 2
assert collapse_loops("the cat sat on the mat") == "the cat sat on the mat"
assert clean_transcript("you") == "" and clean_transcript("Thank you " * 30) == ""

css = (ROOT / "edwin/web/css/hud.css").read_text()
rule = re.search(r"\.center > \*, \.rail > \*, \.zone-side > \*[^{]*\{\s*flex-shrink:\s*0", css)
assert rule, "columns must keep items at their natural height"
assert re.search(r"\.caption \{[^}]*max-height", css[css.index("reflow"):]), "caption should cap and scroll"
print("reflow OK")

# fit to screen: sizes inside the zoomed HUD never use raw vh/vw (they'd be enlarged twice), and 'fit' is a saved look key
app_rules = css.split("\n")
raw = [ln for ln in app_rules if re.search(r"(?<![\w.(])\d+(\.\d+)?v[hw]\b", ln)
       and any(k in ln for k in (".reactor", ".zone-side", ".transcript", ".center"))]
assert not raw, raw
assert "--vu: calc(1vh / var(--hud-zoom))" in css
js = (ROOT / "edwin/web/js/hud_custom.js").read_text()
assert "export function fitFactor" in js and "fit: true" in js
from edwin.hud import sanitize  # noqa: E402
assert sanitize({"fit": False}).get("fit") is False
print("fit OK")
