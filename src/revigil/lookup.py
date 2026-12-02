"""Small cached HTTP JSON client for Crossref and OpenAlex (public bibliographic APIs).

No personal details are sent: a generic User-Agent, no mailto. Results are cached in
%LOCALAPPDATA%\\Revigil\\cache so a re-run costs nothing.
"""
import hashlib
import json
import time

import requests

from . import __version__
from .config import CACHE

UA = {"User-Agent": f"Revigil/{__version__} (reference and author checker)"}
_last = [0.0]


def get_json(url: str, params: dict | None = None, ttl_days: int = 30):
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    f = CACHE / f"{key}.json"
    if f.exists() and time.time() - f.stat().st_mtime < ttl_days * 86400:
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    wait = 0.25 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    for attempt in range(3):
        _last[0] = time.time()
        try:
            r = requests.get(url, params=params, headers=UA, timeout=30)
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 404:
            data = None
            break
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        r.raise_for_status()
        data = r.json()
        break
    else:
        raise RuntimeError(f"lookup failed: {url}")
    f.write_text(json.dumps(data), encoding="utf-8")
    return data
