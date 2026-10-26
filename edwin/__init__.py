"""Edwin — a personal J.A.R.V.I.S.-style assistant powered by Claude."""

__version__ = "1.2.12.1"


def _hide_console_windows() -> None:
    """On Windows, every console program Edwin runs (ping, arp, powershell, git, pip…) would flash a black
    Command Prompt window. Default all child processes to CREATE_NO_WINDOW unless a caller chose flags itself.
    GUI apps (games, browsers) are unaffected by this flag."""
    import os
    if os.name != "nt":
        return
    import subprocess
    if getattr(subprocess.Popen, "_edwin_hidden", False):
        return
    orig = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        if not kwargs.get("creationflags"):
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        orig(self, *args, **kwargs)
    subprocess.Popen.__init__ = __init__
    subprocess.Popen._edwin_hidden = True


_hide_console_windows()
