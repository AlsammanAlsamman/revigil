"""Local web server (127.0.0.1 only) for the Revigil dashboard, plus the mail watcher thread.

Every POST needs the X-Revigil-Token header that is baked into the page at load time, and the
Host header must be localhost, so other websites open in the browser cannot drive it.
Until the reviewer agreement (AGREEMENT.md) is accepted, only the agreement can be posted.
"""
import datetime
import json
import mimetypes
import os
import re
import secrets
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, ai, aicheck, authorcheck, cloud, intake, integrity, mailwatch, refcheck, store
from .config import (AGREEMENT_VERSION, ARTICLES, PORT, WORKSPACE, delete_password, detect_provider, get_password,
                     guess_servers, load_settings, log, save_settings, set_password)

WEB = Path(__file__).parent / "web"
ASSETS = Path(__file__).parent / "assets"
AGREEMENT_FILE = Path(__file__).parent / "data" / "AGREEMENT.md"
TOKEN = secrets.token_urlsafe(24)
JOBS: dict = {}
WATCHER = mailwatch.Watcher()
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CHECKS = ("integrity", "references", "authors", "ai")
_jobs_lock = threading.Lock()


def _job(name: str, fn):
    with _jobs_lock:                     # marked running before the thread starts: a double click starts it once
        if JOBS.get(name, {}).get("state") == "running":
            return False
        JOBS[name] = {"state": "running", "progress": ""}

    def run():
        try:
            fn(lambda i, n: JOBS[name].__setitem__("progress", f"{i}/{n}"))
            JOBS[name] = {"state": "done"}
        except Exception as e:
            log(traceback.format_exc())
            JOBS[name] = {"state": "error", "error": str(e)[:300]}
    threading.Thread(target=run, daemon=True).start()
    return True


