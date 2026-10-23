"""Free web APIs: weather, sports, markets, news, knowledge, maps, world, TV, website monitor,
and the 2,500+ API public catalog with a safe generic HTTP caller."""
from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

from .base import Tool, ToolContext, ToolResult, schema

WMO = {0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
       82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
       96: "thunderstorm with hail", 99: "severe thunderstorm with hail"}

ESPN_LEAGUES = {
    "nfl": ("football", "nfl"), "ncaaf": ("football", "college-football"), "college football": ("football", "college-football"),
    "nba": ("basketball", "nba"), "wnba": ("basketball", "wnba"), "ncaab": ("basketball", "mens-college-basketball"),
    "college basketball": ("basketball", "mens-college-basketball"), "ncaaw": ("basketball", "womens-college-basketball"),
    "mlb": ("baseball", "mlb"), "nhl": ("hockey", "nhl"), "mls": ("soccer", "usa.1"), "epl": ("soccer", "eng.1"),
    "premier league": ("soccer", "eng.1"), "la liga": ("soccer", "esp.1"), "serie a": ("soccer", "ita.1"),
    "bundesliga": ("soccer", "ger.1"), "ligue 1": ("soccer", "fra.1"), "champions league": ("soccer", "uefa.champions"),
    "nwsl": ("soccer", "usa.nwsl"), "world cup": ("soccer", "fifa.world"), "f1": ("racing", "f1"),
    "nascar": ("racing", "nascar-premier"), "pga": ("golf", "pga"), "lpga": ("golf", "lpga"), "ufc": ("mma", "ufc"),
    "atp": ("tennis", "atp"), "wta": ("tennis", "wta"),
}
ESPN = "https://site.api.espn.com/apis/site/v2/sports"

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "public_apis.json"


def _private_host(host: str) -> bool:
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return True
    except Exception:
        return True
    return False


