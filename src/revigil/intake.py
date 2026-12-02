"""From a manuscript in the Mail tab to a review in progress: open its e-mail, make its folder, process it.

Folder: articles/<id>/round-N/inbox/ is where the user drops the manuscript files (opened in the file manager).
Process: prepare.py moves them from inbox/ into manuscript/ and extracts text. Then, by default, the local
AI reading (aicheck.py) starts on this computer. Only when cloud AI is switched on in Settings AND the
reviewer confirms for this article that the journal allows it, Claude Code opens in a new console window.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import email
import email.policy
import webbrowser
from datetime import date
from pathlib import Path

from . import mailwatch, store
from .config import ARTICLES, CACHE, WORKSPACE, load_settings, log

TEMPLATE = Path(__file__).parent / "data" / "article_template.json"

STOP = {"a", "an", "and", "the", "of", "in", "on", "for", "to", "with", "by", "from", "at", "as", "via", "using",
        "its", "their", "into", "between", "based", "analysis", "study", "novel", "new",
        # mail words, when only the subject is known
        "invitation", "invited", "review", "reviewer", "reviewing", "manuscript", "request", "reminder", "revised",
        "revision", "submission", "submitted", "journal", "paper", "article", "please", "your", "you", "re", "fw", "fwd"}
TODO = ("invited",)          # plus "round N to review"


def thread(key: str) -> dict | None:
    return next((g for g in mailwatch.threads() if g["key"] == key), None)


def needs_processing(g: dict) -> bool:
    return not g.get("final") and (g["status"] in TODO or bool(re.fullmatch(r"round \d+ to review", g["status"])))


def _words(s: str, n: int, size: int | None = None) -> list:
    w = [x for x in re.findall(r"[a-z0-9]+", (s or "").lower()) if x not in STOP and len(x) > 2]
    return [x[:size] if size else x for x in w[:n]]


def new_id(g: dict) -> str:
    inv = next((r["invited"] for r in g["rounds"] if r.get("invited")), None) or date.today().isoformat()
    journal = "".join(_words(g.get("journal") or "", 3, 4)) or "unknown"
    jw = set(_words(g.get("journal") or "", 9))           # a subject often repeats the journal's name
    topic = "-".join([w for w in _words(g.get("title") or g.get("subject") or "", 9, 14) if w not in jw][:2]) or "manuscript"
    base = f"{inv[:7]}-{journal}-{topic}"
    aid, i = base, 2
    while (ARTICLES / aid).exists():
        aid, i = f"{base}-{i}", i + 1
    return aid


def _round_of(g: dict) -> dict:
    return g["rounds"][-1] if g["rounds"] else {"round": 1, "invited": None}


def _link(g: dict, aid: str) -> None:
    keys = {e["key"] for e in g["events"]}
    with mailwatch.EVENTS:
        ev = mailwatch.load_events()
        for e in ev:
            if e["key"] in keys:
                e["article"] = aid
        mailwatch.save_events(ev)


def make_folder(key: str) -> dict:
    """Register the manuscript (new article or new round of the linked one) and create round-N/inbox/."""
    g = thread(key)
    if not g:
        raise RuntimeError("manuscript not found in the mail list")
    cur = _round_of(g)
    rnd = cur["round"]
    aid = g.get("article") if g.get("article") and store.article_dir(g["article"]) else None
    created = False
    if not aid:
        aid = new_id(g)
        d = ARTICLES / aid
        tmpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        tmpl.update({"id": aid, "title": g.get("title") or "", "journal": g.get("journal") or "",
                     "manuscript_id": g.get("manuscript_id"), "status": "awaiting-manuscript", "current_round": rnd,
                     "notes": "Registered from Revigil (Mail tab)." + (f" Joined at journal round {rnd}." if rnd > 1 else "")})
        tmpl["rounds"] = [{**tmpl["rounds"][0], "round": rnd, "manuscript_version": None, "invite_accepted": cur.get("invited"),
                           "due_date": None, "folder": f"round-{rnd}", "reviewer_notes": f"round-{rnd}/reviewer-notes.md"}]
        d.mkdir(parents=True)
        tmpl["rounds"][0]["manuscript_version"] = None
        (d / "article.json").write_text(json.dumps(tmpl, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        created = True
    else:
        f = store.article_dir(aid) / "article.json"
        a = json.loads(f.read_text(encoding="utf-8"))
        if not any(r.get("round") == rnd for r in a.get("rounds", [])) and rnd > a.get("current_round", 1):
            a["rounds"].append({"round": rnd, "manuscript_version": None, "invite_accepted": cur.get("invited"), "due_date": None,
                                "folder": f"round-{rnd}", "manuscript_files": [], "reviewer_notes": f"round-{rnd}/reviewer-notes.md",
                                "review_file": None, "review_submitted": None, "recommendation": None, "editor_decision": None})
            a["current_round"], a["status"] = rnd, "revision-received"
            f.write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            created = True
    rdir = store.round_dir(aid, rnd)
    inbox = rdir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    if rnd > 1:
        (rdir / "response-to-reviewers").mkdir(exist_ok=True)
    _link(g, aid)
    open_path(inbox)
    return {"article": aid, "round": rnd, "created": created, "folder": str(inbox)}


def status(key: str) -> dict:
    g = thread(key)
    if not g:
        raise RuntimeError("manuscript not found in the mail list")
    rnd = _round_of(g)["round"]
    out = {"key": key, "title": g.get("title") or g.get("subject"), "journal": g.get("journal"), "status": g["status"],
           "round": rnd, "article": None, "inbox": [], "manuscript": [], "prepared": False, "review": False,
           "invitation": next((e["date"][:10] for e in reversed(g["events"]) if e["kind"] in ("invitation", "revision")), None),
           "subject": next((e["subject"] for e in reversed(g["events"]) if e["kind"] in ("invitation", "revision")),
                           g["events"][-1]["subject"] if g["events"] else "")}
    aid = g.get("article") if g.get("article") and store.article_dir(g["article"]) else None
    if aid:
        rdir = store.round_dir(aid, rnd)
        files = lambda p: sorted(x.name for x in p.iterdir() if x.is_file()) if p.exists() else []
        out.update(article=aid, folder=str(rdir / "inbox"), inbox=files(rdir / "inbox"), manuscript=files(rdir / "manuscript"),
                   prepared=bool(files(rdir / "prepared")), review=(rdir / "review.txt").exists())
    return out


def open_email(key: str) -> str:
    """Open the manuscript's latest invitation (or newest e-mail): Gmail in the browser, others as .eml."""
    g = thread(key)
    if not g:
        raise RuntimeError("manuscript not found in the mail list")
    keys = [e["key"] for e in g["events"] if e["kind"] in ("invitation", "revision")] or [e["key"] for e in g["events"]]
    ev = next((e for e in mailwatch.load_events() if e["key"] == keys[-1]), None)
    settings = load_settings()
    acc = next((a for a in settings["accounts"] if a["email"].lower() == (ev or {}).get("account", "").lower()), None)
    if not ev or not acc:
        raise RuntimeError("the mailbox for this e-mail is no longer configured")
    raw = mailwatch.fetch_raw(acc, ev["folder"], ev["uid"])
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    mid = str(msg.get("Message-ID", "")).strip().strip("<>")
    if "gmail.com" in acc.get("imap_host", "") and mid:
        from urllib.parse import quote
        webbrowser.open(f"https://mail.google.com/mail/?authuser={quote(acc['email'])}#search/rfc822msgid%3A{quote(mid, safe='')}")
        return "Opened in Gmail."
    f = CACHE / "open.eml"
    f.write_bytes(raw)
    open_path(f)
    return "Opened in your e-mail program."