def _int(v, default=None, lo=None, hi=None):
    """An integer from the request, or the default: a bad value never becomes a 500."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def agreed(s=None) -> bool:
    return ((s or load_settings()).get("agreement") or {}).get("version") == AGREEMENT_VERSION


def public_settings():
    s = load_settings()
    for a in s["accounts"]:
        a["has_password"] = bool(get_password(a["email"]))
    s["last_poll"] = WATCHER.last
    s["workspace_now"] = str(WORKSPACE)
    s["articles_dir"] = str(ARTICLES)
    s["agreed"] = agreed(s)
    return s


def article_detail(aid: str):
    d = store.article_dir(aid)
    if not d:
        return None
    a = store.load_article(d)
    raw = json.loads((d / "article.json").read_text(encoding="utf-8"))
    a["raw"] = {k: raw.get(k) for k in ("field", "species", "keywords", "study_summary", "notes")}
    for r in a["rounds"]:
        rdir = d / r["folder"]
        r["files"] = {k: (rdir / k).exists() for k in ("review.txt", "review.docx", "reviewer-notes.md")}
        r["prepared"] = [p.name for p in sorted((rdir / "prepared").glob("*.txt"))] if (rdir / "prepared").exists() else []
    # improvement between rounds: points raised and compliance of earlier comments
    prev = None
    for r in a["rounds"]:
        tot = (r["review"] or {}).get("total")
        r["delta_points"] = (tot - prev) if (tot is not None and prev is not None) else None
        prev = tot if tot is not None else prev
    a["mail"] = [e for e in mailwatch.load_events() if e.get("article") == aid]
    return a


def _stamp_test(acc: dict, check: dict) -> None:
    """Remember the latest access check on the account (shown in Settings)."""
    acc["access"] = {"ok": check["ok"], "imap": check["imap"], "smtp": check["smtp"],
                     "message": check["message"], "at": f"{datetime.datetime.now():%Y-%m-%d %H:%M}"}


class H(BaseHTTPRequestHandler):
    server_version = f"Revigil/{__version__}"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def _cloud_ok(provider: str, article: dict, confirm: dict, key_needed: bool = True) -> str | None:
        """None when a cloud run of this article is allowed: provider agreement (and key), the reviewer's
        statement that this journal allows it, and the journal's name typed (or ALLOWED when it is unknown)."""
        st = cloud.status().get(provider)
        if not st:
            return "unknown cloud AI"
        if not st["accepted"] or (key_needed and not st["has_key"]):
            return f"set up {st['name']} first: Settings → Cloud AI (agreement and API key)"
        if confirm.get("journal_allows") is not True or confirm.get("responsible") is not True:
            return "tick both statements: the journal allows it, and you are responsible"
        if not cloud.journal_matches(confirm.get("typed"), article.get("journal")):
            return ("type the journal's name exactly as shown" if article.get("journal")
                    else "the journal is unknown: type ALLOWED")
        return None

    @classmethod
    def _agent_ok(cls, provider: str, article: dict, confirm: dict) -> str | None:
        """None when this article may be opened in the provider's AI app (no API key needed)."""
        if provider not in cloud.AGENTS:
            return "unknown AI app"
        err = cls._cloud_ok(provider, article, confirm, key_needed=False)
        if err:
            return err
        if not cloud.status()[provider]["agent_ready"]:
            return f"{cloud.AGENTS[provider]['name']} was not found on this computer: see Settings → Cloud AI"
        return None

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _file(self, base: Path, rel: str):
        f = (base / rel).resolve()
        if base.resolve() not in f.parents or not f.is_file():
            return self._send(404, {"error": "not found"})
        return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path
        try:
            if p in ("/", "/index.html"):
                html = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if p.startswith("/static/"):
                return self._file(WEB, p[len("/static/"):])
            if p.startswith("/assets/"):
                return self._file(ASSETS, p[len("/assets/"):])
            if p == "/favicon.ico":
                return self._file(ASSETS, "revigil.ico")
            if p == "/api/health":
                return self._send(200, {"ok": True, "version": __version__})
            if p == "/api/agreement":
                return self._send(200, {"version": AGREEMENT_VERSION, "accepted": agreed(),
                                        "text": AGREEMENT_FILE.read_text(encoding="utf-8")})
            if p == "/api/overview":
                return self._send(200, store.overview())
            m = re.fullmatch(r"/api/article/([A-Za-z0-9._-]+)", p)
            if m:
                a = article_detail(m.group(1))
                return self._send(200 if a else 404, a or {"error": "no such article"})
            m = re.fullmatch(r"/api/article/([A-Za-z0-9._-]+)/checks/(" + "|".join(CHECKS) + ")", p)
            if m:
                rd = store.round_dir(m.group(1), _int(q.get("round")))
                f = rd / "checks" / f"{m.group(2)}.json" if rd else None
                if not f or not f.exists():
                    return self._send(404, {"error": "not run yet"})
                return self._send(200, f.read_bytes())
            if p == "/api/mail/events":
                ev = sorted(mailwatch.load_events(), key=lambda e: e.get("date", ""), reverse=True)
                return self._send(200, ev[:500])
            if p == "/api/mail/threads":
                th = mailwatch.threads()[:300]
                for g in th:
                    g["todo"] = intake.needs_processing(g)
                return self._send(200, th)
            if p == "/api/intake/status":
                return self._send(200, intake.status(q.get("key", "")))
            if p == "/api/settings":
                return self._send(200, public_settings())
            if p == "/api/ai/status":
                return self._send(200, ai.status(load_settings()))
            if p == "/api/cloud/status":
                st = cloud.status()
                for k in st:
                    st[k]["agreement_text"] = cloud.agreement_text(k)
                return self._send(200, {"providers": st, "phrase": cloud.PHRASE})
            if p == "/api/accounts/detect":
                em = q.get("email", "").strip()
                if not EMAIL.match(em):
                    return self._send(400, {"error": "not a valid e-mail address"})
                return self._send(200, detect_provider(em))
            if p == "/api/jobs":
                return self._send(200, JOBS)
            return self._send(404, {"error": "not found"})
        except Exception as e:
            log(traceback.format_exc())
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-Revigil-Token") != TOKEN:
            return self._send(403, {"error": "forbidden"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n < 1_000_000 else {}
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "bad json"})
        p = urlparse(self.path).path
        try:
            if p != "/api/agreement/accept" and not agreed():
                return self._send(409, {"error": "accept the reviewer agreement first"})
            return self._post(p, body)
        except Exception as e:
            log(traceback.format_exc())
            return self._send(500, {"error": str(e)[:400]})

    def _post(self, p, b):
        s = load_settings()
        if p == "/api/agreement/accept":
            if not b.get("accept"):
                return self._send(400, {"error": "the agreement was not accepted"})
            s["agreement"] = {"version": AGREEMENT_VERSION, "accepted_at": datetime.datetime.now().isoformat(timespec="seconds")}
            save_settings(s)
            log(f"reviewer agreement v{AGREEMENT_VERSION} accepted")
            return self._send(200, {"ok": True})
        if p == "/api/settings":
            for k, lo, hi in (("poll_minutes", 2, 1440), ("lookback_days", 1, 365)):
                if k in b and _int(b[k]) is not None:
                    s[k] = _int(b[k], lo=lo, hi=hi)
            if b.get("wos_mode") in ("ask", "auto"):
                s["wos_mode"] = b["wos_mode"]
            if "wos_from" in b:
                s["wos_from"] = str(b["wos_from"]).strip()
            if "notify_emails" in b:
                s["notify_emails"] = [x.strip() for x in b["notify_emails"] if EMAIL.match(str(x).strip())][:10]
            if "notify_on" in b:
                s["notify_on"] = [x for x in b["notify_on"] if x in mailwatch.LABELS]
            if "my_openalex_id" in b:
                s["my_openalex_id"] = re.sub(r"[^A-Za-z0-9]", "", str(b["my_openalex_id"]).rsplit("/", 1)[-1])
            if "workspace" in b:
                w = str(b["workspace"]).strip()
                if w and not Path(w).is_absolute():
                    return self._send(400, {"error": "give the full path of the workspace folder"})
                s["workspace"] = w
            if b.get("ai_backend") in ("local", "off"):
                s["ai_backend"] = b["ai_backend"]
            if "ai_model" in b:
                s["ai_model"] = str(b["ai_model"] or "")[:80]
            save_settings(s)
            return self._send(200, public_settings())
        if p == "/api/cloud/accept":
            try:
                return self._send(200, cloud.accept(str(b.get("provider")), b))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if p == "/api/cloud/model":
            if b.get("provider") not in cloud.PROVIDERS:
                return self._send(400, {"error": "unknown provider"})
            cloud.set_model(b["provider"], str(b.get("model") or ""))
            return self._send(200, cloud.status()[b["provider"]])
        if p == "/api/cloud/remove":
            if b.get("provider") in cloud.PROVIDERS:
                cloud.remove(b["provider"])
            return self._send(200, {"ok": True})
        if p == "/api/cloud/models":
            if b.get("provider") not in cloud.PROVIDERS:
                return self._send(400, {"error": "unknown provider"})
            try:
                return self._send(200, {"models": cloud.list_models(b["provider"])})
            except RuntimeError as e:
                return self._send(400, {"error": str(e)})
        if p == "/api/ai/install":
            started = _job("ai:install", lambda prog: ai.install_ollama(prog))
            return self._send(200, {"started": started})
        if p == "/api/ai/pull":
            tag = str(b.get("model") or ai.recommended())
            if not re.fullmatch(r"[A-Za-z0-9._:/-]{2,80}", tag):
                return self._send(400, {"error": "bad model name"})

            def pull(prog):
                ai.pull(tag, prog)
                st = load_settings()
                if not st.get("ai_model"):
                    st["ai_model"] = tag
                    save_settings(st)
            return self._send(200, {"started": _job("ai:pull", pull), "model": tag})
        if p == "/api/accounts/save":
            em = str(b.get("email", "")).strip()
            if not EMAIL.match(em):
                return self._send(400, {"error": "not a valid e-mail address"})
            ih, ip, sh, sp = guess_servers(em)
            existing = next((a for a in s["accounts"] if a["email"].lower() == em.lower()), None)
            acc = dict(existing) if existing else {"email": em, "enabled": True, "folder": "INBOX"}
            pw = b.get("password") or ""
            if not pw and not (existing and get_password(em)):
                return self._send(400, {"error": "enter the password (or app password) for this mailbox"})
            acc["imap_host"] = (b.get("imap_host") or acc.get("imap_host") or ih).strip()
            acc["imap_port"] = _int(b.get("imap_port") or acc.get("imap_port"), ip)
            acc["smtp_host"] = (b.get("smtp_host") or acc.get("smtp_host") or sh).strip()
            acc["smtp_port"] = _int(b.get("smtp_port") or acc.get("smtp_port"), sp)
            acc["folder"] = (b.get("folder") or acc.get("folder") or "INBOX").strip()
            if b.get("sent_folder"):
                acc["sent_folder"] = str(b["sent_folder"]).strip()
            if b.get("rescan"):  # look through the whole look-back window again
                acc["scanned_once"] = False
            if "enabled" in b:
                acc["enabled"] = bool(b["enabled"])
            # check access before anything is stored; a failed login saves nothing
            check = mailwatch.test_account(acc, pw or None)
            if not check["ok"] and not (b.get("force") and check["imap"]):
                return self._send(200, {"saved": False, **check})
            _stamp_test(acc, check)
            if pw:
                set_password(em, mailwatch.clean_password(acc, pw))
            if existing:
                existing.clear()
                existing.update(acc)
            else:
                s["accounts"].append(acc)
            if not s.get("wos_from"):
                s["wos_from"] = em
            save_settings(s)
            return self._send(200, {"saved": True, **check, "settings": public_settings()})
        if p == "/api/accounts/delete":
            em = str(b.get("email", "")).lower()
            s["accounts"] = [a for a in s["accounts"] if a["email"].lower() != em]
            if s.get("wos_from", "").lower() == em:
                s["wos_from"] = s["accounts"][0]["email"] if s["accounts"] else ""
            delete_password(em)
            save_settings(s)
            return self._send(200, public_settings())
        if p == "/api/accounts/test":
            acc = next((a for a in s["accounts"] if a["email"].lower() == str(b.get("email", "")).lower()), None)
            if not acc:
                return self._send(404, {"error": "unknown account"})
            check = mailwatch.test_account(acc)
            _stamp_test(acc, check)
            save_settings(s)
            return self._send(200, check)
        if p in ("/api/mail/poll", "/api/mail/rescan"):
            quiet = p.endswith("rescan")
            _job("mail", lambda prog: setattr(WATCHER, "last", mailwatch.poll_once(quiet=quiet)))
            return self._send(200, {"started": True})
        if p == "/api/mail/wos":
            return self._send(200, {"message": mailwatch.forward_to_wos(str(b.get("key")))})
        if p in ("/api/intake/open", "/api/intake/folder"):
            fn = {"open": intake.open_email, "folder": intake.make_folder}[p.rsplit("/", 1)[1]]
            try:
                r = fn(str(b.get("key", "")))
            except RuntimeError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, r if isinstance(r, dict) else {"message": r})
        if p == "/api/intake/process":
            agent = None
            if b.get("agent"):              # an AI app: that provider's agreement and this article's confirmation
                agent = str(b["agent"])
                st = intake.status(str(b.get("key", "")))
                art = store.load_article(store.article_dir(st["article"])) if st.get("article") else {"journal": st.get("journal")}
                err = self._agent_ok(agent, art or {}, b.get("confirm") or {})
                if err:
                    return self._send(400, {"error": err})
            try:
                r = intake.process(str(b.get("key", "")), agent=agent)
            except RuntimeError as e:
                return self._send(400, {"error": str(e)})
            if r.get("next") == "cloud":
                rd = store.round_dir(r["article"], r["round"])
                cloud.record_consent(rd, store.load_article(store.article_dir(r["article"])) or {}, f"{agent}-app",
                                     str((b.get("confirm") or {}).get("typed", "")))
            if r.get("next") == "local" and load_settings().get("ai_backend", "local") == "local":
                rd = store.round_dir(r["article"], r["round"])
                if rd and ai.status(load_settings())["model"]:
                    _job(f"{r['article']}:ai", lambda prog: aicheck.run(rd, progress=prog))
                    r["message"] += " The local AI reading has started."
            return self._send(200, r)
        if p == "/api/mail/update":
            mailwatch.update_events(b)
            return self._send(200, {"ok": True})
        m = re.fullmatch(r"/api/article/([A-Za-z0-9._-]+)/agent", p)
        if m:                               # open the article in an AI app (Claude Code, Codex, your command)
            aid, agent = m.group(1), str(b.get("provider") or "")
            d = store.article_dir(aid)
            rd = store.round_dir(aid, _int(b.get("round")))
            if not d or not rd:
                return self._send(404, {"error": "no such article"})
            art = store.load_article(d)
            err = self._agent_ok(agent, art, b.get("confirm") or {})
            if err:
                return self._send(400, {"error": err})
            try:
                r = intake.launch_agent(agent, aid, _int(b.get("round")) or art.get("current_round", 1), art.get("title"))
            except RuntimeError as e:
                return self._send(400, {"error": str(e)})
            cloud.record_consent(rd, art, f"{agent}-app", str((b.get("confirm") or {}).get("typed", "")))
            return self._send(200, r)
        m = re.fullmatch(r"/api/article/([A-Za-z0-9._-]+)/run", p)
        if m:
            aid, check = m.group(1), b.get("check")
            rd = store.round_dir(aid, _int(b.get("round")))
            if not rd or not (rd / "prepared").exists():
                return self._send(400, {"error": "prepare the manuscript files first (no prepared text)"})
            if check == "integrity":
                fn = lambda prog: integrity.run(rd, images=bool(b.get("images", True)))
            elif check == "references":
                fn = lambda prog: refcheck.run(rd, progress=prog)
            elif check == "authors":
                art = store.load_article(store.article_dir(aid))
                fn = lambda prog: authorcheck.run(art, rd)
            elif check == "ai":
                engine = str(b.get("engine") or "local")
                if engine == "local":
                    fn = lambda prog: aicheck.run(rd, progress=prog)
                else:
                    art = store.load_article(store.article_dir(aid))
                    err = self._cloud_ok(engine, art, b.get("confirm") or {})
                    if err:
                        return self._send(400, {"error": err})
                    consent = cloud.record_consent(rd, art, engine, str((b.get("confirm") or {}).get("typed", "")))
                    log(f"cloud AI: {engine} confirmed for {aid} (journal typed: {consent['typed']!r})")
                    fn = lambda prog: aicheck.run(rd, progress=prog, engine=engine, consent=consent)
            else:
                return self._send(400, {"error": "unknown check"})
            return self._send(200, {"started": _job(f"{aid}:{check}", fn)})
        m = re.fullmatch(r"/api/article/([A-Za-z0-9._-]+)/round", p)
        if m:
            fields = {k: b[k] for k in ("review_submitted", "wos_sent", "editor_decision") if k in b}
            ok = store.update_round(m.group(1), _int(b.get("round")), **fields)
            return self._send(200 if ok else 404, {"ok": ok})
        return self._send(404, {"error": "not found"})


def make_server(port: int = PORT):
    return ThreadingHTTPServer(("127.0.0.1", port), H)


def main(port: int = PORT, watch: bool = True):
    try:
        srv = make_server(port)
    except OSError:
        log(f"port {port} is busy: Revigil is probably running already")
        return 0
    if watch and not os.environ.get("REVIGIL_NO_WATCH"):   # the demo copy does not poll mail
        WATCHER.start()
    log(f"Revigil {__version__} on http://127.0.0.1:{port}  (workspace {WORKSPACE})")
    srv.serve_forever()
    return 0
