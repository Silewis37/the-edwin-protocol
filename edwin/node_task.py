"""Windows: run this computer's Edwin node at sign-in (`edwin node-task on|off|status`).

The node switches WireGuard tunnels, which needs administrator rights, so the sign-in task runs "with highest
privileges". Creating, stopping or deleting such a task needs administrator rights too: when this isn't already
elevated, Windows shows one UAC prompt for all the steps together. If that's declined, the node still starts at
sign-in without administrator rights (phone presence and apps work; VPN switching doesn't) and says so.

The task runs `pythonw -m edwin node-tray` (the node plus its tray icon, which keeps it running): the node reads its address and token from
~/.edwin/node-run.json (written by `edwin setup --mode node` or the Setup.exe), so the token never sits in the task.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TASK = "Edwin Node"
_NO_WINDOW = 0x08000000


def _windows() -> bool:
    return sys.platform == "win32"


def _pythonw() -> Path:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, creationflags=_NO_WINDOW)


def _run_elevated(script: str) -> int | None:
    """Run a .cmd script as administrator (one UAC prompt) and wait. None if the prompt was declined."""
    if _is_admin():
        return subprocess.run(["cmd.exe", "/c", script], creationflags=_NO_WINDOW).returncode
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040                      # SEE_MASK_NOCLOSEPROCESS: keep a handle so we can wait for it
    info.lpVerb = "runas"
    info.lpFile = "cmd.exe"
    info.lpParameters = f'/c "{script}"'
    info.nShow = 0                               # hidden
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        return None                              # UAC declined (or no admin account available)
    ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 120_000)
    code = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(info.hProcess)
    return code.value


def _script(lines: list[str]) -> str:
    fd, path = tempfile.mkstemp(prefix="edwin-node-", suffix=".cmd")
    with os.fdopen(fd, "w", encoding="ascii", errors="replace") as f:
        f.write("@echo off\r\n" + "\r\n".join(lines) + "\r\n")
    return path


def exists() -> bool:
    return _windows() and _schtasks("/Query", "/TN", TASK).returncode == 0


def status() -> str:
    if not _windows():
        return "Node sign-in task: Windows only (Linux/Mac: see INSTALL.md → Edwin nodes)."
    r = _schtasks("/Query", "/TN", TASK, "/FO", "LIST")
    if r.returncode != 0:
        return "The node doesn't start at sign-in."
    state = next((ln.split(":", 1)[1].strip() for ln in r.stdout.splitlines() if ln.lower().startswith("status")), "?")
    return f"The node starts at sign-in (task '{TASK}', now: {state})."


def _task_xml(highest: bool) -> str:
    """The sign-in task, as Task Scheduler XML: schtasks' own options can't switch off Windows' defaults of
    "only start on AC power", "stop on battery" and "stop after 3 days", which kept the node off on a laptop."""
    from xml.sax.saxutils import escape
    user = escape(f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip("\\"))
    exe = escape(str(_pythonw()))
    wd = escape(str(Path(__file__).resolve().parent.parent))
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Edwin node: lets your main Edwin switch this PC's VPN, launch its apps and sense your phones.</Description></RegistrationInfo>
  <Triggers><LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId></LogonTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>{"HighestAvailable" if highest else "LeastPrivilege"}</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>999</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec><Command>{exe}</Command><Arguments>-m edwin node-tray</Arguments>
    <WorkingDirectory>{wd}</WorkingDirectory></Exec></Actions>
</Task>
"""


def _xml_file(highest: bool) -> str:
    fd, path = tempfile.mkstemp(prefix="edwin-node-", suffix=".xml")
    with os.fdopen(fd, "w", encoding="utf-16") as f:          # Task Scheduler wants UTF-16 with a BOM
        f.write(_task_xml(highest))
    return path


def start_at_login() -> str:
    """Create (or replace) the sign-in task and start the node now."""
    if not _windows():
        return status()
    xml_hi, xml_lo = _xml_file(True), _xml_file(False)
    script = _script([
        f'schtasks /End /TN "{TASK}" >nul 2>&1',             # stop an older node so it restarts with this version
        f'schtasks /Create /F /TN "{TASK}" /XML "{xml_hi}" >nul',
        "if errorlevel 1 exit /b 1",
        f'schtasks /Run /TN "{TASK}" >nul',
        "exit /b 0",
    ])
    try:
        code = _run_elevated(script)
        if code == 0:
            return "✔ The node starts at sign-in as administrator (needed for WireGuard), and it's running now."
        # declined or failed: still start at sign-in, just without administrator rights
        _schtasks("/End", "/TN", TASK)
        r = _schtasks("/Create", "/F", "/TN", TASK, "/XML", xml_lo)
        if r.returncode == 0:
            _schtasks("/Run", "/TN", TASK)
            return ("⚠ The node starts at sign-in and is running, but without administrator rights, so it can't "
                    "switch WireGuard tunnels. To fix that, run `edwin node-task on` again and choose Yes in the "
                    "Windows prompt.")
        return f"✘ Couldn't create the sign-in task: {(r.stderr or r.stdout).strip()[:200]}"
    finally:
        for f in (script, xml_hi, xml_lo):
            try:
                os.remove(f)
            except OSError:
                pass


def remove() -> str:
    """Stop the node and remove its sign-in task (used by the uninstaller)."""
    if not exists():
        return "The node wasn't set to start at sign-in."
    if "HighestAvailable" not in _schtasks("/Query", "/TN", TASK, "/XML").stdout:
        _schtasks("/End", "/TN", TASK)
        if _schtasks("/Delete", "/TN", TASK, "/F").returncode == 0:
            return "Removed the node's sign-in task."
    # an administrator task can only be stopped and deleted as administrator (one UAC prompt)
    script = _script([f'schtasks /End /TN "{TASK}" >nul 2>&1', f'schtasks /Delete /TN "{TASK}" /F >nul'])
    try:
        code = _run_elevated(script)
    finally:
        try:
            os.remove(script)
        except OSError:
            pass
    return "Removed the node's sign-in task." if code == 0 else \
        f"⚠ Couldn't remove the '{TASK}' task; delete it in Task Scheduler."
