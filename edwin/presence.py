"""Presence & proximity: knows where your phones are relative to home and to the computer.

Three sources, combined per device:
  • GPS geofence  — the phone tells Edwin its position (iPhone Shortcuts / Android MacroDroid or Tasker /
                    the HUD open on the phone). Distance from home in metres → "nearby", "home"…
  • Wi-Fi (LAN)   — the phone answers on the home network → "home".
  • Bluetooth LE  — signal strength from the computer to the phone → distance in metres → "room", "desk".

Zones are user-defined distance rings per device, each with actions on enter/exit (greet, run a protocol,
notify, pause/lock). Transitions are debounced and have cool-downs so Edwin doesn't greet you twice.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import platform
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Awaitable, Callable

if TYPE_CHECKING:
    from .app import Edwin

log = logging.getLogger("edwin.presence")

DEFAULT_ZONES = [
    {"name": "desk", "max_m": 2.0, "source": "ble", "on_enter": "greet", "on_exit": "none", "cooldown_min": 20},
    {"name": "room", "max_m": 6.0, "source": "ble", "on_enter": "none", "on_exit": "none", "cooldown_min": 20},
    {"name": "home", "max_m": 150.0, "source": "any", "on_enter": "protocol:welcome home", "on_exit": "protocol:departure",
     "cooldown_min": 45},
    {"name": "nearby", "max_m": 3000.0, "source": "gps", "on_enter": "notify", "on_exit": "none", "cooldown_min": 45},
]

BLE_FRESH = 45          # seconds a Bluetooth sighting stays valid
GPS_FRESH = 45 * 60     # seconds a GPS fix stays valid


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def rssi_to_m(rssi: float, tx_power: float = -59.0, n: float = 2.2) -> float:
    """Log-distance path-loss model. tx_power = RSSI measured at 1 m (calibrate it!)."""
    return round(10 ** ((tx_power - rssi) / (10 * n)), 2)


def fmt_dist(m: float | None, units: str) -> str:
    if m is None:
        return "unknown"
    if units == "imperial":
        ft = m * 3.281
        return f"{ft:.0f} ft" if ft < 1500 else f"{m / 1609.34:.1f} mi"
    return f"{m:.1f} m" if m < 1000 else f"{m / 1000:.1f} km"


# ────────────────────────────────────────────────────────────────────
# Scanners (also used by the stand-alone `edwin sensor` on a home PC)
# ────────────────────────────────────────────────────────────────────
class LanScanner:
    """Is a phone on the home network? On Windows this uses the network APIs directly (no ping/arp commands, so no
    windows ever flash); elsewhere it uses ping / the ARP table."""

    _last_sweep = 0.0

    async def seen(self, host: str) -> bool:
        host = host.strip()
        if not host:
            return False
        if re.fullmatch(r"([0-9a-f]{2}[:-]){5}[0-9a-f]{2}", host, re.I):
            return await self._mac_present(host.lower().replace("-", ":"))
        return await self._ping(host)

    # ── ping ──
    async def _ping(self, host: str, quick: bool = False) -> bool:
        if os.name == "nt":
            return await asyncio.to_thread(_win_ping, host, 400 if quick else 1000)
        if not shutil.which("ping"):
            return False
        try:
            p = await asyncio.create_subprocess_exec("ping", "-c", "1", "-W", "1", host, stdout=asyncio.subprocess.DEVNULL,
                                                     stderr=asyncio.subprocess.DEVNULL)
            return (await asyncio.wait_for(p.wait(), 4)) == 0
        except Exception:
            return False

    # ── MAC address ──
    async def _sweep(self) -> None:
        """Poke every address on the home /24 (at most every 2 min) so the ARP table learns every phone.
        A UDP packet to each address makes the OS resolve it — no commands, no admin rights."""
        if time.time() - LanScanner._last_sweep < 120:
            return
        LanScanner._last_sweep = time.time()
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
                so.connect(("10.255.255.255", 1))
                ip = so.getsockname()[0]
        except Exception:
            return
        if ip.startswith("127."):
            return
        prefix = ip.rsplit(".", 1)[0]

        def poke():
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
                so.setblocking(False)
                for n in range(1, 255):
                    try:
                        so.sendto(b"\0", (f"{prefix}.{n}", 9))   # port 9 = discard
                    except OSError:
                        pass
        await asyncio.to_thread(poke)
        await asyncio.sleep(2)

    async def _mac_present(self, mac: str) -> bool:
        ip = await self._ip_for_mac(mac)
        if not ip:
            await self._sweep()
            ip = await self._ip_for_mac(mac)
        if not ip:
            return False
        if os.name == "nt":
            # Ask the phone directly (ARP request) — a stale table entry doesn't count as home.
            return await asyncio.to_thread(_win_sendarp, ip, mac)
        return True

    async def _ip_for_mac(self, mac: str) -> str:
        if os.name == "nt":
            return (await asyncio.to_thread(_win_arp_table)).get(mac, "")
        try:
            for line in Path("/proc/net/arp").read_text().splitlines()[1:]:
                f = line.split()
                if len(f) >= 4 and f[3].lower() == mac and f[2] != "0x0":
                    return f[0]
        except Exception:
            pass
        for cmd in (["ip", "neigh"], ["arp", "-a"]):
            if not shutil.which(cmd[0]):
                continue
            try:
                p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.DEVNULL)
                out, _ = await asyncio.wait_for(p.communicate(), 5)
                for line in out.decode(errors="ignore").lower().replace("-", ":").splitlines():
                    if mac in line and "failed" not in line and "incomplete" not in line:
                        m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                        return m.group(1) if m else "?"
            except Exception:
                continue
        return ""


# ── Windows network helpers (iphlpapi via ctypes: no subprocesses) ──
def _win_ping(host: str, timeout_ms: int) -> bool:
    import ctypes
    import socket
    try:
        ip = socket.gethostbyname(host)
        addr = int.from_bytes(socket.inet_aton(ip), "little")
        icmp = ctypes.windll.iphlpapi
        h = icmp.IcmpCreateFile()
        try:
            data = b"edwin"
            buf = ctypes.create_string_buffer(64 + len(data) + 8)
            n = icmp.IcmpSendEcho(h, ctypes.c_ulong(addr), data, len(data), None, buf, len(buf), timeout_ms)
            # ICMP_ECHO_REPLY.Status (2nd ULONG) == 0 means success
            return n > 0 and int.from_bytes(buf.raw[4:8], "little") == 0
        finally:
            icmp.IcmpCloseHandle(h)
    except Exception:
        return False


def _win_arp_table() -> dict[str, str]:
    import ctypes
    import socket
    out: dict[str, str] = {}
    try:
        size = ctypes.c_ulong(0)
        ctypes.windll.iphlpapi.GetIpNetTable(None, ctypes.byref(size), False)
        buf = ctypes.create_string_buffer(size.value)
        if ctypes.windll.iphlpapi.GetIpNetTable(buf, ctypes.byref(size), False) != 0:
            return out
        raw = buf.raw
        count = int.from_bytes(raw[0:4], "little")
        for i in range(count):
            r = raw[4 + i * 24: 4 + (i + 1) * 24]   # MIB_IPNETROW
            plen = int.from_bytes(r[4:8], "little")
            typ = int.from_bytes(r[20:24], "little")
            if plen != 6 or typ == 2:          # 2 = invalid
                continue
            mac = ":".join(f"{x:02x}" for x in r[8:14])
            out[mac] = socket.inet_ntoa(r[16:20])
    except Exception:
        pass
    return out


def _win_sendarp(ip: str, mac: str) -> bool:
    import ctypes
    import socket
    try:
        dest = int.from_bytes(socket.inet_aton(ip), "little")
        buf = (ctypes.c_ulong * 2)()
        ln = ctypes.c_ulong(6)
        if ctypes.windll.iphlpapi.SendARP(ctypes.c_ulong(dest), 0, buf, ctypes.byref(ln)) != 0:
            return False
        got = ":".join(f"{x:02x}" for x in bytes(buf)[: ln.value])
        return got == mac
    except Exception:
        return False


class BleScanner:
    """Scans Bluetooth LE adverts. Matches devices by address, advertised name, or iBeacon UUID."""

    def __init__(self):
        self.available = True
        self.error = ""
        self.failed_at = 0.0   # retry a minute after Bluetooth was off / missing

    async def scan(self, seconds: float = 5.0) -> list[dict]:
        try:
            from bleak import BleakScanner
        except ImportError:
            self.available = False
            self.error = "bleak not installed (pip install bleak)"
            return []
        found: dict[str, dict] = {}

        def cb(device, adv):
            ibeacon = None
            md = adv.manufacturer_data or {}
            raw = md.get(0x004C)
            if raw and len(raw) >= 23 and raw[0] == 0x02 and raw[1] == 0x15:
                u = raw[2:18].hex()
                ibeacon = f"{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]}".upper()
            rec = found.setdefault(device.address, {"address": device.address, "name": adv.local_name or device.name or "",
                                                    "rssi": [], "ibeacon": ibeacon, "tx_power": adv.tx_power})
            rec["rssi"].append(adv.rssi)
            if ibeacon:
                rec["ibeacon"] = ibeacon

        try:
            async with BleakScanner(detection_callback=cb):
                await asyncio.sleep(seconds)
        except Exception as ex:
            self.available = False
            self.failed_at = time.time()
            self.error = ("Bluetooth is off or this computer has no Bluetooth radio — turn it on in Windows Settings → "
                          "Bluetooth & devices (and check Airplane mode). Edwin retries every minute."
                          if "power" in str(ex).lower() else f"Bluetooth unavailable: {ex}")
            return []
        self.available = True
        self.error = ""
        out = []
        for r in found.values():
            vals = sorted(r["rssi"])
            r["rssi"] = vals[len(vals) // 2]  # median
            out.append(r)
        return sorted(out, key=lambda x: -x["rssi"])


def _norm_name(n: str) -> str:
    # iPhones name themselves with a curly apostrophe (Samuel’s iPhone); people type a straight one
    return " ".join(n.replace("\u2019", "'").replace("\u2018", "'").lower().split())


def match_ble(device: dict, sightings: list[dict]) -> dict | None:
    key = (device.get("ble_id") or "").strip().lower().replace("-", ":")
    name = _norm_name(device.get("ble_name") or "")
    for s in sightings:
        if key and (s["address"].lower().replace("-", ":") == key or (s.get("ibeacon") or "").lower() == key.replace(":", "-")):
            return s
        if name and s.get("name") and name == _norm_name(s["name"]):
            return s
    return None


# ────────────────────────────────────────────────────────────────────
class PresenceEngine:
    def __init__(self, edwin: "Edwin"):
        self.edwin = edwin
        self.db = edwin.db
        self.lan = LanScanner()
        self.ble = BleScanner()
        self._task: asyncio.Task | None = None
        self.last_ble_scan: list[dict] = []
        self.on_transition: list[Callable[[dict, str, str], Awaitable[None]]] = []

    # ── devices ─────────────────────────────────────────────────────
    def devices(self) -> list[dict]:
        rows = self.db.query("SELECT * FROM devices ORDER BY name")
        for r in rows:
            r["zones"] = json.loads(r["zones"] or "[]") or DEFAULT_ZONES
            r["state"] = json.loads(r["state"] or "{}")
        return rows

    def get(self, name_or_key: str) -> dict | None:
        for d in self.devices():
            if d["name"].lower() == name_or_key.lower() or d["webhook_key"] == name_or_key:
                return d
        return None

    def upsert(self, name: str, **fields) -> dict:
        d = self.get(name)
        allowed = {"owner", "kind", "lan_host", "ble_id", "ble_name", "ble_tx_power", "ble_n", "zones"}
        vals = {k: (json.dumps(v) if k == "zones" else v) for k, v in fields.items() if k in allowed and v is not None}
        if d:
            if vals:
                sets = ", ".join(f"{k}=?" for k in vals)
                self.db.execute(f"UPDATE devices SET {sets}, updated=? WHERE id=?", (*vals.values(), time.time(), d["id"]))
        else:
            vals.setdefault("zones", json.dumps(DEFAULT_ZONES))
            cols = ["name", "webhook_key", "updated", *vals.keys()]
            self.db.execute(f"INSERT INTO devices({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            (name, secrets.token_urlsafe(18), time.time(), *vals.values()))
        self.edwin.hub.broadcast_nowait({"type": "presence"})
        return self.get(name)

    def delete(self, name: str) -> None:
        self.db.execute("DELETE FROM devices WHERE lower(name)=lower(?)", (name,))
        self.edwin.hub.broadcast_nowait({"type": "presence"})

    def _save_state(self, d: dict) -> None:
        self.db.execute("UPDATE devices SET state=? WHERE id=?", (json.dumps(d["state"]), d["id"]))

    # ── inputs ──────────────────────────────────────────────────────
    async def gps_update(self, key: str, lat: float | None, lon: float | None, accuracy: float | None = None,
                         event: str = "", *, batt: float | None = None, vel: float | None = None,
                         ts: float | None = None, charging: bool | None = None, region: str = "") -> dict:
        d = self.get(key)
        if not d:
            raise KeyError("unknown device")
        st = d["state"]
        s = self.edwin.settings
        if lat is not None and lon is not None:
            if not (s.home_lat or s.home_lon):
                hl = await self.edwin.home_coords()
                home_lat, home_lon = hl[0], hl[1]
            else:
                home_lat, home_lon = s.home_lat, s.home_lon
            fresh = not ts or ts >= st.get("loc_ts", 0) - 1
            if fresh:
                st["gps_m"] = round(haversine_m(lat, lon, home_lat, home_lon), 1)
                st["gps_acc"] = accuracy
                st["gps_ts"] = time.time()
            loc = getattr(self.edwin, "locations", None)
            if loc and self.edwin.settings.location_tracking:
                try:
                    await loc.record(d, lat, lon, acc=accuracy, batt=batt, vel=vel, ts=ts, charging=charging)
                except Exception as e:  # never let history/geocoding break presence
                    log.warning("location record failed: %s", e)
        if event in ("enter", "arrive", "arrived", "home"):
            st["gps_m"], st["gps_ts"] = 0.0, time.time()
        elif event in ("exit", "leave", "left", "away"):
            st["gps_m"], st["gps_ts"] = max(st.get("gps_m") or 0, 10_000.0), time.time()
        await self._evaluate(d)
        return d["state"]

    async def observe(self, observations: dict) -> None:
        """From a sensor: {"lan": {device_name: bool}, "ble": [sightings]}"""
        for name, seen in (observations.get("lan") or {}).items():
            d = self.get(name)
            if d and seen:
                d["state"]["lan_ts"] = time.time()
                await self._evaluate(d)
        if observations.get("ble") is not None:
            await self._apply_ble(observations["ble"])

    async def _apply_ble(self, sightings: list[dict]) -> None:
        self.last_ble_scan = sightings
        for d in self.devices():
            if not (d["ble_id"] or d["ble_name"]):
                continue
            m = match_ble(d, sightings)
            st = d["state"]
            if m:
                prev = st.get("ble_rssi_s")
                sm = m["rssi"] if prev is None or time.time() - st.get("ble_ts", 0) > BLE_FRESH else 0.35 * m["rssi"] + 0.65 * prev
                st["ble_rssi_s"] = round(sm, 1)
                st["ble_rssi"] = m["rssi"]
                st["ble_m"] = rssi_to_m(sm, d["ble_tx_power"] or -59, d["ble_n"] or 2.2)
                st["ble_ts"] = time.time()
            await self._evaluate(d)

    # ── zone logic ──────────────────────────────────────────────────
    def _distance(self, d: dict, source: str) -> float | None:
        st, now = d["state"], time.time()
        ble = st.get("ble_m") if now - st.get("ble_ts", 0) < BLE_FRESH else None
        lan = 0.0 if now - st.get("lan_ts", 0) < self.edwin.settings.away_after_minutes * 60 else None
        gps = st.get("gps_m") if now - st.get("gps_ts", 0) < GPS_FRESH else None
        if source == "ble":
            return ble
        if source == "gps":
            return gps
        if source == "lan":
            return lan
        cands = [x for x in (ble, lan, gps) if x is not None]
        return min(cands) if cands else None

    def zone_of(self, d: dict) -> str:
        best = None
        for z in sorted(d["zones"], key=lambda z: z["max_m"]):
            dist = self._distance(d, z.get("source", "any"))
            if dist is not None and dist <= z["max_m"]:
                best = z["name"]
                break
        if best:
            return best
        any_d = self._distance(d, "any")
        return "away" if any_d is not None or d["state"].get("gps_ts") else "unknown"

    async def _evaluate(self, d: dict) -> None:
        st = d["state"]
        new = self.zone_of(d)
        old = st.get("zone", "unknown")
        st["distance_m"] = self._distance(d, "any")
        if new != old:
            # Debounce: require the new zone twice in a row (except GPS events, which are deliberate).
            if st.get("pending") != new and new not in ("home", "nearby") and old != "unknown":
                st["pending"] = new
                self._save_state(d)
                return
            st["pending"] = None
            st["zone"] = new
            st["since"] = time.time()
            self._save_state(d)
            await self._transition(d, old, new)
        else:
            st["pending"] = None
            self._save_state(d)
        self.edwin.hub.broadcast_nowait({"type": "presence"})

    async def _transition(self, d: dict, old: str, new: str) -> None:
        log.info("presence %s: %s → %s", d["name"], old, new)
        self.db.log("presence", {"device": d["name"], "from": old, "to": new})
        order = {z["name"]: i for i, z in enumerate(sorted(d["zones"], key=lambda z: z["max_m"]))}
        order.update({"away": 99, "unknown": 100})
        entering = [z for z in d["zones"] if order.get(z["name"], 99) >= order.get(new, 99)
                    and order.get(z["name"], 99) < order.get(old, 100)]
        exiting = [z for z in d["zones"] if order.get(z["name"], 99) < order.get(new, 99)
                   and order.get(z["name"], 99) >= order.get(old, 100)]
        if old == "unknown":
            return  # first reading after start-up: no greetings
        await self._place_reminders(d, entering, exiting)
        # Only act on the innermost zone entered, and every zone exited.
        if entering:
            z = min(entering, key=lambda z: z["max_m"])
            await self._act(d, z, z.get("on_enter", "none"), "enter")
        for z in exiting:
            await self._act(d, z, z.get("on_exit", "none"), "exit")
        for cb in self.on_transition:
            try:
                await cb(d, old, new)
            except Exception:
                log.exception("presence callback")

    async def _place_reminders(self, d: dict, entering: list, exiting: list) -> None:
        pr = self.db.kv_get("place_reminders", [])
        if not pr:
            return
        fired, keep = [], []
        names = {"enter": {z["name"] for z in entering}, "exit": {z["name"] for z in exiting}}
        for r in pr:
            hit = r["zone"] in names[r["direction"]] and (not r.get("device") or r["device"].lower() == d["name"].lower())
            (fired if hit else keep).append(r)
            if hit and r.get("repeat"):
                keep.append(r)
        if fired:
            self.db.kv_set("place_reminders", keep)
            for r in fired:
                await self.edwin.notify(f"Reminder for {r['person']}", r["message"], priority="high", speak=True)

    async def _act(self, d: dict, zone: dict, action: str, direction: str) -> None:
        if not action or action == "none":
            return
        ck = f"presence_cd:{d['name']}:{zone['name']}:{direction}"
        last = self.db.kv_get(ck, 0)
        if time.time() - last < float(zone.get("cooldown_min", 30)) * 60:
            return
        self.db.kv_set(ck, time.time())
        e = self.edwin
        owner_name = d.get("owner") or e.people.owner().name
        person = e.people.resolve_typed(owner_name)
        verb = "arrived in" if direction == "enter" else "left"
        dist = fmt_dist(d["state"].get("distance_m"), e.settings.units)
        if e.standby_on:
            if (direction == "enter" and zone["name"].lower() == "home" and e.settings.standby_wake_on_arrival
                    and action not in ("none", "notify")):
                e.set_standby(False)   # welcome home ends standby
            elif action not in ("none", "notify", "lock"):
                e.standby_hold("Presence", f"{owner_name} {verb} {zone['name']} ({dist}).")
                return
        if action == "notify":
            await e.notify("Presence", f"{owner_name}'s {d['name']} {verb} {zone['name']} ({dist}).", speak=False)
        elif action == "greet" and self._first_today(owner_name) and e.now().hour < 12:
            await e.system_turn(f"{owner_name} just arrived at the {zone['name']} for the first time today. Engage the "
                                f"'morning' protocol (keep the spoken part under 40 seconds).", person)
        elif action == "greet":
            await e.system_turn(f"{owner_name} just {verb} the {zone['name']} zone ({d['name']} at {dist}). "
                                f"Greet them briefly and naturally for the time of day (one sentence, maybe one "
                                f"useful heads-up).", person)
        elif action.startswith("protocol:"):
            await e.system_turn(f"{owner_name} {verb} {zone['name']} (detected via {d['name']}). Engage the "
                                f"'{action.split(':', 1)[1]}' protocol.", person, speak=direction == "enter")
        elif action.startswith("say:"):
            await e.notify(e.settings.assistant_name, action[4:], speak=True)
        elif action == "lock":
            await e.hub.emit({"type": "client_action", "action": "lock_hud"})

    def _first_today(self, who: str) -> bool:
        key = f"first_greet:{who}"
        today = self.edwin.now().strftime("%Y-%m-%d")
        if self.db.kv_get(key) == today:
            return False
        self.db.kv_set(key, today)
        return True

    # ── background scanning (when running at home) ─────────────────
    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        while True:
            s = self.edwin.settings
            try:
                if s.presence_lan_scan:
                    for d in self.devices():
                        if d["lan_host"] and await self.lan.seen(d["lan_host"]):
                            d["state"]["lan_ts"] = time.time()
                        await self._evaluate(d)
                if s.presence_ble_scan and (self.ble.available or time.time() - self.ble.failed_at > 60):
                    await self._apply_ble(await self.ble.scan(5))
            except Exception:
                log.exception("presence loop")
            await asyncio.sleep(max(5, s.presence_interval))

    async def calibrate(self, name: str, seconds: float = 10) -> dict:
        """Hold the phone 1 m (3 ft) from the computer; measures RSSI → tx_power."""
        d = self.get(name)
        if not d:
            raise KeyError(name)
        vals = []
        t_end = time.time() + seconds
        while time.time() < t_end:
            m = match_ble(d, await self.ble.scan(2.5))
            if m:
                vals.append(m["rssi"])
        if not vals:
            return {"ok": False, "error": "Phone not seen over Bluetooth. Check the Bluetooth name/ID."}
        vals.sort()
        tx = vals[len(vals) // 2]
        self.upsert(name, ble_tx_power=tx)
        return {"ok": True, "tx_power": tx, "samples": len(vals)}

    def summary(self) -> list[dict]:
        units = self.edwin.settings.units
        out = []
        for d in self.devices():
            st = d["state"]
            parts = [st.get("zone", "unknown")]
            if st.get("distance_m") is not None:
                parts.append(fmt_dist(st["distance_m"], units))
            out.append({"name": d["name"], "owner": d["owner"], "zone": st.get("zone", "unknown"),
                        "summary": " · ".join(parts), "state": st, "zones": d["zones"],
                        "lan_host": d["lan_host"], "ble_id": d["ble_id"], "ble_name": d["ble_name"],
                        "ble_tx_power": d["ble_tx_power"], "webhook_key": d["webhook_key"], "kind": d["kind"]})
        return out
