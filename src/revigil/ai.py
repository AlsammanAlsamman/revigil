"""Local AI for Revigil: open-weight models running on this computer through Ollama.

Nothing in this module talks to a cloud AI service. Manuscript text goes only to the Ollama
server on 127.0.0.1 (or the OLLAMA_HOST you set yourself). Unpublished manuscripts are
confidential; see AGREEMENT.md.

The catalogue lists light, openly published models (download under 8 GB) that were benchmarked
on Revigil's own review tasks (benchmarks/). The one marked "recommended" is downloaded on first
run once the reviewer agrees; the others can be chosen in Settings.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

from .config import log

HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
if not HOST.startswith("http"):
    HOST = "http://" + HOST

# size_gb: download size; ram_gb: comfortable memory (RAM or GPU) at the context Revigil uses.
# score: overall result on benchmarks/ (0-100, higher is better), filled in from benchmarks/results.json.
CATALOG = [
    {"tag": "qwen3.5:4b", "name": "Qwen 3.5 4B", "size_gb": 3.4, "ram_gb": 6, "license": "Apache-2.0",
     "maker": "Alibaba Qwen", "note": "", "recommended": False},
    {"tag": "qwen3.5:9b", "name": "Qwen 3.5 9B", "size_gb": 6.6, "ram_gb": 10, "license": "Apache-2.0",
     "maker": "Alibaba Qwen", "note": "", "recommended": False},
    {"tag": "gemma4:e4b", "name": "Gemma 4 E4B", "size_gb": 6.6, "ram_gb": 8, "license": "Gemma terms of use",
     "maker": "Google DeepMind", "note": "", "recommended": False},
    {"tag": "gemma3:4b", "name": "Gemma 3 4B", "size_gb": 3.3, "ram_gb": 6, "license": "Gemma terms of use",
     "maker": "Google DeepMind", "note": "", "recommended": False},
    {"tag": "phi4-mini", "name": "Phi-4 mini 3.8B", "size_gb": 2.5, "ram_gb": 5, "license": "MIT",
     "maker": "Microsoft", "note": "", "recommended": False},
    {"tag": "granite4:3b", "name": "Granite 4 3B", "size_gb": 2.1, "ram_gb": 4, "license": "Apache-2.0",
     "maker": "IBM", "note": "", "recommended": False},
    {"tag": "llama3.2:3b", "name": "Llama 3.2 3B", "size_gb": 2.0, "ram_gb": 4, "license": "Llama 3.2 community license",
     "maker": "Meta", "note": "", "recommended": False},
]
_RESULTS = Path(__file__).parent / "data" / "benchmark.json"


def catalog() -> list:
    """The catalogue with benchmark scores merged in (data/benchmark.json, written by benchmarks/run.py)."""
    try:
        bench = json.loads(_RESULTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bench = {}
    out = []
    for m in CATALOG:
        b = bench.get("models", {}).get(m["tag"], {})
        out.append({**m, "score": b.get("score"), "tokens_per_s": b.get("tokens_per_s"),
                    "recommended": m["tag"] == bench.get("recommended") or (not bench and m["recommended"]),
                    "note": b.get("note") or m["note"], "size_gb": b.get("size_gb") or m["size_gb"]})
    return sorted(out, key=lambda m: (not m["recommended"], -(m["score"] or 0)))


def recommended() -> str:
    c = catalog()
    return next((m["tag"] for m in c if m["recommended"]), c[0]["tag"])


# ---- the Ollama runtime ----
def ollama_exe() -> str | None:
    found = shutil.which("ollama")
    if found:
        return found
    for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
              Path("/usr/local/bin/ollama"), Path("/Applications/Ollama.app/Contents/Resources/ollama")):
        if p.exists():
            return str(p)
    return None


def running() -> bool:
    try:
        return requests.get(f"{HOST}/api/version", timeout=2).ok
    except requests.RequestException:
        return False


def start() -> bool:
    """Start `ollama serve` in the background when Ollama is installed but not running."""
    if running():
        return True
    exe = ollama_exe()
    if not exe:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, close_fds=True)
    for _ in range(30):
        time.sleep(0.5)
        if running():
            return True
    return False


def install_ollama(progress=None) -> str:
    """Install Ollama (the open-source local model runner). Windows: winget; macOS/Linux: show how."""
    if ollama_exe():
        return "Ollama is already installed."
    if sys.platform == "win32" and shutil.which("winget"):
        if progress:
            progress(0, 1)
        r = subprocess.run(["winget", "install", "--id", "Ollama.Ollama", "-e", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, text=True, timeout=1800,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log(f"winget install Ollama: exit {r.returncode}\n{r.stdout[-1500:]}{r.stderr[-800:]}")
        if not ollama_exe():
            raise RuntimeError("Installing Ollama failed. Download it from https://ollama.com/download and run Revigil again.")
        start()
        return "Ollama installed."
    raise RuntimeError("Install Ollama from https://ollama.com/download (macOS/Linux: curl -fsSL https://ollama.com/install.sh | sh), "
                       "then come back to this page.")


def installed() -> list:
    try:
        r = requests.get(f"{HOST}/api/tags", timeout=5)
        r.raise_for_status()
        return [{"tag": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1)} for m in r.json().get("models", [])]
    except requests.RequestException:
        return []


def _has(tag: str, inst: list) -> bool:
    names = {m["tag"] for m in inst}
    return tag in names or (":" not in tag and f"{tag}:latest" in names)


def status(settings: dict) -> dict:
    inst = installed() if running() else []
    chosen = settings.get("ai_model") or ""
    usable = chosen if chosen and _has(chosen, inst) else next((m["tag"] for m in catalog() if _has(m["tag"], inst)), None)
    return {"backend": settings.get("ai_backend", "local"), "ollama_installed": bool(ollama_exe()), "running": running(),
            "host": HOST, "installed": inst, "model": usable, "chosen": chosen, "recommended": recommended(),
            "catalog": [{**m, "installed": _has(m["tag"], inst)} for m in catalog()]}


def pull(tag: str, progress=None) -> str:
    """Download a model (streams Ollama's progress)."""
    if not start():
        raise RuntimeError("Ollama is not installed or does not start.")
    with requests.post(f"{HOST}/api/pull", json={"model": tag, "stream": True}, stream=True, timeout=(10, 3600)) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            j = json.loads(line)
            if j.get("error"):
                raise RuntimeError(f"download of {tag} failed: {j['error']}")
            if progress and j.get("total"):
                progress(round(100 * j.get("completed", 0) / j["total"]), 100)
    return f"{tag} is ready."


def chat(model: str, system: str, prompt: str, schema: dict | None = None, num_ctx: int = 16384,
         timeout: int = 900) -> dict:
    """One answer from a local model. With a JSON schema the answer is parsed JSON.

    Returns {"text" or "json", "seconds", "tokens", "tokens_per_s"}. Temperature 0: repeatable.
    A model named "<provider>::<model>" (e.g. "claude::claude-opus-5-5") goes to cloud.chat, which refuses
    unless the run carries the reviewer's per-article consent for that provider."""
    if "::" in model:
        from . import cloud
        provider, name = model.split("::", 1)
        return cloud.chat(provider, name, system, prompt, schema)
    if not start():
        raise RuntimeError("Ollama is not running. Install it in Settings → Local AI.")
    body = {"model": model, "stream": False, "think": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            # num_predict: a cap on the answer, so a small model that keeps padding its JSON cannot run for minutes
            "options": {"temperature": 0, "num_ctx": num_ctx, "seed": 7, "num_predict": 2500}}
    if schema:
        body["format"] = schema
    t = time.time()
    r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
    if r.status_code == 400 and "think" in r.text:          # models without a thinking switch
        body.pop("think")
        r = requests.post(f"{HOST}/api/chat", json=body, timeout=timeout)
    r.raise_for_status()
    j = r.json()
    text = (j.get("message") or {}).get("content", "")
    out = {"seconds": round(time.time() - t, 1), "tokens": j.get("eval_count"),
           "tokens_per_s": round(j["eval_count"] / (j["eval_duration"] / 1e9), 1) if j.get("eval_duration") else None}
    if schema:
        try:
            out["json"] = json.loads(text)
        except ValueError:
            out["json"], out["raw"] = None, text[:2000]
    else:
        out["text"] = text
    return out