def tools(edwin) -> list[Tool]:
    s = lambda: edwin.settings  # noqa: E731

    async def get_json(url: str, **kw):
        r = await edwin.http.get(url, **kw)
        r.raise_for_status()
        return r.json()

    async def where(a: dict) -> tuple[float, float, str]:
        loc = (a.get("location") or "").strip()
        if loc:
            return await edwin.geocode(loc)
        return await edwin.home_coords()

    # ── weather ─────────────────────────────────────────────────────
    async def weather(a, ctx):
        lat, lon, label = await where(a)
        imperial = s().units == "imperial"
        q = {"latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": min(int(a.get("days", 3)), 16),
             "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,"
                        "wind_gusts_10m,precipitation,is_day,uv_index",
             "hourly": "temperature_2m,precipitation_probability,weather_code",
             "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                      "precipitation_sum,sunrise,sunset,uv_index_max,wind_speed_10m_max"}
        if imperial:
            q.update(temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch")
        d = await get_json("https://api.open-meteo.com/v1/forecast", params=q)
        tu = "°F" if imperial else "°C"
        wu = "mph" if imperial else "km/h"
        c = d["current"]
        lines = [f"Weather for {label}: now {c['temperature_2m']:.0f}{tu} (feels {c['apparent_temperature']:.0f}{tu}), "
                 f"{WMO.get(c['weather_code'], '?')}, humidity {c['relative_humidity_2m']}%, wind {c['wind_speed_10m']:.0f} {wu} "
                 f"(gusts {c['wind_gusts_10m']:.0f}), UV {c.get('uv_index', '?')}."]
        h = d["hourly"]
        now_i = next((i for i, t in enumerate(h["time"]) if t >= c["time"][:13]), 0)
        nxt = [f"{h['time'][i][11:16]} {h['temperature_2m'][i]:.0f}{tu} {h['precipitation_probability'][i]}%"
               for i in range(now_i, min(now_i + 12, len(h["time"])), 2)]
        lines.append("Next 12h (temp, rain chance): " + "; ".join(nxt))
        dd = d["daily"]
        for i, day in enumerate(dd["time"]):
            lines.append(f"{datetime.fromisoformat(day).strftime('%a %d %b')}: {WMO.get(dd['weather_code'][i], '?')}, "
                         f"{dd['temperature_2m_min'][i]:.0f}–{dd['temperature_2m_max'][i]:.0f}{tu}, rain "
                         f"{dd['precipitation_probability_max'][i]}% ({dd['precipitation_sum'][i]}), wind max "
                         f"{dd['wind_speed_10m_max'][i]:.0f} {wu}, sunrise {dd['sunrise'][i][11:]}, sunset {dd['sunset'][i][11:]}")
        return "\n".join(lines)

    async def weather_alerts(a, ctx):
        lat, lon, label = await where(a)
        try:
            d = await get_json(f"https://api.weather.gov/alerts/active?point={lat:.4f},{lon:.4f}",
                               headers={"Accept": "application/geo+json"})
        except Exception:
            return f"Official alerts are only available for US locations ({label})."
        feats = d.get("features", [])
        if not feats:
            return f"No active weather alerts for {label}."
        return "\n".join(f"- {f['properties']['event']} ({f['properties']['severity']}): "
                         f"{f['properties']['headline']}" for f in feats[:10])

    async def air_quality(a, ctx):
        lat, lon, label = await where(a)
        d = await get_json("https://air-quality-api.open-meteo.com/v1/air-quality",
                           params={"latitude": lat, "longitude": lon,
                                   "current": "us_aqi,pm2_5,pm10,ozone,uv_index,alder_pollen,grass_pollen,ragweed_pollen"})
        c = d.get("current", {})
        return f"Air quality for {label}: " + ", ".join(f"{k}={v}" for k, v in c.items() if k not in ("time", "interval"))

    # ── sports ──────────────────────────────────────────────────────
    def league(name: str) -> tuple[str, str]:
        k = name.strip().lower()
        if k in ESPN_LEAGUES:
            return ESPN_LEAGUES[k]
        for key, v in ESPN_LEAGUES.items():
            if key in k:
                return v
        raise ValueError(f"Unknown league '{name}'. Try: {', '.join(sorted(ESPN_LEAGUES))}")

    def fmt_event(ev) -> str:
        comp = ev["competitions"][0]
        st = ev["status"]["type"]
        teams = sorted(comp["competitors"], key=lambda c: c.get("homeAway") != "away")
        parts = []
        for t in teams:
            nm = t["team"].get("displayName") or t["team"].get("name")
            rec = (t.get("records") or [{}])[0].get("summary", "")
            sc = t.get("score", "")
            parts.append(f"{nm}{(' ' + str(sc)) if st['state'] != 'pre' else ''}{(' (' + rec + ')') if rec else ''}")
        when = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone().strftime("%a %d %b %I:%M %p")
        status = st.get("shortDetail") or st.get("detail")
        bc = ", ".join(b.get("names", [""])[0] for b in comp.get("broadcasts", []) if b.get("names"))
        return f"{' @ '.join(parts)} — {status if st['state'] != 'pre' else when}{(' · TV: ' + bc) if bc else ''}"

    async def sports_scores(a, ctx):
        sport, lg = league(a["league"])
        params = {}
        if a.get("date"):
            params["dates"] = a["date"].replace("-", "")
        d = await get_json(f"{ESPN}/{sport}/{lg}/scoreboard", params=params)
        evs = d.get("events", [])
        team = (a.get("team") or "").lower()
        if team:
            evs = [e for e in evs if team in json.dumps(e["competitions"][0]["competitors"]).lower()]
        if not evs:
            return "No games found for that day/team." + (" Try sports_team for the schedule." if team else "")
        return "\n".join(fmt_event(e) for e in evs[:30])

    async def sports_team(a, ctx):
        sport, lg = league(a["league"])
        teams = await get_json(f"{ESPN}/{sport}/{lg}/teams")
        allt = [t["team"] for t in teams["sports"][0]["leagues"][0]["teams"]]
        q = a["team"].lower()
        t = next((t for t in allt if q in t["displayName"].lower() or q == t.get("abbreviation", "").lower()
                  or q in t.get("nickname", "").lower()), None)
        if not t:
            return "Team not found."
        d = await get_json(f"{ESPN}/{sport}/{lg}/teams/{t['id']}/schedule")
        evs = d.get("events", [])
        past = [e for e in evs if e["competitions"][0]["status"]["type"]["completed"]][-3:]
        future = [e for e in evs if not e["competitions"][0]["status"]["type"]["completed"]][:4]

        def line(e):
            comp = e["competitions"][0]
            cs = comp["competitors"]
            when = datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone().strftime("%a %d %b %I:%M %p")
            sc = " vs ".join(f"{c['team']['displayName']} {c.get('score', {}).get('displayValue', '') if isinstance(c.get('score'), dict) else ''}" for c in cs)
            return f"{when}: {sc} {comp['status']['type'].get('shortDetail', '')}"
        rec = d.get("team", {}).get("recordSummary", "")
        return (f"{t['displayName']} ({rec})\nRecent:\n" + "\n".join(line(e) for e in past) +
                "\nUpcoming:\n" + "\n".join(line(e) for e in future))

    async def sports_standings(a, ctx):
        sport, lg = league(a["league"])
        d = await get_json(f"https://site.api.espn.com/apis/v2/sports/{sport}/{lg}/standings")
        out = []
        groups = d.get("children") or [d]
        for g in groups:
            out.append(f"## {g.get('name', '')}")
            entries = g.get("standings", {}).get("entries", [])
            for e in entries[:20]:
                stats = {x["name"]: x.get("displayValue") for x in e.get("stats", [])}
                out.append(f"{e['team']['displayName']}: {stats.get('wins', '?')}-{stats.get('losses', '?')}"
                           + (f"-{stats['ties']}" if stats.get('ties') not in (None, '0') else "")
                           + (f" ({stats['points']} pts)" if stats.get("points") else "")
                           + (f" GB {stats['gamesBehind']}" if stats.get("gamesBehind") else ""))
        return "\n".join(out)[:8000]

    async def sports_news(a, ctx):
        sport, lg = league(a["league"])
        d = await get_json(f"{ESPN}/{sport}/{lg}/news")
        return "\n".join(f"- {x['headline']}: {x.get('description', '')}" for x in d.get("articles", [])[:10])

    # ── markets ─────────────────────────────────────────────────────
    async def stock_quote(a, ctx):
        syms = [x.strip().upper() for x in (a.get("symbols") or s().stock_watchlist or ["^GSPC"])]
        out = []
        for sym in syms[:15]:
            try:
                d = await get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}",
                                   params={"range": "1d", "interval": "5m"},
                                   headers={"User-Agent": "Mozilla/5.0"})
                m = d["chart"]["result"][0]["meta"]
                price, prev = m.get("regularMarketPrice"), m.get("chartPreviousClose") or m.get("previousClose")
                ch = (price - prev) / prev * 100 if price and prev else 0
                out.append(f"{sym} ({m.get('shortName', m.get('longName', ''))}): {price:,.2f} {m.get('currency', '')} "
                           f"{ch:+.2f}% today")
            except Exception:
                try:
                    r = await edwin.http.get(f"https://stooq.com/q/l/?s={sym.lower()}.us&f=sd2t2ohlcv&h&e=csv")
                    row = r.text.strip().splitlines()[1].split(",")
                    out.append(f"{sym}: close {row[6]} (open {row[3]}) on {row[1]} [stooq]")
                except Exception as ex:
                    out.append(f"{sym}: unavailable ({ex})")
        return "\n".join(out)

    async def stock_history(a, ctx):
        sym = a["symbol"].upper()
        rng = a.get("range", "1mo")
        interval = {"1d": "5m", "5d": "30m", "1mo": "1d", "3mo": "1d", "6mo": "1d", "1y": "1wk", "5y": "1mo"}.get(rng, "1d")
        d = await get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}",
                           params={"range": rng, "interval": interval}, headers={"User-Agent": "Mozilla/5.0"})
        r = d["chart"]["result"][0]
        ts, closes = r["timestamp"], r["indicators"]["quote"][0]["close"]
        pts = [(t, c) for t, c in zip(ts, closes) if c is not None]
        if a.get("chart", True):
            await ctx.emit({"type": "display", "card": {"id": str(time.time()), "title": f"{sym} · {rng}", "chart": {
                "type": "line", "unit": r["meta"].get("currency", ""),
                "labels": [datetime.fromtimestamp(t).strftime("%m/%d" if rng not in ("1d", "5d") else "%m/%d %H:%M") for t, _ in pts],
                "series": [{"name": sym, "values": [round(c, 2) for _, c in pts]}]}}})
        first, last = pts[0][1], pts[-1][1]
        return f"{sym} {rng}: {first:,.2f} → {last:,.2f} ({(last - first) / first * 100:+.2f}%), high {max(c for _, c in pts):,.2f}, low {min(c for _, c in pts):,.2f}"

    async def crypto(a, ctx):
        coins = a.get("coins") or ["bitcoin", "ethereum"]
        cur = a.get("currency", "usd").lower()
        ids = []
        for c in coins:
            c = c.lower().strip()
            if c in ("btc",): c = "bitcoin"
            if c in ("eth",): c = "ethereum"
            if c in ("sol",): c = "solana"
            if c in ("doge",): c = "dogecoin"
            ids.append(c)
        d = await get_json("https://api.coingecko.com/api/v3/simple/price",
                           params={"ids": ",".join(ids), "vs_currencies": cur, "include_24hr_change": "true",
                                   "include_market_cap": "true"})
        if not d:
            return "Coin not found — use CoinGecko ids like 'bitcoin', 'cardano'."
        return "\n".join(f"{k}: {v[cur]:,} {cur.upper()} ({v.get(cur + '_24h_change', 0):+.2f}% 24h)" for k, v in d.items())

    async def fx(a, ctx):
        params = {"from": a.get("from", "USD").upper(), "to": a.get("to", "EUR").upper(), "amount": a.get("amount", 1)}
        for base in ("https://api.frankfurter.dev/v1/latest", "https://api.frankfurter.app/latest"):
            try:
                d = await get_json(base, params=params)
                return f"{params['amount']} {params['from']} = " + ", ".join(f"{v:,.4f} {k}" for k, v in d["rates"].items()) + f" (ECB rate, {d['date']})"
            except Exception:
                continue
        return ToolResult("Currency service unavailable.", is_error=True)

    # ── news ────────────────────────────────────────────────────────
    async def news(a, ctx):
        topic = (a.get("topic") or "").strip()
        feeds = []
        if a.get("feed_url"):
            feeds.append(a["feed_url"])
        elif topic:
            feeds.append("https://news.google.com/rss/search?q=" + urllib.parse.quote(topic + " when:2d")
                         + "&hl=en-US&gl=US&ceid=US:en")
        else:
            feeds.append("https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en")
            feeds += list(s().news_feeds or [])
        items = []
        for f in feeds[:6]:
            try:
                r = await edwin.http.get(f)
                root = ET.fromstring(r.content)
                for it in root.iter("item"):
                    items.append((it.findtext("title", ""), it.findtext("link", ""), it.findtext("pubDate", ""),
                                  (it.find("source").text if it.find("source") is not None else "")))
            except Exception:
                continue
        if not items:
            return "No headlines found."
        n = int(a.get("count", 8))
        return "\n".join(f"- {t}{(' — ' + src) if src and src not in t else ''} ({d[:16]}) {l}" for t, l, d, src in items[:n])

    async def hacker_news(a, ctx):
        ids = (await get_json("https://hacker-news.firebaseio.com/v0/topstories.json"))[: int(a.get("count", 10))]
        items = await asyncio.gather(*(get_json(f"https://hacker-news.firebaseio.com/v0/item/{i}.json") for i in ids))
        return "\n".join(f"- {x.get('title')} ({x.get('score')} pts) {x.get('url', '')}" for x in items if x)

    # ── knowledge ───────────────────────────────────────────────────
    async def wikipedia(a, ctx):
        q = a["query"]
        lang = a.get("lang", "en")
        sr = await get_json(f"https://{lang}.wikipedia.org/w/api.php",
                            params={"action": "opensearch", "search": q, "limit": 1, "format": "json"})
        title = sr[1][0] if sr and sr[1] else q
        d = await get_json(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_")))
        return f"{d.get('title')}: {d.get('extract')}\n{d.get('content_urls', {}).get('desktop', {}).get('page', '')}"

    async def define(a, ctx):
        d = await get_json("https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(a["word"]))
        e = d[0]
        out = [f"{e['word']} {e.get('phonetic', '')}"]
        for m in e.get("meanings", [])[:4]:
            for df in m["definitions"][:2]:
                out.append(f"({m['partOfSpeech']}) {df['definition']}" + (f" e.g. “{df['example']}”" if df.get("example") else ""))
        return "\n".join(out)

    # ── maps ────────────────────────────────────────────────────────
    async def geocode(a, ctx):
        d = await get_json("https://nominatim.openstreetmap.org/search",
                           params={"q": a["query"], "format": "jsonv2", "limit": 5, "addressdetails": 0})
        return "\n".join(f"- {x['display_name']} ({float(x['lat']):.5f}, {float(x['lon']):.5f})" for x in d) or "Not found."

    async def drive_time(a, ctx):
        o_lat, o_lon, o_lab = await (edwin.geocode(a["origin"]) if a.get("origin") else edwin.home_coords())
        d_lat, d_lon, d_lab = await edwin.geocode(a["destination"])
        mode = {"car": "driving", "bike": "cycling", "walk": "foot"}.get(a.get("mode", "car"), "driving")
        base = {"driving": "https://router.project-osrm.org/route/v1/driving",
                "cycling": "https://routing.openstreetmap.de/routed-bike/route/v1/driving",
                "foot": "https://routing.openstreetmap.de/routed-foot/route/v1/driving"}[mode]
        d = await get_json(f"{base}/{o_lon},{o_lat};{d_lon},{d_lat}", params={"overview": "false"})
        r = d["routes"][0]
        km = r["distance"] / 1000
        dist = f"{km * 0.621371:.1f} miles" if s().units == "imperial" else f"{km:.1f} km"
        mins = r["duration"] / 60
        return (f"{o_lab} → {d_lab}: {dist}, about {int(mins // 60)}h {int(mins % 60)}m by {mode} "
                f"(typical conditions, live traffic not included).")

    # ── world & sky ─────────────────────────────────────────────────
    async def holidays(a, ctx):
        cc = (a.get("country") or s().country or "US").upper()
        if a.get("year"):
            d = await get_json(f"https://date.nager.at/api/v3/PublicHolidays/{a['year']}/{cc}")
        else:
            d = await get_json(f"https://date.nager.at/api/v3/NextPublicHolidays/{cc}")
        return "\n".join(f"{h['date']}: {h['localName']}" + (f" ({h['name']})" if h['name'] != h['localName'] else "") for h in d[:15])

    async def earthquakes(a, ctx):
        lat, lon, label = await where(a)
        d = await get_json("https://earthquake.usgs.gov/fdsnws/event/1/query", params={
            "format": "geojson", "latitude": lat, "longitude": lon, "maxradiuskm": a.get("radius_km", 500),
            "starttime": (datetime.utcnow() - timedelta(days=int(a.get("days", 7)))).strftime("%Y-%m-%d"),
            "minmagnitude": a.get("min_magnitude", 2.5), "orderby": "time"})
        f = d.get("features", [])
        if not f:
            return f"No earthquakes ≥M{a.get('min_magnitude', 2.5)} within {a.get('radius_km', 500)} km of {label} recently."
        return "\n".join(f"M{x['properties']['mag']} {x['properties']['place']} — "
                         f"{datetime.fromtimestamp(x['properties']['time'] / 1000).strftime('%d %b %H:%M')}" for x in f[:12])

    async def iss(a, ctx):
        d = await get_json("https://api.wheretheiss.at/v1/satellites/25544")
        return (f"ISS at {d['latitude']:.2f}, {d['longitude']:.2f}, altitude {d['altitude']:.0f} km, "
                f"speed {d['velocity']:.0f} km/h, {d['visibility']}.")

    async def apod(a, ctx):
        key = (s().api_keys or {}).get("api.nasa.gov", {}).get("value", "DEMO_KEY")
        d = await get_json("https://api.nasa.gov/planetary/apod", params={"api_key": key, **({"date": a["date"]} if a.get("date") else {})})
        if d.get("media_type") == "image":
            await ctx.emit({"type": "display", "card": {"id": str(time.time()), "title": d["title"],
                                                        "image_url": d.get("url"), "markdown": d.get("explanation", "")[:800]}})
        return f"{d['title']} ({d['date']}): {d.get('explanation', '')[:1200]} {d.get('url', '')}"

    async def aircraft(a, ctx):
        lat, lon, label = await where(a)
        r = float(a.get("radius_deg", 0.5))
        d = await get_json("https://opensky-network.org/api/states/all",
                           params={"lamin": lat - r, "lomin": lon - r, "lamax": lat + r, "lomax": lon + r})
        st = d.get("states") or []
        if not st:
            return f"No aircraft reported near {label} right now."
        rows = sorted(st, key=lambda x: (x[7] or 99999))[:15]
        return f"{len(st)} aircraft near {label}:\n" + "\n".join(
            f"- {(x[1] or '').strip() or x[0]} from {x[2]}, alt {round((x[7] or 0) * 3.281):,} ft, "
            f"{round((x[9] or 0) * 2.237)} mph" for x in rows)

    # ── TV ──────────────────────────────────────────────────────────
    async def tv(a, ctx):
        if a.get("show"):
            d = await get_json("https://api.tvmaze.com/singlesearch/shows",
                               params={"q": a["show"], "embed[]": ["nextepisode", "previousepisode"]})
            nx = d.get("_embedded", {}).get("nextepisode")
            pv = d.get("_embedded", {}).get("previousepisode")
            net = (d.get("network") or d.get("webChannel") or {}).get("name", "")
            return (f"{d['name']} ({net}, {d.get('status')}). " +
                    (f"Next: S{nx['season']}E{nx['number']} '{nx['name']}' on {nx['airdate']} {nx.get('airtime', '')}. " if nx else "No upcoming episode listed. ") +
                    (f"Last: S{pv['season']}E{pv['number']} on {pv['airdate']}." if pv else ""))
        date = a.get("date") or edwin.now().strftime("%Y-%m-%d")
        d = await get_json("https://api.tvmaze.com/schedule", params={"country": a.get("country", "US"), "date": date})
        prime = [x for x in d if (x.get("airtime") or "00:00") >= a.get("after", "19:00")]
        return "\n".join(f"{x.get('airtime')} {x['show']['name']} — {x.get('name', '')} ({(x['show'].get('network') or {}).get('name', '')})"
                         for x in prime[:25]) or "Nothing listed."

    # ── website monitor ─────────────────────────────────────────────
    async def site_check(a, ctx):
        urls = a.get("urls") or [a.get("url")]
        out = []
        for u in urls[:20]:
            if not u:
                continue
            if not u.startswith("http"):
                u = "https://" + u
            t0 = time.time()
            try:
                r = await edwin.http.get(u, follow_redirects=True, timeout=15)
                ms = (time.time() - t0) * 1000
                ok = r.status_code < 400
                out.append(f"{'UP' if ok else 'DOWN'} {u} — HTTP {r.status_code}, {ms:.0f} ms")
                edwin.db.insert("INSERT INTO metrics(name,value,unit,source,ts) VALUES(?,?,?,?,?)",
                                (f"latency {urllib.parse.urlparse(u).netloc}", round(ms), "ms", "monitor", time.time()))
            except Exception as ex:
                out.append(f"DOWN {u} — {type(ex).__name__}: {ex}")
        return "\n".join(out)

    # ── public API catalog ──────────────────────────────────────────
    _cat: dict = {}

    def catalog() -> dict:
        if not _cat:
            try:
                _cat.update(json.loads(CATALOG_PATH.read_text(encoding="utf-8")))
            except Exception:
                _cat.update({"apis": [], "categories": []})
            status_file = edwin.settings.data_path / "api_status.json"
            if status_file.exists():
                try:
                    st = json.loads(status_file.read_text())
                    for x in _cat["apis"]:
                        x["alive"] = st.get(x["id"])
                except Exception:
                    pass
        return _cat

    async def api_search(a, ctx):
        q = (a.get("query") or "").lower().split()
        cat = (a.get("category") or "").lower()
        off = {c.lower() for c in s().api_categories_off or []}
        keys = s().api_keys or {}
        res = []
        for x in catalog().get("apis", []):
            if x["category"].lower() in off or x.get("alive") is False:
                continue
            if cat and cat not in x["category"].lower():
                continue
            if a.get("free_only", True) and x["tier"] not in ("free", "free_ua") and x["host"] not in keys:
                continue
            hay = f"{x['name']} {x['description']} {x['category']}".lower()
            score = sum(w in hay for w in q) if q else 1
            if score:
                res.append((score, x))
        res.sort(key=lambda t: -t[0])
        if not res:
            return "No matching APIs. Try other words, a category, or free_only=false."
        return "\n".join(f"- {x['name']} [{x['category']}] {x['description']} | auth: {x['auth']} | docs: {x['docs']}"
                         + (" | verified alive" if x.get("alive") else "") for _, x in res[:15]) + \
            "\n(Read the docs with web_fetch to find the exact endpoint, then call it with http_request.)"

    async def api_categories(a, ctx):
        c = catalog()
        off = set(s().api_categories_off or [])
        counts = {}
        for x in c.get("apis", []):
            counts[x["category"]] = counts.get(x["category"], 0) + 1
        return "\n".join(f"- {k}: {v} APIs{' (OFF)' if k in off else ''}" for k, v in sorted(counts.items()))

    async def api_category_toggle(a, ctx):
        from ..config import update_settings
        cats = catalog().get("categories", [])
        match = next((c for c in cats if a["category"].lower() in c.lower()), None)
        if not match:
            return ToolResult("No such category.", is_error=True)
        off = [c for c in (s().api_categories_off or []) if c != match]
        if not a["enabled"]:
            off.append(match)
        update_settings({"api_categories_off": off})
        return f"Public API category '{match}' switched {'on' if a['enabled'] else 'off'}."

    async def http_request(a, ctx):
        url = a["url"]
        p = urllib.parse.urlparse(url)
        if p.scheme != "https":
            return ToolResult("Only https:// URLs are allowed.", is_error=True)
        if await asyncio.to_thread(_private_host, p.hostname or ""):
            return ToolResult("That host resolves to a private/local address; blocked for safety.", is_error=True)
        headers = {k: str(v) for k, v in (a.get("headers") or {}).items()}
        params = dict(a.get("params") or {})
        key = (s().api_keys or {}).get(p.hostname or "")
        if key:
            if key.get("header"):
                headers[key["header"]] = key["value"]
            else:
                params[key.get("param", "api_key")] = key["value"]
        method = a.get("method", "GET").upper()
        r = await edwin.http.request(method, url, params=params, headers=headers,
                                     json=a.get("json") if method != "GET" else None, timeout=30,
                                     follow_redirects=True)
        ctype = r.headers.get("content-type", "")
        body = r.text
        if "json" in ctype:
            try:
                body = json.dumps(r.json(), indent=1)[:30000]
            except Exception:
                pass
        elif "html" in ctype:
            body = edwin.html_to_text(body)[:20000]
        return f"HTTP {r.status_code} ({ctype})\n{body[:30000]}"

    async def rapidapi(a, ctx):
        host = a["host"].strip().lower()
        approved = [h.strip().lower() for h in (s().rapidapi_hosts or [])]
        if host not in approved:
            return ToolResult(f"{host} isn't on the approved RapidAPI list. Approved: {', '.join(approved) or 'none'}. "
                              "The owner can add it in Settings → Integrations → RapidAPI.", is_error=True)
        day = edwin.now().strftime("%Y-%m-%d")
        used = edwin.db.kv_get("rapidapi_calls", {})
        if used.get(day, 0) >= int(s().rapidapi_daily_cap or 0):
            return ToolResult("Daily RapidAPI cap reached (protects against overage charges).", is_error=True)
        used = {day: used.get(day, 0) + 1}
        edwin.db.kv_set("rapidapi_calls", used)
        path = "/" + a.get("path", "").lstrip("/")
        r = await edwin.http.get(f"https://{host}{path}", params=a.get("params") or {}, timeout=30,
                                 headers={"X-RapidAPI-Key": s().rapidapi_key, "X-RapidAPI-Host": host})
        body = r.text
        try:
            body = json.dumps(r.json(), indent=1)
        except Exception:
            pass
        left = r.headers.get("x-ratelimit-requests-remaining")
        return f"HTTP {r.status_code}{(' · plan requests remaining: ' + left) if left else ''}\n{body[:30000]}"

    loc = {"location": {"type": "string", "description": "Place name; omit for home"}}
    sport = {"league": {"type": "string", "description": "nfl, nba, mlb, nhl, wnba, ncaaf, ncaab, mls, epl, la liga, "
                                                       "champions league, f1, pga, ufc, nascar, atp, wta …"}}
    G = lambda grp: dict(group=grp, min_role="guest")  # noqa: E731
    return [
        Tool("weather", "Current weather, next 12 hours and a multi-day forecast (default 3 days, up to 16).",
             schema({**loc, "days": {"type": "integer"}}), weather, **G("weather")),
        Tool("weather_alerts", "Active official severe weather alerts (US, National Weather Service).",
             schema(loc), weather_alerts, **G("weather")),
        Tool("air_quality", "Air quality index, pollutants, UV and pollen.", schema(loc), air_quality, **G("weather")),
        Tool("sports_scores", "Scores / today's games for a league (optionally a date YYYY-MM-DD and team filter).",
             schema({**sport, "date": {"type": "string"}, "team": {"type": "string"}}, ["league"]), sports_scores, **G("sports")),
        Tool("sports_team", "A team's record, recent results and upcoming games.",
             schema({**sport, "team": {"type": "string"}}, ["league", "team"]), sports_team, **G("sports")),
        Tool("sports_standings", "League standings.", schema(sport, ["league"]), sports_standings, **G("sports")),
        Tool("sports_news", "Latest league news headlines.", schema(sport, ["league"]), sports_news, **G("sports")),
        Tool("stock_quote", "Live-ish quotes for stocks/ETFs/indices (^GSPC, ^DJI, ^IXIC). Omit symbols for the watchlist.",
             schema({"symbols": {"type": "array", "items": {"type": "string"}}}), stock_quote, **G("markets")),
        Tool("stock_history", "Price history + chart. range: 1d,5d,1mo,3mo,6mo,1y,5y.",
             schema({"symbol": {"type": "string"}, "range": {"type": "string"}, "chart": {"type": "boolean"}}, ["symbol"]),
             stock_history, **G("markets")),
        Tool("crypto_price", "Crypto prices with 24h change (CoinGecko ids or BTC/ETH/SOL/DOGE).",
             schema({"coins": {"type": "array", "items": {"type": "string"}}, "currency": {"type": "string"}}),
             crypto, **G("markets")),
        Tool("currency_convert", "Convert currency at the latest ECB rate.",
             schema({"from": {"type": "string"}, "to": {"type": "string"}, "amount": {"type": "number"}}),
             fx, **G("markets")),
        Tool("news_headlines", "Headlines: top stories, or about a topic, or from an RSS feed URL.",
             schema({"topic": {"type": "string"}, "feed_url": {"type": "string"}, "count": {"type": "integer"}}),
             news, **G("news")),
        Tool("hacker_news", "Top Hacker News stories.", schema({"count": {"type": "integer"}}), hacker_news, **G("news")),
        Tool("wikipedia", "Wikipedia summary for a topic.", schema({"query": {"type": "string"}, "lang": {"type": "string"}}, ["query"]),
             wikipedia, **G("knowledge")),
        Tool("define_word", "Dictionary definition and pronunciation.", schema({"word": {"type": "string"}}, ["word"]),
             define, **G("knowledge")),
        Tool("geocode", "Look up an address/place and its coordinates.", schema({"query": {"type": "string"}}, ["query"]),
             geocode, **G("maps")),
        Tool("drive_time", "Distance and travel time between places (origin defaults to home). mode: car|bike|walk.",
             schema({"destination": {"type": "string"}, "origin": {"type": "string"},
                     "mode": {"type": "string", "enum": ["car", "bike", "walk"]}}, ["destination"]), drive_time, **G("maps")),
        Tool("holidays", "Upcoming public holidays (or a full year) for a country code.",
             schema({"country": {"type": "string"}, "year": {"type": "integer"}}), holidays, **G("world")),
        Tool("earthquakes", "Recent earthquakes near a place.",
             schema({**loc, "radius_km": {"type": "number"}, "days": {"type": "integer"}, "min_magnitude": {"type": "number"}}),
             earthquakes, **G("world")),
        Tool("iss_location", "Where the International Space Station is right now.", schema({}), iss, **G("world")),
        Tool("nasa_apod", "NASA Astronomy Picture of the Day (optionally a date).", schema({"date": {"type": "string"}}),
             apod, **G("world")),
        Tool("aircraft_overhead", "Aircraft currently flying near a place (OpenSky).",
             schema({**loc, "radius_deg": {"type": "number"}}), aircraft, **G("world")),
        Tool("tv_schedule", "Tonight's TV schedule, or info + next episode for a show.",
             schema({"show": {"type": "string"}, "date": {"type": "string"}, "country": {"type": "string"},
                     "after": {"type": "string", "description": "HH:MM, default 19:00"}}), tv, **G("tv")),
        Tool("site_check", "Check if websites are up and how fast they respond (also logs latency as a metric).",
             schema({"url": {"type": "string"}, "urls": {"type": "array", "items": {"type": "string"}}}),
             site_check, group="monitor"),
        Tool("api_catalog_search", "Search 2,500+ public APIs (free ones by default) for one that can answer a "
             "request no other tool covers — jokes, recipes, books, government data, science, animals, games…",
             schema({"query": {"type": "string"}, "category": {"type": "string"}, "free_only": {"type": "boolean"}}),
             api_search, group="public_apis"),
        Tool("api_catalog_categories", "List public-API catalog categories and which are switched off.", schema({}),
             api_categories, group="public_apis"),
        Tool("api_category_toggle", "Switch a public-API catalog category on/off.",
             schema({"category": {"type": "string"}, "enabled": {"type": "boolean"}}, ["category", "enabled"]),
             api_category_toggle, min_role="owner", group="public_apis"),
        Tool("rapidapi_call", "Call a RapidAPI API the owner has subscribed to (GET only, approved hosts only, "
             "daily cap). Read its docs on rapidapi.com first if unsure of the path.",
             schema({"host": {"type": "string", "description": "X-RapidAPI-Host, e.g. jsearch.p.rapidapi.com"},
                     "path": {"type": "string"}, "params": {"type": "object"}}, ["host", "path"]),
             rapidapi, group="rapidapi"),
        Tool("http_request", "Call a public HTTPS API endpoint (GET by default; POST/PUT/DELETE need approval). "
             "Saved API keys for the host are attached automatically. Local/private addresses are blocked.",
             schema({"url": {"type": "string"}, "method": {"type": "string", "enum": ["GET", "POST", "PUT", "PATCH", "DELETE"]},
                     "params": {"type": "object"}, "headers": {"type": "object"}, "json": {"type": "object"}}, ["url"]),
             http_request, group="public_apis",
             confirm=lambda a: "never" if a.get("method", "GET").upper() == "GET" else "always"),
    ]
