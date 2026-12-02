"""Paths, settings and secrets. Nothing secret is written to disk by this module:
mailbox passwords go to the OS keyring (Windows Credential Manager, macOS Keychain, ...).

Two places:
  HOME       Revigil's own data: settings, mail events, logs, lookup cache
             (Windows: %LOCALAPPDATA%\\Revigil, macOS: ~/Library/Application Support/Revigil,
             Linux: ~/.local/share/Revigil; override with REVIGIL_HOME)
  WORKSPACE  your review folder: articles/<id>/round-N/... (set in Settings or with
             REVIGIL_WORKSPACE / --workspace; default Documents/Revigil). It holds the
             manuscripts, so it stays on your computer and must never be put in a public repository.
"""
import datetime
import json
import logging
import logging.handlers
import os
import threading
from pathlib import Path

import keyring
from platformdirs import user_data_dir, user_documents_dir

HOME = Path(os.environ.get("REVIGIL_HOME") or user_data_dir("Revigil", appauthor=False, roaming=False))
HOME.mkdir(parents=True, exist_ok=True)
CACHE = HOME / "cache"
CACHE.mkdir(exist_ok=True)
SETTINGS_FILE = HOME / "settings.json"
EVENTS_FILE = HOME / "mail_events.json"
TOASTS_FILE = HOME / "toasts.jsonl"          # the tray reads this and shows notifications
LOG_FILE = HOME / "revigil.log"


def _settings_raw() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def default_workspace() -> Path:
    return Path(user_documents_dir()) / "Revigil"


WORKSPACE = Path(os.environ.get("REVIGIL_WORKSPACE") or _settings_raw().get("workspace") or default_workspace())
ARTICLES = Path(os.environ.get("REVIGIL_ARTICLES") or WORKSPACE / "articles")
# optional: a ReviewerManager-style skill whose lessons.md changelog feeds the "Skill growth" tab
SKILLS = WORKSPACE / ".claude" / "skills"

KEYRING_SERVICE = os.environ.get("REVIGIL_KEYRING", "Revigil")
PORT = int(os.environ.get("REVIGIL_PORT", "4310"))
WOS_ADDRESS = "reviews@webofscience.com"

# Common providers. Basic-auth IMAP needs an app password (Gmail, Yahoo, iCloud).
# Microsoft 365 work accounts often block IMAP passwords entirely (OAuth only).
PROVIDERS = {
    "gmail.com": ("imap.gmail.com", 993, "smtp.gmail.com", 465),
    "googlemail.com": ("imap.gmail.com", 993, "smtp.gmail.com", 465),
    "outlook.com": ("outlook.office365.com", 993, "smtp-mail.outlook.com", 587),
    "hotmail.com": ("outlook.office365.com", 993, "smtp-mail.outlook.com", 587),
    "live.com": ("outlook.office365.com", 993, "smtp-mail.outlook.com", 587),
    "yahoo.com": ("imap.mail.yahoo.com", 993, "smtp.mail.yahoo.com", 465),
    "icloud.com": ("imap.mail.me.com", 993, "smtp.mail.me.com", 587),
}

AGREEMENT_VERSION = 2

DEFAULTS = {
    "workspace": "",                # empty: default_workspace()
    "agreement": None,              # {"version", "accepted_at"} once the reviewer agreement is accepted
    "ai_backend": "local",          # "local" (Ollama on this computer) or "off"; cloud AI is never the default
    "ai_model": "",                 # empty: the recommended model of ai.CATALOG that is installed
    "cloud": {},                    # per cloud provider: {"agreement": {...}, "model": ...}; keys in the OS keyring
    "accounts": [],                 # [{email, imap_host, imap_port, smtp_host, smtp_port, folder, enabled}]
    "poll_minutes": 10,
    "lookback_days": 30,
    "wos_mode": "ask",              # "ask": button in the dashboard; "auto": forward without asking
    "wos_from": "",                 # account that forwards to WoS (must be the e-mail in your WoS profile)
    "notify_emails": [],            # extra addresses that get a short alert copy
    "notify_on": ["invitation", "receipt", "decision", "reminder", "cancelled"],
}

_lock = threading.Lock()


def load_settings() -> dict:
    s = dict(DEFAULTS)
    if SETTINGS_FILE.exists():
        try:
            s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return s


