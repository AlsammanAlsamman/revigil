"""Start menu, Desktop and sign-in (Startup) shortcuts on Windows.

They start the tray without a console window: Revigil.exe when Revigil runs as the installed
program, otherwise pythonw.exe -m revigil.
"""
import os
import subprocess
import sys
from pathlib import Path

ICON = Path(__file__).parent / "assets" / "revigil.ico"


def _target() -> tuple[str, str]:
    if getattr(sys, "frozen", False):                   # the PyInstaller program: the windowed Revigil.exe
        gui = Path(sys.executable).with_name("Revigil.exe")
        return str(gui if gui.exists() else sys.executable), ""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return (str(pyw) if pyw.exists() else sys.executable), "-m revigil"


def _folders():
    if sys.platform != "win32":
        raise SystemExit("shortcuts are made on Windows only; on macOS/Linux start `revigil` from your login items.")
    app = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows"
    return [(app / "Start Menu" / "Programs", ""), (Path.home() / "Desktop", ""),
            (app / "Start Menu" / "Programs" / "Startup", " --background")]


def _ps(script: str) -> None:
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def install() -> int:
    exe, args = _target()
    q = lambda s: str(s).replace("'", "''")
    for folder, extra in _folders():
        if not folder.exists():
            continue
        lnk = folder / "Revigil.lnk"
        _ps(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(lnk)}');"
            f"$s.TargetPath='{q(exe)}';$s.Arguments='{q((args + extra).strip())}';"
            f"$s.IconLocation='{q(ICON)}';$s.WorkingDirectory='{q(Path.home())}';"
            f"$s.Description='Revigil: peer-review dashboard and mail watcher';$s.Save()")
        print(f"Shortcut: {lnk}")
    return 0


def uninstall() -> int:
    for folder, _ in _folders():
        lnk = folder / "Revigil.lnk"
        if lnk.exists():
            lnk.unlink()
            print(f"Removed {lnk}")
    return 0