def open_path(p: Path) -> None:
    """Open a folder or file with the system's default program."""
    if sys.platform == "win32":
        os.startfile(str(p))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])


def process(key: str, agent: str | None = None) -> dict:
    """Prepare the files dropped in inbox/, then start the local AI reading, or (only if allowed) an AI app.

    agent: a provider whose app (Claude Code, Codex, your own command) should open the article; the server has
    checked that provider's agreement and this article's confirmation (journal name typed) before passing it."""
    from .prepare import prepare
    st = status(key)
    if not st["article"]:
        raise RuntimeError("create the folder first (step 2)")
    if not st["inbox"] and not st["manuscript"]:
        raise RuntimeError("the folder is empty: copy the manuscript files into it first")
    aid, rnd = st["article"], st["round"]
    if st["inbox"]:
        try:
            report = prepare(aid, rnd, store.round_dir(aid, rnd) / "inbox", out=lambda *_: None)
        except Exception as e:
            log(f"prepare {aid} round {rnd} failed: {e}")
            raise RuntimeError(f"preparing the files failed: {e}")
        log(f"prepare {aid} round {rnd}:\n{report[-2000:]}")
    if not agent:
        return {"article": aid, "round": rnd, "next": "local",
                "message": f"Files prepared. Open {aid} under Articles to run the checks and the local AI reading."}
    r = launch_agent(agent, aid, rnd, st.get("title"))
    r["message"] = "Files prepared. " + r["message"]
    return r


