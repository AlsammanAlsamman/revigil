"""The tray icon: Revigil's dashboard server runs inside this process, with an icon in the
notification area (Windows), menu bar (macOS) or system tray (Linux).

  Click / Open Revigil   the dashboard in its own window (Edge or Chrome app window, else the browser)
  Open articles folder   the workspace's articles/ folder
  Quit                   stops watching mail
Notifications: new review invitations, receipts, decisions and Web of Science forwards (toasts.jsonl).
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .config import ARTICLES, HOME, PORT, TOASTS_FILE, log

ASSETS = Path(__file__).parent / "assets"
URL = f"http://127.0.0.1:{PORT}"


def _browser_app():
    """An Edge or Chrome binary that can open the dashboard as an app window."""
    cands = [shutil.which(n) for n in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser")]
    pf = [os.environ.get(k, "") for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    cands += [str(Path(p) / sub) for p in pf if p for sub in (r"Microsoft\Edge\Application\msedge.exe",
                                                              r"Google\Chrome\Application\chrome.exe")]
    cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return next((c for c in cands if c and Path(c).exists()), None)


def open_dashboard():
    exe = _browser_app()
    if exe:
        subprocess.Popen([exe, f"--app={URL}", f"--user-data-dir={HOME / 'window'}", "--no-first-run",
                          "--window-size=1360,900"], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        webbrowser.open(URL)


def _up() -> bool:
    import socket
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


def _serve():
    from . import server
    while True:                     # restart the server if it ever stops
        try:
            server.main(PORT)
            return
        except Exception as e:
            log(f"server stopped: {e}; restarting in 30 s")
            time.sleep(30)


def main(require: bool = False) -> int:
    if _up():                       # already running (a second start): just show it
        open_dashboard()
        return 0
    try:
        import pystray
        from PIL import Image
    except ImportError:
        if require:
            print("The tray needs pystray: pip install revigil[tray]")
            return 1
        from . import server
        print(f"Revigil dashboard: {URL}  (Ctrl+C to stop; pip install revigil[tray] for a tray icon)")
        threading.Timer(1.5, lambda: webbrowser.open(URL)).start()
        return server.main(PORT)

    threading.Thread(target=_serve, daemon=True, name="server").start()
    background = "--background" in sys.argv or os.environ.get("REVIGIL_BACKGROUND")

    def on_open(icon=None, item=None):
        open_dashboard()

    def on_folder(icon=None, item=None):
        from .intake import open_path
        ARTICLES.mkdir(parents=True, exist_ok=True)
        open_path(ARTICLES)

    def on_quit(icon, item=None):
        icon.visible = False
        icon.stop()

    menu = pystray.Menu(pystray.MenuItem("Open Revigil", on_open, default=True),
                        pystray.MenuItem("Open articles folder", on_folder),
                        pystray.Menu.SEPARATOR,
                        pystray.MenuItem("Quit (stop watching mail)", on_quit))
    icon = pystray.Icon("Revigil", Image.open(ASSETS / "tray.png"), "Revigil: watching your reviews", menu)

    def watch_toasts():
        pos = TOASTS_FILE.stat().st_size if TOASTS_FILE.exists() else 0
        while True:
            time.sleep(3)
            try:
                size = TOASTS_FILE.stat().st_size if TOASTS_FILE.exists() else 0
                if size < pos:
                    pos = 0
                if size == pos:
                    continue
                with TOASTS_FILE.open("r", encoding="utf-8") as f:
                    f.seek(pos)
                    lines = f.read()
                    pos = f.tell()
                items = [json.loads(x) for x in lines.splitlines() if x.strip()]
                if len(items) == 1:
                    icon.notify(items[0]["text"], f"Revigil: {items[0]['title']}")
                elif items:
                    body = "\n".join(f"{x['title']}: {x['text']}" for x in items[-4:])
                    more = f"\n...and {len(items) - 4} more" if len(items) > 4 else ""
                    icon.notify(body + more, f"Revigil: {len(items)} new review e-mails")
            except Exception as e:      # a notification must never stop the tray
                log(f"tray notification failed: {e}")

    def setup(icon):
        icon.visible = True
        threading.Thread(target=watch_toasts, daemon=True).start()
        if not background:
            for _ in range(60):
                if _up():
                    break
                time.sleep(0.5)
            open_dashboard()

    icon.run(setup)
    return 0