def save_settings(s: dict) -> None:
    with _lock:
        s = {k: v for k, v in s.items() if k not in ("has_password", "last_poll")}
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(s, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)


def guess_servers(email: str):
    d = detect_provider(email)
    return (d["imap_host"], d["imap_port"], d["smtp_host"], d["smtp_port"])


def _dns(kind: str, name: str) -> str:
    """Raw nslookup output (Windows has no DNS library in the standard library). Only DNS is asked."""
    import subprocess
    try:
        return subprocess.run(["nslookup", f"-type={kind}", name], capture_output=True, text=True, timeout=8,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
    except Exception:
        return ""


_detect_cache: dict = {}
GOOGLE = ("imap.gmail.com", 993, "smtp.gmail.com", 465)
MS365 = ("outlook.office365.com", 993, "smtp.office365.com", 587)


def detect_provider(email: str) -> dict:
    """Work out the IMAP/SMTP servers of any address from its domain's DNS (MX, SPF, SRV records).

    provider: google | microsoft365 | yahoo | icloud | zoho | srv | unknown
    """
    import re
    domain = email.rsplit("@", 1)[-1].lower().strip()
    if domain in _detect_cache:
        return _detect_cache[domain]
    out = lambda prov, srv, note="": {"domain": domain, "provider": prov, "imap_host": srv[0], "imap_port": srv[1],
                                      "smtp_host": srv[2], "smtp_port": srv[3], "note": note}
    known = {"gmail.com": "google", "googlemail.com": "google", "outlook.com": "outlook", "hotmail.com": "outlook",
             "live.com": "outlook", "yahoo.com": "yahoo", "icloud.com": "icloud", "me.com": "icloud"}
    if domain in known:
        res = out(known[domain], PROVIDERS.get(domain, GOOGLE if known[domain] == "google" else PROVIDERS["icloud.com"]))
    else:
        mx, txt = _dns("mx", domain), _dns("txt", domain)
        if "google.com" in mx or "googlemail.com" in mx or "include:_spf.google.com" in txt:
            res = out("google", GOOGLE, "Google Workspace: use an app password, and IMAP must be on.")
        elif "outlook.com" in mx or "spf.protection.outlook.com" in txt:
            res = out("microsoft365", MS365)
        elif "yahoodns" in mx:
            res = out("yahoo", PROVIDERS["yahoo.com"])
        elif "zoho" in mx:
            res = out("zoho", ("imap.zoho.com", 993, "smtp.zoho.com", 465))
        else:
            srv = _dns("srv", f"_imaps._tcp.{domain}")
            m = re.search(r"svr hostname\s*=\s*(\S+)", srv)
            if m:
                res = out("srv", (m.group(1).rstrip("."), 993, f"smtp.{domain}", 465))
            else:
                res = out("unknown", (f"imap.{domain}", 993, f"smtp.{domain}", 465),
                          "Server names are a guess: check them with your IT or mail provider.")
    _detect_cache[domain] = res
    return res


# ---- secrets (Windows Credential Manager through keyring) ----
def set_password(email: str, password: str) -> None:
    keyring.set_password(KEYRING_SERVICE, f"mail:{email.lower()}", password)


def get_password(email: str):
    try:
        return keyring.get_password(KEYRING_SERVICE, f"mail:{email.lower()}")
    except Exception:
        return None


def delete_password(email: str) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, f"mail:{email.lower()}")
    except Exception:
        pass


def toast(title: str, text: str) -> None:
    """Queue a tray balloon (the tray script tails this file)."""
    with _lock, TOASTS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"title": title[:60], "text": text[:250]}) + "\n")


_logger = logging.getLogger("revigil")
if not _logger.handlers:
    _logger.setLevel(logging.INFO)
    try:   # a log file that cannot be opened (locked, read-only) must never stop Revigil
        _fh = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=5_000_000, backupCount=2, encoding="utf-8", delay=True)
        _fh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
        _logger.addHandler(_fh)
    except OSError:
        _logger.addHandler(logging.NullHandler())
    logging.raiseExceptions = False


def log(msg: str) -> None:
    _logger.info(msg)
    stream = __import__("sys").stderr
    if stream is not None:                       # a windowed exe has no console
        try:
            stream.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
            stream.flush()
        except (OSError, ValueError, UnicodeError):
            pass
