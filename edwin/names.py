"""The assistant's name(s): one global name (default "Edwin"), an optional software name, extra wake words, and a
personal name per person ("Jess calls him Friday"). Everything user-facing goes through here."""
from __future__ import annotations

import re

# Common speech-recognition mishearings for popular assistant names (lower case).
MISHEARINGS = {
    "edwin": {"edwyn", "ed win", "erwin", "edwine", "edwin's"},
    "jarvis": {"jervis", "javis", "jarvas", "jarvus", "service"},
    "friday": {"fryday", "friday's"},
    "edith": {"edit", "edith's", "eddith"},
    "orion": {"o'ryan", "orian", "o ryan", "o'brien"},
    "karen": {"caron", "karin"},
    "alfred": {"alfie", "al fred"},
    "nova": {"no va"},
    "max": {"macs", "mac's"},
}
NOT_A_WAKE = {"service"}    # mishearings too common in normal speech to accept on their own


def split_names(raw: str) -> list[str]:
    return [n.strip() for n in re.split(r"[,;/|\n]+", raw or "") if n.strip()]


def wake_names(settings, people_names: list[str] | None = None) -> list[str]:
    """Every name that wakes the assistant: the wake word(s), the assistant's name, and each person's own name for it."""
    out: list[str] = []
    for n in split_names(settings.wake_word) + [settings.assistant_name] + list(people_names or []):
        if n and n.lower() not in (x.lower() for x in out):
            out.append(n)
    return out or ["Edwin"]


def variants(names: list[str]) -> set[str]:
    v: set[str] = set()
    for n in names:
        low = n.lower().strip()
        v.add(low)
        v |= MISHEARINGS.get(low, set()) - NOT_A_WAKE
        if " " in low:
            v.add(low.replace(" ", ""))
    return {x for x in v if x}


def app_name(settings) -> str:
    return (getattr(settings, "app_name", "") or settings.assistant_name or "Edwin").strip()


PRODUCT = "The E.D.W.I.N. Protocol"   # the software's own name (installers, shortcuts, window title by default)


def safe_filename(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .") or "Edwin"