def review_prompt(aid: str, rnd: int, title: str | None) -> str:
    """What the AI app is asked to do: agent-neutral, using the workspace's reviewer instructions when they exist."""
    title = re.sub(r'["%^&|<>!\r\n]', "'", title or aid)        # safe inside a console command
    skills = WORKSPACE / ".claude" / "skills"
    guide = (" Follow the reviewer instructions in .claude/skills/peer-review/SKILL.md, and use "
             ".claude/skills/article-intake/SKILL.md to fill in article.json from the manuscript first."
             if (skills / "peer-review" / "SKILL.md").exists() else
             " Write a constructive peer review in three sections (Writing, Results, Discussion) as short numbered points, "
             "and save it as review.txt in the round folder.")
    return (f"Review article '{title}' ({aid}), round {rnd}. Its files are in articles/{aid}/round-{rnd}/: the manuscript "
            f"in manuscript/, the extracted text in prepared/, and Revigil's checks (statistics, references, authors, AI "
            f"reading) in checks/ as JSON.{guide}"
            + (" Check the earlier round's points against the authors' response in response-to-reviewers/." if rnd > 1 else ""))


def launch_agent(provider: str, aid: str, rnd: int, title: str | None = None) -> dict:
    """Open the provider's AI app (Claude Code, Codex, or the reviewer's own command) on this article.

    Only called after the server checked the provider agreement and this article's confirmation (AGREEMENT.md)."""
    from . import cloud
    settings = load_settings()
    exe = cloud.find_agent(provider, settings)
    st = cloud.status(settings)[provider]
    name = st["agent"]["name"] if provider != "other" else (st["agent"]["command"] or "your AI tool")
    if not exe:
        raise RuntimeError(f"{name} was not found on this computer: see Settings → Cloud AI for how to install it")
    extra = (st["agent"]["command"].split()[1:] if provider == "other" else [])
    prompt = review_prompt(aid, rnd, title)
    if sys.platform != "win32":
        import shlex
        cmd = " ".join(shlex.quote(x) for x in [exe, *extra, prompt])
        return {"article": aid, "round": rnd, "next": "cloud", "command": cmd,
                "message": f"Open a terminal in {WORKSPACE} and run:\n{cmd}"}
    clean = lambda s: re.sub(r'["%^&|<>!\r\n]', "", s)
    # a small launcher: window title + the article on top, then the app (values come in through the environment)
    bat = CACHE / "review-launch.cmd"
    bat.write_text("\r\n".join(["@echo off", "title Revigil review: %RV_TITLE%", "echo.", "echo   Article: %RV_TITLE%",
                                "echo   Folder:  %RV_ID%, round %RV_ROUND%", "echo   AI app:  %RV_NAME%", "echo.",
                                '"%RV_EXE%" %RV_ARGS% "%RV_PROMPT%"', ""]), encoding="utf-8")
    env = {**os.environ, "RV_TITLE": clean(title or aid)[:200], "RV_ID": aid, "RV_ROUND": str(rnd), "RV_EXE": exe,
           "RV_NAME": clean(name), "RV_ARGS": " ".join(clean(x) for x in extra), "RV_PROMPT": prompt}
    subprocess.Popen(["cmd.exe", "/k", str(bat)], cwd=WORKSPACE, env=env, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    log(f"cloud AI: {name} opened for {aid} round {rnd} after the reviewer's confirmation")
    return {"article": aid, "round": rnd, "next": "cloud",
            "message": f"{name} opened in a new window for {aid} (you confirmed the journal allows it)."}
