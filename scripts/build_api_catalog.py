"""Build Edwin's public-API catalog from the community lists:
  • github.com/public-apis/public-apis
  • github.com/public-api-lists/public-api-lists
Entries are merged and de-duplicated (same docs URL, or same name + host).

Usage:  python scripts/build_api_catalog.py [README.md ...]
(without paths it downloads the latest READMEs from GitHub)

Classification ("is it free?"):
  free        Auth = No           → free, no account, callable immediately
  free_ua     Auth = User-Agent   → free, just needs a User-Agent header
  key         Auth = apiKey / X-Mashape-Key → free sign-up key normally required (most have free tiers;
                                    a few are paid-only — Edwin only calls them if you add a key)
  oauth       Auth = OAuth        → needs a full account login; listed for reference only
HTTP-only (no HTTPS) entries are kept in the list but never called automatically.
The APILayer promo block at the top of the README (paid suites) is skipped.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

SOURCES = [
    ("public-apis/public-apis", "https://raw.githubusercontent.com/public-apis/public-apis/master/README.md"),
    ("public-api-lists/public-api-lists",
     "https://raw.githubusercontent.com/public-api-lists/public-api-lists/master/README.md"),
]
OUT = Path(__file__).resolve().parent.parent / "edwin" / "data" / "public_apis.json"

ROW = re.compile(r"^\|\s*\[(?P<name>[^\]]+)\]\((?P<url>[^)]+)\)\s*\|\s*(?P<desc>.*?)\s*\|\s*(?P<auth>.*?)\s*\|"
                 r"\s*(?P<https>.*?)\s*\|\s*(?P<cors>.*?)\s*\|\s*$")


def classify(auth: str) -> str:
    a = auth.strip("` ").lower()
    if a in ("no", ""):
        return "free"
    if a == "user-agent":
        return "free_ua"
    if a in ("apikey", "x-mashape-key"):
        return "key"
    if a == "oauth":
        return "oauth"
    return "key"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _norm_url(u: str) -> str:
    p = urlparse(u.strip().lower())
    return (p.netloc.removeprefix("www.") + p.path.rstrip("/"))


def parse(text: str, source: str, apis: list[dict], seen: set) -> list[dict]:
    category = None
    skip = False
    for line in text.splitlines():
        if line.startswith("### "):
            category = line[4:].strip()
            skip = "APILayer" in category or "Sponsor" in category
            continue
        if skip or not category:
            continue
        m = ROW.match(line.strip())
        if not m:
            continue
        d = m.groupdict()
        d = {k: re.sub(r"\s+", " ", v).strip() for k, v in d.items()}
        url = d["url"].strip()
        k1 = _norm_url(url)
        k2 = (d["name"].lower(), urlparse(url).netloc.lower().removeprefix("www."))
        if k1 in seen or k2 in seen:
            for x in apis:   # remember it's listed in both
                if _norm_url(x["docs"]) == k1 and source not in x["sources"]:
                    x["sources"].append(source)
            continue
        seen.add(k1)
        seen.add(k2)
        api_id = slug(f"{category}-{d['name']}")
        n = 2
        while any(x["id"] == api_id for x in apis):
            api_id = slug(f"{category}-{d['name']}-{n}")
            n += 1
        apis.append({
            "id": api_id,
            "name": d["name"].strip(),
            "category": category,
            "description": d["desc"].strip(),
            "docs": url,
            "host": urlparse(url).netloc.lower(),
            "auth": d["auth"].strip("` ") or "No",
            "tier": classify(d["auth"]),
            "https": d["https"].strip().lower() == "yes",
            "cors": d["cors"].strip().lower(),
            "sources": [source],
        })
    return apis


def main() -> None:
    apis: list[dict] = []
    seen: set = set()
    if len(sys.argv) > 1:
        for i, path in enumerate(sys.argv[1:]):
            name = SOURCES[i][0] if i < len(SOURCES) else Path(path).stem
            parse(Path(path).read_text(encoding="utf-8"), name, apis, seen)
    else:
        for name, url in SOURCES:
            parse(urllib.request.urlopen(url, timeout=60).read().decode("utf-8"), name, apis, seen)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    cats = sorted({a["category"] for a in apis})
    summary = {t: sum(1 for a in apis if a["tier"] == t) for t in ("free", "free_ua", "key", "oauth")}
    OUT.write_text(json.dumps({"sources": [s for s, _ in SOURCES], "categories": cats,
                               "summary": summary, "apis": apis}, indent=1), encoding="utf-8")
    print(f"{len(apis)} APIs in {len(cats)} categories → {OUT}")
    print(summary)


if __name__ == "__main__":
    main()
