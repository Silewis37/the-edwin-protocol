"""Device-side actions for the password vault: Windows Hello, the active window's title, and typing a login.

Runs on whichever computer you're at (this one, or a node such as your laptop).
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import time

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

HELLO_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$null = [Windows.Security.Credentials.UI.UserConsentVerifier, Windows.Security.Credentials.UI, ContentType = WindowsRuntime]
$avail = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability])
if ('__MODE__' -eq 'check') { "AVAIL:$avail"; exit 0 }
if ("$avail" -ne 'Available') { "AVAIL:$avail"; exit 0 }
$r = Await ([Windows.Security.Credentials.UI.UserConsentVerifier]::RequestVerificationAsync('__MSG__')) ([Windows.Security.Credentials.UI.UserConsentVerificationResult])
"RESULT:$r"
"""


def _ps(script: str, timeout: float) -> str:
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                        script], capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    return (p.stdout or "") + (p.stderr or "")


def hello_available() -> dict:
    if os.name != "nt":
        return {"hello": False, "why": "Windows Hello is Windows-only"}
    try:
        out = _ps(HELLO_PS.replace("__MODE__", "check").replace("__MSG__", ""), 30)
    except Exception as ex:
        return {"hello": False, "why": str(ex)}
    state = next((ln.split(":", 1)[1].strip() for ln in out.splitlines() if ln.startswith("AVAIL:")), "")
    why = {"DeviceNotPresent": "no Windows Hello camera or fingerprint reader",
           "NotConfiguredForUser": "Windows Hello isn't set up for this account (Settings → Accounts → Sign-in options)",
           "DisabledByPolicy": "Windows Hello is disabled by policy", "DeviceBusy": "the Hello device is busy"}
    return {"hello": state == "Available", "state": state or "unknown", "why": why.get(state, out.strip()[-200:])}


def hello_verify(message: str) -> dict:
    if os.name != "nt":
        return {"ok": False, "unavailable": True, "error": "Windows Hello is Windows-only."}
    msg = (message or "Edwin needs to confirm it's you").replace("'", "’")[:200]
    try:
        out = _ps(HELLO_PS.replace("__MODE__", "verify").replace("__MSG__", msg), 120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "Windows Hello timed out."}
    except Exception as ex:
        return {"ok": False, "unavailable": True, "error": str(ex)}
    for ln in out.splitlines():
        if ln.startswith("AVAIL:"):
            return {"ok": False, "unavailable": True, "error": f"Windows Hello isn't available ({ln[6:].strip()})."}
        if ln.startswith("RESULT:"):
            r = ln[7:].strip()
            return {"ok": r == "Verified", "result": r,
                    "error": "" if r == "Verified" else {"Canceled": "Windows Hello was cancelled.",
                                                         "RetriesExhausted": "Too many failed Windows Hello tries."}
                    .get(r, f"Windows Hello said: {r}")}
    return {"ok": False, "unavailable": True, "error": "Windows Hello didn't respond: " + out.strip()[-200:]}


# ── active window ──
def foreground_title() -> str:
    try:
        if os.name == "nt":
            import ctypes
            u = ctypes.windll.user32
            h = u.GetForegroundWindow()
            n = u.GetWindowTextLengthW(h)
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, buf, n + 1)
            return buf.value
        if sys.platform == "darwin":
            return subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of first '
                                   'application process whose frontmost is true'], capture_output=True, text=True,
                                  timeout=5).stdout.strip()
        if shutil.which("xdotool"):
            return subprocess.run(["xdotool", "getactivewindow", "getwindowname"], capture_output=True, text=True,
                                  timeout=5).stdout.strip()
    except Exception:
        pass
    return ""


# ── typing ──
def _win_type(parts: list[dict], delay: float) -> None:
    import ctypes
    from ctypes import wintypes

    ULONG_PTR = ctypes.POINTER(ctypes.c_ulong)

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    KEYUP, UNICODE = 0x0002, 0x0004
    VK = {"tab": 0x09, "enter": 0x0D}

    def send(inputs):
        arr = (INPUT * len(inputs))(*inputs)
        ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))

    def key(vk):
        send([INPUT(1, _U(ki=KEYBDINPUT(vk, 0, 0, 0, None))), INPUT(1, _U(ki=KEYBDINPUT(vk, 0, KEYUP, 0, None)))])

    for p in parts:
        if p.get("key"):
            key(VK[p["key"]])
        else:
            for ch in p.get("text", ""):
                code = ord(ch)
                units = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
                for u_ in units:
                    send([INPUT(1, _U(ki=KEYBDINPUT(0, u_, UNICODE, 0, None))),
                          INPUT(1, _U(ki=KEYBDINPUT(0, u_, UNICODE | KEYUP, 0, None)))])
                time.sleep(0.008)
        time.sleep(delay)


def type_parts(parts: list[dict], delay: float = 0.25) -> dict:
    """parts: [{"text": "user@x.com"}, {"key": "tab"}, {"text": "secret"}, {"key": "enter"}]"""
    try:
        if os.name == "nt":
            _win_type(parts, delay)
        elif sys.platform == "darwin":
            for p in parts:
                if p.get("key"):
                    code = {"tab": 48, "enter": 36}[p["key"]]
                    subprocess.run(["osascript", "-e", f'tell application "System Events" to key code {code}'], timeout=5)
                else:
                    subprocess.run(["osascript", "-e", 'on run argv\ntell application "System Events" to keystroke '
                                    '(item 1 of argv)\nend run', p["text"]], timeout=15)
                time.sleep(delay)
        elif shutil.which("xdotool"):
            for p in parts:
                if p.get("key"):
                    subprocess.run(["xdotool", "key", {"tab": "Tab", "enter": "Return"}[p["key"]]], timeout=5)
                else:
                    subprocess.run(["xdotool", "type", "--delay", "12", "--", p["text"]], timeout=30)
                time.sleep(delay)
        else:
            return {"ok": False, "error": "Typing isn't supported on this computer (Linux needs xdotool)."}
    except Exception as ex:
        return {"ok": False, "error": f"Couldn't type: {ex}"}
    return {"ok": True}


async def handle(action: str, args: dict) -> dict:
    if action == "caps":
        return {"ok": True, **(await asyncio.to_thread(hello_available)), "can_type": os.name == "nt" or
                sys.platform == "darwin" or bool(shutil.which("xdotool")), "platform": sys.platform}
    if action == "hello":
        return await asyncio.to_thread(hello_verify, args.get("message", ""))
    if action == "window":
        return {"ok": True, "title": await asyncio.to_thread(foreground_title)}
    if action == "type":
        title = await asyncio.to_thread(foreground_title)
        want = [w.lower() for w in args.get("expect_any") or [] if w]
        if want and not any(w in title.lower() for w in want):
            return {"ok": False, "wrong_window": True, "title": title,
                    "error": f"The window in front is “{title or 'unknown'}”, not {args.get('site', 'the site')}."}
        r = await asyncio.to_thread(type_parts, args.get("parts") or [], float(args.get("delay") or 0.25))
        return {**r, "title": title}
    return {"ok": False, "error": f"unknown auth action {action}"}
