"""Watch the reviewer's mailboxes for review e-mails and forward review receipts to Web of Science.

Web of Science Reviewer Recognition (formerly Publons) adds a review to your profile when you
forward the journal's "thank you for your review" e-mail to reviews@webofscience.com, from an
e-mail address that is on your WoS profile. Revigil forwards it inline, the way a mail program's
Forward button does: forwards that carried the message as an attached .eml were escalated by WoS.

Only message headers and the first part of the body are read (BODY.PEEK: nothing is marked read).
"""
import email
import email.policy
import imaplib
import json
import quopri
import re
import smtplib
import ssl
import threading
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from html import escape, unescape

from . import store
from .config import (EVENTS_FILE, WOS_ADDRESS, get_password, load_settings, log, save_settings, toast)

RULES = [  # (kind, pattern on subject + start of body), first match wins
    ("cancelled", r"(am|are) (respectfully )?cancell?ing (the|this|your|our) (review )?(invitation|request|assignment)"),
    ("declined", r"you (have )?declined|declined (our|the|this|your) (invitation|request)|declined to review"
                 r"|decline (has been )?(recorded|received|confirmed)"),
    ("receipt", r"thank(s| you) for reviewing|thank(s| you) for (your|submitting (your|the)|completing (your|the)) review"
                r"|review (has been |was )?(received|submitted|completed)|reviewer (receipt|certificate)"
                r"|acknowledg\w* (of |receipt of )?(your )?review|your review (of|for) .{0,80}(received|submitted)"),
    ("invitation", r"invitation to review|review invitation|invit\w+ (you )?(to )?(act as|be) (a )?reviewer"
                   r"|request to review|reviewer invitation|invited to review|would you (be willing to|review)"),
    ("reminder", r"reminder.{0,40}review|review.{0,40}(overdue|reminder|due)"),
    ("decision", r"decision (on|for|letter)|final decision|editor'?s decision|manuscript .{0,40}(accepted|rejected)"),
    ("revision", r"revised (manuscript|version|submission)|revision .{0,30}(submitted|available)"),
]
MS_ID = re.compile(r"\b([A-Z]{2,10}(?:-[A-Z])?-\d{2,4}-\d{3,6}(?:[.-]?R\d+)?)\b|\b([A-Z]{2,}[A-Z0-9]*-\d{5,}(?:[.-]?R\d+)?)\b")
REVIEW_HINT = re.compile(r"review|manuscript|referee|reviewer", re.I)

# EVENTS: held around every load -> change -> save of the events, so a poll and a click in the dashboard
# cannot overwrite each other. POLL: one mailbox poll at a time (the timer and "Check now").
EVENTS = threading.RLock()
_events_lock = EVENTS
POLL = threading.Lock()


def load_events() -> list:
    try:
        return json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def save_events(ev: list) -> None:
    with _events_lock:
        tmp = EVENTS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(ev[-2000:], indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(EVENTS_FILE)


DECLINED = (r"you (have )?declined|declined (our|the|this|your) (invitation|request)|declined to review"
            r"|reviewer declined|declin(e|ed) to review|review (invitation|request) declined|decline (has been )?(recorded|received|confirmed)"
            r"|thank(s| you) for (letting us know|your (prompt )?(reply|response)).{0,200}(unable|not able|cannot|declin)")
SUBJECT_RULES = [  # checked on the subject alone first: it is far more reliable than the body
    ("cancelled", r"review\w* (invit\w+|request|assignment)[ :-]{0,4}(is |was |has been )?cancel|cancel\w*[ :].{0,25}review\w* (invit\w+|request|assignment)"
                  r"|invitation to (re-?)?review .{0,40}cancel"),
    ("declined", DECLINED),
    ("revision", r"new author comments in the review forum|re-?review|revised (manuscript|version|submission)|updated manuscript|revision (of|for|submitted|available)"),
    ("reminder", r"reminder|overdue|due (today|soon|date)|action (required|needed)|chas(e|ing)|authors have replied to you"
                 r"|please (finali[sz]e your review|respond to the authors)|submit your report soon"),
    ("receipt", r"thank(s| you) for the review of|thank(s| you) for (submitting|finali[sz]ing) your (independent )?review|thank(s| you) for (your )?review|review (has been |was )?(received|submitted|completed)|reviewer (receipt|certificate)"),
    ("invitation", r"invitation to review|review invitation|invit\w+ (you )?(to )?(act as|be) (a )?reviewer|request to review|invited to review"),
    ("decision", r"decision|acceptance of|accepted|rejected|manuscript you reviewed"),
]
TAIL_ID = re.compile(r"\s-\s(\d{6,9})\s*$")
PAREN_ID = re.compile(r"\(ID:?\s*(\d{6,9})\)", re.I)
LABELLED_ID = re.compile(r"(?i)(?:manuscript|submission|reference|ms\.?)\s*(?:id|number|no\.?|#)\s*[:#]?\s*"
                         r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Z0-9][A-Za-z0-9._-]{3,40}[0-9](?:[.-]R\d+)?)")
TITLE_PATS = [re.compile(p, re.I) for p in (
    r'review the manuscript ["\u201c](.{15,300}?)["\u201d]',
    r'review (?:on|of|for) ["\u201c](.{15,300}?)(?:["\u201d]|\.\.\.|$)',
    r'(?:titled|entitled)\s*:?\s*["\u201c](.{15,300}?)["\u201d]',
    r'(?:^|\n|\s)(?:manuscript )?title\s*:\s*(.{15,300}?)\s*(?:\n|$)',
    r'review invitation\s*:\s*(.{15,300}?)(?:\.\.\.|$)',
)]


def find_title(subject: str, body: str):
    for src in (subject, body[:6000]):
        for pat in TITLE_PATS:
            m = pat.search(src)
            if m:
                return re.sub(r"\s+", " ", m.group(1)).strip(" .")[:300]
    return None


def find_id(subject: str, body: str):
    m = MS_ID.search(subject)
    if m:
        return m.group(1) or m.group(2)
    m = LABELLED_ID.search(subject) or PAREN_ID.search(subject) or TAIL_ID.search(subject) or LABELLED_ID.search(body[:8000])
    return m.group(1) if m else None


def title_key(title) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())[:45]


NOT_REVIEW = re.compile(r"(?i)invitation to submit|call for (papers|submissions)|special issue|submit your (manuscript|paper|work)"
                        r"|publish (with|in) us|newsletter|webinar|your review: next steps and certificate|reviewer recognition|thank(s| you) for agreeing to review|review for .{3,80} - next steps|^\s*automatic reply")


def journal_of(subject: str, sender: str = ""):
    """'Example Journal: Thank you...' / '... for Example Journal from Dr X' / 'Example Journal <...>'."""
    s = re.sub(r"(?i)^\s*((re|fw|fwd)\s*:\s*)+", "", subject or "")
    m = re.search(r"(?i)\bfor (?:the )?([A-Z][\w&,' -]{2,60}?) from Dr\b", s) or re.match(r"([A-Z][\w&,' -]{2,60}?):\s", s)
    if m and not re.search(r"(?i)reminder|action|review|invitation|re$", m.group(1)):
        return m.group(1).strip()
    m = re.match(r'\s*"?([^"<@]{3,60}?)"?\s*<', sender or "")
    if m and not re.search(r"(?i)no.?reply|editorial office|peer review", m.group(1)):
        return m.group(1).strip()
    return None


WOS_REPLY = ("wos_reply", "wos_added")      # "wos_added" is the older name; it only ever meant "a reply came"
WOS_ABOUT = re.compile(r'(?is)in response to your message.{0,40}?subject:\s*"?\s*(.{5,300}?)"?\s*received at:')


def wos_state(subject: str):
    """'Processing review' is only an acknowledgement; 'Review added / verified' is the confirmation."""
    s = (subject or "").lower()
    if not s.startswith("reviews@webofscience"):
        return None
    return ("invalid" if "invalid" in s else "escalated" if "escalated" in s
            else "added" if re.search(r"review (added|verified)", s) else "processing" if "processing" in s else None)


def classify(subject: str, body: str, sender: str = ""):
    text = f"{subject}\n{body[:3000]}".lower()
    if not REVIEW_HINT.search(text) or NOT_REVIEW.search(subject):
        return None
    if not (re.search(r"webofscience|publons|clarivate", sender, re.I)):
        for kind, pat in SUBJECT_RULES:
            if re.search(pat, subject, re.I):
                return kind
    # Web of Science answering one of your forwards (what it says: see wos_state)
    if re.search(r"webofscience|publons|clarivate", sender, re.I):
        return "wos_reply" if wos_state(subject) else None
    for kind, pat in RULES:
        if re.search(pat, text, re.I):
            return kind
    return None


# ---- decisions and one row per manuscript ----
DECISIONS = [  # first match wins; "reject" first because rejections often contain "accept"
    ("reject", r"\breject(ed|ion)?\b|unable to (accept|publish|consider)|cannot (accept|publish)|not (be )?(suitable|accepted|acceptable) for publication|declined? (for publication|to publish)"),
    ("accept", r"accepted for publication|accept(ed)? (it )?(in its current form|as is)|(has|have) been accepted|\bacceptance\b|decision.{0,20}\baccept\b"),
    ("revise", r"\brevis(e|ion|ions)\b|\bmajor\b|\bminor\b|resubmi"),
]
FINAL = ("accept", "reject")


def decision_type(subject: str, body: str = ""):
    text = f"{subject}\n{body[:3000]}".lower()
    for k, pat in DECISIONS:
        if re.search(pat, text):
            return k
    return None


def _norm(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def split_id(ms):
    """'ABC-D-26-00123R1' -> ('ABC-D-26-00123', 2): the base ID and the review round (R1 = round 2)."""
    if not ms:
        return None, None
    m = re.search(r"[.-]?R(\d{1,2})$", ms)
    return (ms[:m.start()], int(m.group(1)) + 1) if m else (ms, None)


_NOISE = re.compile(r"(?i)^\s*((re|fw|fwd|aw|wg)\s*:\s*|\[[^\]]*\]\s*)+")
_WORDS = re.compile(r"(?i)\b(invitation|invited|request|reminder|overdue|final|second|third|first|\d+(st|nd|rd|th)|thank(s| you)|"
                    r"for|your|to|review(ing|er)?|of|on|the|decision|revised|revision|manuscript|submission|version|"
                    r"letter|act|as|a|an|be|please|due|is|has|been|received|completed|submitted)\b")


def _title_key(subject: str) -> str:
    s = _NOISE.sub("", subject or "")
    s = MS_ID.sub("", s)
    s = _WORDS.sub(" ", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())[:50]


def threads(events=None) -> list:
    """Group the e-mails by manuscript: invitation, reminders, a review per round, decisions, WoS state.

    E-mails are linked when they share a manuscript ID or a title (receipts often carry only the title)."""
    events = load_events() if events is None else events
    evs = sorted([e for e in events if not e.get("hidden")], key=lambda x: x.get("date") or "")
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def tags(e):
        base, _ = split_id(e.get("manuscript_id"))
        out = ["e:" + e["key"]]
        if base:
            out.append("id:" + _norm(base))
        tk = title_key(e.get("title"))
        if len(tk) >= 20:
            out.append("t:" + tk)
        if e.get("article"):
            # receipts often carry only the title while the invitation carries only the ID;
            # both get linked to the same article folder, so that joins them
            out.append("a:" + e["article"])
        if not base and e.get("subject"):
            # no ID: the same message sent to two of your addresses is one e-mail
            out.append("m:" + "|".join((e.get("date") or "", e.get("from") or "", e["subject"])))
        return out

    for e in evs:
        ts = tags(e)
        for x in ts[1:]:
            parent[find(x)] = find(ts[0])
    groups = {}
    for e in evs:
        root = find("e:" + e["key"])
        g = groups.setdefault(root, {"key": None, "manuscript_id": None, "title": None, "subject": "", "from": "",
                                     "account": e.get("account"), "article": None, "rounds": {}, "decisions": [],
                                     "events": [], "wos_sent": None})
        base, rnd = split_id(e.get("manuscript_id"))
        if base and not g["manuscript_id"]:
            g["manuscript_id"] = base
        if e.get("title") and (not g["title"] or len(e["title"]) > len(g["title"])):
            g["title"] = e["title"]
        g["events"].append(e)
        g["article"] = e.get("article") or g["article"]
        if e["kind"] in ("invitation", "revision") or not g["subject"]:
            g["subject"], g["from"] = e.get("subject", ""), e.get("from", "")
        kind = e["kind"]
        copy_of = (kind, e.get("subject"), e.get("from"), e.get("date"))
        if g.setdefault("_seen", {}).setdefault(copy_of, e.get("account")) != e.get("account"):
            continue                    # the same message in another of your mailboxes
        last = max(g["rounds"]) if g["rounds"] else None
        if rnd is None:
            if kind == "revision":
                # a revised version opens the next round, unless this round is itself a revision still waiting
                rnd = 2 if not last else (last + 1 if g["rounds"][last]["submitted"] or last == 1 else last)
                lr = g["rounds"].get(last) if last else None
                if lr and not lr["invited"] and not lr["submitted"] and lr.get("invite_reminders_only"):
                    del g["rounds"][last]          # those were reminders of this (re-)invitation
                    g["rounds"][rnd] = {**lr, "round": rnd}
            else:
                rnd = last or 1
        r = g["rounds"].setdefault(rnd, {"round": rnd, "invited": None, "reminders": [], "submitted": None, "receipt": None, "declined": None, "cancelled": None})
        g["journal"] = g.get("journal") or e.get("journal")
        day = (e.get("date") or "")[:10]
        if kind == "decision":
            g["decision_key"] = e["key"]
            if e.get("wos") == "sent":          # the decision e-mail itself was forwarded
                g["wos_sent"] = (e.get("wos_sent") or day)[:10]
        if kind in ("invitation", "revision"):
            r["cancelled"] = None       # invited again after a cancellation
        if kind in ("invitation", "revision") and r["invited"] == day:
            continue                    # the same notice sent twice that day
        if kind in ("invitation", "revision") and r["invited"] and not r["submitted"]:
            kind = "reminder"           # the journal sent the same invitation again
        if kind in ("invitation", "revision"):
            r["invited"] = day
        elif kind == "reminder":
            r["reminders"].append(day)
            inv = bool(re.search(r"(?i)invitation", e.get("subject", "")))
            r["invite_reminders_only"] = r.get("invite_reminders_only", True) and inv and not r["invited"]
        elif kind == "receipt":
            r["submitted"], r["receipt"] = day, e["key"]
            if e.get("wos") == "sent":
                g["wos_sent"] = (e.get("wos_sent") or day)[:10]
            if e.get("wos") == "skipped":
                g["skipped"] = True
        elif kind == "decision":
            g["decisions"].append({"date": day, "type": e.get("decision") or decision_type(e.get("subject", "")), "round": rnd})
        elif kind == "wos_forwarded" or kind in WOS_REPLY:
            g["wos_sent"] = g["wos_sent"] or day
        elif kind == "declined":
            r["declined"] = day
        elif kind == "cancelled":
            r["cancelled"] = day
        if e.get("declined"):               # marked by hand: "I declined"
            r["declined"] = r.get("declined") or e["declined"][:10]
    def _open(g):
        rs = [g["rounds"][k] for k in sorted(g["rounds"])]
        return rs and not rs[-1]["submitted"] and not rs[-1].get("declined") and not rs[-1].get("cancelled") and not g["decisions"]
    for root, g in list(groups.items()):
        rcpt = [e for e in g["events"] if e["kind"] in ("receipt", "declined")]
        if len(g["events"]) != 1 or not rcpt or g["manuscript_id"] or not g.get("journal"):
            continue
        cands = [(k, x) for k, x in groups.items() if x is not g and x.get("journal") == g["journal"] and _open(x)
                 and min(e.get("date", "") for e in x["events"]) <= rcpt[0].get("date", "")
                 # still being reminded or re-invited after this receipt: it is another manuscript
                 and not any(e["kind"] in ("reminder", "invitation", "revision") and (e.get("date") or "")[:10] > rcpt[0]["date"][:10]
                             for e in x["events"])]
        if len(cands) == 1:
            k, x = cands[0]
            r = x["rounds"][max(x["rounds"])]
            if rcpt[0]["kind"] == "declined":
                r["declined"] = rcpt[0]["date"][:10]
            else:
                r["submitted"], r["receipt"] = rcpt[0]["date"][:10], rcpt[0]["key"]
            if rcpt[0].get("wos") == "sent":
                x["wos_sent"] = (rcpt[0].get("wos_sent") or rcpt[0]["date"])[:10]
            x["events"].append(rcpt[0])
            x["title"] = x["title"] or g["title"]
            x["article"] = x["article"] or g["article"]
            del groups[root]
    # a forward found in Sent ("Fwd: <original subject>") settles the manuscript it came from
    subj = lambda s: re.sub(r"[^a-z0-9]", "", _NOISE.sub("", s or "").lower())
    for root, g in list(groups.items()):
        fw = [e for e in g["events"] if e["kind"] == "wos_forwarded"]
        if len(g["events"]) != len(fw) or not fw:
            continue
        for e in fw:
            s = subj(e.get("subject"))
            hit = next((x for k, x in groups.items() if x is not g and s and any(
                len(subj(y.get("subject"))) >= 15 and subj(y.get("subject")) in s for y in x["events"])), None)
            if hit:
                hit["wos_sent"] = hit["wos_sent"] or (e.get("date") or "")[:10]
                hit["events"].append(e)
                g["events"].remove(e)
        if not g["events"]:
            del groups[root]
    # Web of Science's reply names no manuscript: pair each reply with the latest unanswered forward
    # before it, comparing real instants (Sent dates carry your offset, replies +00:00, receipts may be naive local time).
    def _utc(s):
        try:
            d = datetime.fromisoformat(s)
        except (TypeError, ValueError):
            return None
        return (d if d.tzinfo else d.astimezone()).astimezone(timezone.utc)
    sends = []
    for x in groups.values():
        for e in x["events"]:
            if e["kind"] == "wos_forwarded" or (e["kind"] in ("receipt", "decision") and e.get("wos_sent")):
                t = _utc(e["date"] if e["kind"] == "wos_forwarded" else e["wos_sent"])
                if t:
                    sends.append([t, x, False, subj(e.get("subject"))])
    sends.sort(key=lambda s: s[0])
    for root, g in list(groups.items()):
        replies = [e for e in g["events"] if e["kind"] in WOS_REPLY]
        if len(replies) != len(g["events"]):
            continue
        for e in sorted(replies, key=lambda e: _utc(e["date"]) or datetime.min.replace(tzinfo=timezone.utc)):
            t = _utc(e["date"])
            prev = [s for s in sends if t and s[0] <= t and s[1] is not g]
            about = subj(e.get("about"))
            if about:                       # the reply quotes the subject of the forward it answers
                pick = next((s for s in reversed(prev) if s[3] and (s[3].startswith(about[:60]) or about.startswith(s[3][:60]))), None)
                if not pick:                # about a forward that is not in this list
                    g["events"].remove(e)
                    continue
            else:
                pick = next((s for s in reversed(prev) if not s[2]), prev[-1] if prev else None)
            if pick:
                pick[2] = True
                pick[1]["events"].append(e)
                pick[1]["wos_sent"] = pick[1]["wos_sent"] or e["date"][:10]
                g["events"].remove(e)
        if not g["events"]:
            del groups[root]
    for g in groups.values():
        got = sorted((e for e in g["events"] if e["kind"] in WOS_REPLY and wos_state(e.get("subject"))), key=lambda e: e["date"])
        g["wos_state"] = wos_state(got[-1]["subject"]) if got else None
        g["wos_replied"] = got[-1]["date"][:10] if got else None
    for root, g in groups.items():
        g["key"] = ("id:" + _norm(g["manuscript_id"])) if g["manuscript_id"] else ("t:" + title_key(g["title"]) if g["title"] else root)
    out = []
    for g in groups.values():
        rounds = [{k: v for k, v in g["rounds"][n].items() if k != "invite_reminders_only"} for n in sorted(g["rounds"])]
        receipts = [r for r in rounds if r["receipt"]]
        last_dec = g["decisions"][-1] if g["decisions"] else None
        final = bool(last_dec and last_dec["type"] in FINAL)
        g["last_receipt"] = receipts[-1]["receipt"] if receipts else (g.get("decision_key") if final else None)
        if g["wos_sent"]:
            g["wos"] = "sent"
        elif g.get("skipped"):
            g["wos"] = "skipped"
        elif final and g["last_receipt"]:
            g["wos"] = "ready"
        elif receipts:
            g["wos"] = "waiting"          # review sent; waiting for the final decision
        else:
            g["wos"] = None
        cur = rounds[-1] if rounds else {}
        if final:
            g["status"] = {"accept": "accepted", "reject": "rejected"}[last_dec["type"]]
        elif last_dec and cur.get("submitted") and last_dec["date"] >= cur["submitted"]:
            g["status"] = f"decision: {last_dec['type'] or 'sent'}"
        elif cur.get("submitted"):
            g["status"] = f"review {cur['round']} sent"
        elif cur.get("declined"):
            g["status"] = "declined"
        elif cur.get("cancelled"):
            g["status"] = "cancelled" if cur["round"] == 1 else f"round {cur['round']} cancelled"
        elif cur.get("invited"):
            g["status"] = "invited" if cur["round"] == 1 else f"round {cur['round']} to review"
        else:
            g["status"] = "seen"
        g.pop("_seen", None)
        # nothing left to do or to send to Web of Science: the page folds this row away
        g["closed"] = g["status"].endswith("cancelled") and not receipts and not g["decisions"]
        g["rounds"] = rounds
        g["final"] = final
        g["last"] = max((e.get("date") or "") for e in g["events"])
        g["events"] = [{k: e.get(k) for k in ("key", "kind", "date", "subject", "from", "decision", "wos", "manuscript_id", "declined")} for e in g["events"]]
        out.append(g)
    return sorted(out, key=lambda g: g["last"], reverse=True)


def _body_text(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html")) if hasattr(msg, "get_body") else None
    if part is None:
        return ""
    try:
        txt = part.get_content()
    except Exception:
        return ""
    if part.get_content_type() == "text/html":
        txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt)


def _imap(acc: dict, pw: str | None = None):
    pw = pw or get_password(acc["email"])
    if not pw:
        raise RuntimeError("no password saved for this account")
    M = imaplib.IMAP4_SSL(acc["imap_host"], int(acc.get("imap_port", 993)), ssl_context=ssl.create_default_context(),
                          timeout=40)
    M.login(acc["email"], pw)
    return M


def explain_login_error(acc: dict, stage: str, err: Exception) -> str:
    """Turn an IMAP/SMTP failure into a sentence the user can act on."""
    raw = str(err)
    if isinstance(err, smtplib.SMTPResponseException):
        raw = f"{err.smtp_code} {err.smtp_error.decode('utf-8', 'replace') if isinstance(err.smtp_error, bytes) else err.smtp_error}"
    raw = raw.strip()
    if raw.startswith(("b'", 'b"')) and raw[-1:] in ("'", '"'):
        raw = raw[2:-1]
    low = raw.lower()
    host = acc.get("imap_host" if stage == "IMAP" else "smtp_host", "")
    log(f"access check {acc.get('email')} {stage} {host}: {type(err).__name__}: {raw[:300]}")
    said = f' (server said: "{raw[:160]}")'
    if "application-specific password" in low:
        return (f"{stage}: Google needs an app password here, not your normal Google password. Make one at "
                "myaccount.google.com/apppasswords (2-Step Verification must be on) and paste the 16 letters." + said)
    if "gmail" in host and ("invalid credentials" in low or "username and password not accepted" in low
                            or "authenticationfailed" in low or "535" in low):
        return (f"{stage}: Google rejected this address/password pair. Your normal Google password never works here: "
                "use an app password from myaccount.google.com/apppasswords. If you already did, check the "
                "address is exactly the account the app password was made in, or make a new app password "
                "(an old one stops working when you change your Google password)." + said)
    if "office365" in host or "outlook" in host:
        if "basicauth" in low or "authenticate failed" in low or "535" in low or "authenticationfailed" in low:
            return (f"{stage}: Microsoft 365 refused the login. Your organisation probably blocks password (basic) "
                    "sign-in for IMAP/SMTP; ask IT to allow it, or forward this mailbox to a Gmail account and add that one.")
    if "authenticationfailed" in low or "invalid credentials" in low or "535" in low or "login failed" in low             or "authentication failed" in low:
        return f"{stage}: the server rejected the e-mail address or password." + said
    if isinstance(err, (TimeoutError, OSError)) and not isinstance(err, (imaplib.IMAP4.error, smtplib.SMTPException)):
        return f"{stage}: could not reach {host} ({raw[:120] or type(err).__name__}). Check the server name and port."
    return f"{stage}: {raw[:300] or type(err).__name__}"


def clean_password(acc: dict, pw: str | None) -> str | None:
    """Google shows app passwords as 'abcd efgh ijkl mnop'; the spaces are not part of it."""
    if pw is None:
        return None
    pw = pw.strip()
    if "gmail" in acc.get("imap_host", "") and re.fullmatch(r"(?:[A-Za-z]{4}\s+){3}[A-Za-z]{4}", pw):
        pw = re.sub(r"\s+", "", pw)
    return pw


def test_account(acc: dict, pw: str | None = None) -> dict:
    """Log in to IMAP and SMTP. Read-only: nothing is sent, nothing is changed.

    Returns {ok, imap, smtp, message}."""
    pw = clean_password(acc, pw)
    res = {"ok": False, "imap": False, "smtp": False}
    try:
        M = _imap(acc, pw)
        try:
            folder = acc.get("folder", "INBOX")
            typ, data = M.select(f'"{folder}"' if " " in folder else folder, readonly=True)
            if typ != "OK":
                res["message"] = f"IMAP login works, but the folder '{folder}' was not found."
                return res
            n = data[0].decode() if data and data[0] else "?"
        finally:
            try:
                M.logout()
            except Exception:
                pass
        res["imap"] = True
    except Exception as e:
        res["message"] = explain_login_error(acc, "IMAP", e)
        return res
    try:
        _smtp(acc, pw).quit()
        res["smtp"] = True
    except Exception as e:
        res["message"] = (f"Reading mail works ({n} messages), but sending does not, so Web of Science forwards "
                          f"and alert copies will fail. " + explain_login_error(acc, "SMTP", e))
        return res
    res["ok"] = True
    res["message"] = f"Access confirmed: IMAP and SMTP login work ({n} messages in {acc.get('folder', 'INBOX')})."
    return res


def _sent_folder(M):
    """Name of the Sent folder (the \\Sent flag, else a common name)."""
    typ, data = M.list()
    names = []
    for raw in data or []:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        m = re.match(r'\((?P<flags>[^)]*)\) "?[^"]*"? (?P<name>.+)$', line)
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        if "\\sent" in m.group("flags").lower():
            return name
        names.append(name)
    for cand in ("[Gmail]/Sent Mail", "Sent Items", "Sent", "INBOX.Sent", "Sent Messages"):
        if cand in names:
            return cand
    return None


def _scan_folder(M, acc, folder, criteria, seen, sent=False):
    found = []
    typ, _ = M.select(f'"{folder}"' if " " in folder else folder, readonly=True)
    if typ != "OK":
        return found
    typ, data = M.uid("search", None, criteria)
    uids = data[0].split() if typ == "OK" and data and data[0] else []
    for uid in uids[-3000:]:
        key = f"{acc['email']}|{folder}|{uid.decode()}"
        if key in seen:
            continue
        seen.add(key)
        typ, d = M.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)] BODY.PEEK[TEXT]<0.6000>)")
        parts = [x for x in (d or []) if isinstance(x, tuple)]
        if typ != "OK" or not parts:
            continue
        # servers return the parts in any order (Gmail sends TEXT first): pick each by its label
        raw_h = next((x[1] for x in parts if b"HEADER" in x[0].upper()), b"") or b""
        raw_b = next((x[1] for x in parts if b"TEXT" in x[0].upper() and b"HEADER" not in x[0].upper()), b"") or b""
        h = email.message_from_bytes(raw_h, policy=email.policy.default)
        subject = str(h.get("Subject", ""))
        if re.search(rb"=\r?\n|=[0-9A-F]{2}", raw_b):
            try:
                raw_b = quopri.decodestring(raw_b)
            except Exception:
                pass
        body = re.sub(r"&nbsp;", " ", re.sub(r"<[^>]+>", " ", raw_b.decode("utf-8", "replace")))
        body = re.sub(r"[ \t]+", " ", body).replace("&quot;", '"')
        if sent:
            if WOS_ADDRESS not in str(h.get("To", "")).lower():
                continue
            kind = "wos_forwarded"
        else:
            kind = classify(subject, body, str(h.get("From", "")))
        if not kind:
            continue
        ms_id = find_id(subject, body)
        ms_title = find_title(subject, body)
        try:
            when = parsedate_to_datetime(str(h.get("Date"))).isoformat(timespec="minutes")
        except Exception:
            when = datetime.now().isoformat(timespec="minutes")
        found.append({
            "key": key, "kind": kind, "account": acc["email"], "folder": folder, "uid": uid.decode(),
            "subject": subject[:300], "from": str(h.get("From" if not sent else "To", ""))[:200], "date": when,
            "manuscript_id": ms_id, "title": ms_title, "journal": journal_of(subject, str(h.get("From", ""))),
            "article": (store.find_by_manuscript_id(ms_id) if ms_id else None) or store.find_by_title(ms_title),
            "wos": "sent" if kind in ("wos_forwarded", "wos_reply") else None,
            "decision": decision_type(subject, body) if kind == "decision" else None,
            "found": datetime.now().isoformat(timespec="minutes"),
        })
        if kind == "wos_reply":
            a = WOS_ABOUT.search(body)
            found[-1]["about"] = re.sub(r"\s+", " ", a.group(1)).strip() if a else None
    return found


def scan_account(acc: dict, lookback_days: int, seen: set) -> list:
    """New review events in this mailbox (read-only): the inbox for journal e-mails and Web of Science
    confirmations, the Sent folder for your own forwards to reviews@webofscience.com."""
    M = _imap(acc)
    try:
        since = (datetime.now() - timedelta(days=lookback_days)).strftime("%d-%b-%Y")
        # let the server pre-filter: only mail mentioning review/manuscript/referee/Web of Science.
        # Gmail matches whole words: "review" finds neither "Thank you for reviewing" nor "Reviewer Invitation"
        crit = (f'(SINCE {since} OR OR OR OR OR OR SUBJECT "review" SUBJECT "reviewer" SUBJECT "reviewing" SUBJECT "reviewed" SUBJECT "manuscript" SUBJECT "referee" '
                f'FROM "webofscience")')
        found = _scan_folder(M, acc, acc.get("folder", "INBOX"), crit, seen)
        sent = acc.get("sent_folder") or _sent_folder(M)
        if sent:
            found += _scan_folder(M, acc, sent, f'(SINCE {since} TO "{WOS_ADDRESS}")', seen, sent=True)
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return found


def _quoted(folder: str) -> str:
    return f'"{folder}"' if (" " in folder and not folder.startswith('"')) else folder


def fetch_raw(acc: dict, folder: str, uid: str) -> bytes:
    M = _imap(acc)
    try:
        typ, _ = M.select(_quoted(folder), readonly=True)
        if typ != "OK":
            raise RuntimeError(f"the folder '{folder}' was not found in the mailbox")
        typ, d = M.uid("fetch", uid.encode(), "(BODY.PEEK[])")
        if typ != "OK" or not d or not isinstance(d[0], tuple):
            raise RuntimeError("message not found in the mailbox any more")
        return d[0][1]
    finally:
        M.logout()


def _smtp(acc: dict, pw: str | None = None):
    pw = pw or get_password(acc["email"])
    if not pw:
        raise RuntimeError("no password saved for this account")
    host, port = acc["smtp_host"], int(acc.get("smtp_port", 465))
    ctx = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=40)
    else:
        s = smtplib.SMTP(host, port, timeout=40)
        s.starttls(context=ctx)
    s.login(acc["email"], pw)
    return s


def send(acc: dict, to: list, subject: str, text: str, html: str | None = None) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = acc["email"], ", ".join(to), subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    s = _smtp(acc)
    try:
        s.send_message(msg)
    finally:
        s.quit()


def _account(settings: dict, email_addr: str):
    return next((a for a in settings["accounts"] if a["email"].lower() == (email_addr or "").lower()), None)


def inline_forward(raw: bytes):
    """(plain, html) of the message, quoted like a mail program's Forward button does."""
    o = email.message_from_bytes(raw, policy=email.policy.default)
    head = [(k, re.sub(r"\s+", " ", str(o.get(k) or ""))) for k in ("From", "Date", "Subject", "To")]

    def part(kind):
        p = o.get_body(preferencelist=(kind,))
        try:
            return p.get_content() if p else None
        except Exception:
            return None
    h = part("html")
    plain = part("plain") or unescape(re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script|head)\b.*?</\1>|<br\s*/?>|</p>", "\n", h or ""))))
    mark = "---------- Forwarded message ---------"
    text = mark + "\n" + "\n".join(f"{k}: {v}" for k, v in head) + "\n\n" + plain.strip() + "\n"
    if h:   # the layout of a Gmail forward: the quoted message is a fragment, not a page inside a page
        h = re.sub(r"(?is)<!doctype[^>]*>|<head\b.*?</head>|</?(html|body)\b[^>]*>", "", h)
        h = ('<div dir="ltr"><div class="gmail_quote"><div dir="ltr" class="gmail_attr">' + mark + "<br>"
             + "<br>".join(f"{k}: {escape(v)}" for k, v in head) + "<br></div><br><br><div>" + h + "</div></div></div>")
    return text, h


def check_receipt(raw: bytes) -> None:
    """Web of Science takes a thank-you for a finished review or the editor's decision, nothing else."""
    o = email.message_from_bytes(raw, policy=email.policy.default)
    subject, body = str(o.get("Subject", "")), _body_text(o)
    kind = classify(subject, body, str(o.get("From", "")))
    if kind not in ("receipt", "decision") or re.search(r"(?i)thank(s| you) for agreeing to review|you have agreed to review", body[:3000]):
        raise RuntimeError("not sent: this e-mail is not a review receipt or an editor's decision, so Web of Science would reject it")


_forwarding: set = set()
_forwarding_lock = threading.Lock()


def update_events(b: dict) -> None:
    """Changes from the dashboard: skip / undo the WoS forward, link to an article, hide, 'I declined'."""
    with EVENTS:
        ev = load_events()
        g = next((x for x in threads(ev) if x["key"] == b.get("key")), None)
        keys = {x["key"] for x in g["events"]} if g else {b.get("key")}
        if g and b.get("wos"):          # skip / undo skip acts on the manuscript's last receipt
            keys = {g["last_receipt"]} if g["last_receipt"] else set()
        today = datetime.now().date().isoformat()
        for e in ev:
            if e["key"] in keys:
                if b.get("wos") in ("skipped", "pending", "unskip"):
                    e["wos"] = None if b["wos"] in ("pending", "unskip") else "skipped"
                if "article" in b:
                    e["article"] = b["article"] if store.article_dir(b["article"] or "") else None
                if b.get("hide"):
                    e["hidden"] = True
                if "declined" in b:            # "I declined" (or undo)
                    e["declined"] = today if b["declined"] else None
        save_events(ev)
    if g and g.get("article") and "declined" in b:
        d = store.article_dir(g["article"])
        a = store.load_article(d) if d else None
        if a and not any(r.get("review") for r in a["rounds"]):     # never hide an article that has a review
            store.set_status(g["article"], "declined" if b["declined"] else "awaiting-manuscript")


def forward_to_wos(key: str) -> str:
    settings = load_settings()
    events = load_events()
    g = next((x for x in threads(events) if x["key"] == key), None)
    if g:
        key = g["last_receipt"]
        if not key:
            raise RuntimeError("no 'thank you for your review' e-mail found for this manuscript yet")
    ev = next((e for e in events if e["key"] == key), None)
    if not ev or ev["kind"] not in ("receipt", "decision"):
        raise RuntimeError("not a review-receipt e-mail")
    src = _account(settings, ev["account"])
    sender = _account(settings, settings.get("wos_from")) or src
    if not src or not sender:
        raise RuntimeError("the mailbox for this e-mail is no longer configured")
    with _forwarding_lock:                  # an automatic forward and a click must not both send it
        if ev["key"] in _forwarding:
            raise RuntimeError("this receipt is being forwarded already")
        _forwarding.add(ev["key"])
    try:
        raw = fetch_raw(src, ev["folder"], ev["uid"])
        check_receipt(raw)
        text, html = inline_forward(raw)
        send(sender, [WOS_ADDRESS], f"Fwd: {ev['subject']}", text, html)
        ev["wos"] = "sent"
        ev["wos_sent"] = datetime.now().isoformat(timespec="minutes")
        with EVENTS:                        # write only this event, onto the events as they are now
            current = load_events()
            for e in current:
                if e["key"] == ev["key"]:
                    e["wos"], e["wos_sent"] = ev["wos"], ev["wos_sent"]
            save_events(current)
    finally:
        with _forwarding_lock:
            _forwarding.discard(ev["key"])
    if ev.get("article"):
        store.update_round(ev["article"], None, wos_sent=ev["wos_sent"][:10])
    toast("Sent to Web of Science", ev["subject"])
    return f"Forwarded to {WOS_ADDRESS} from {sender['email']}."


def _notify_others(settings, ev):
    to = [x for x in settings.get("notify_emails", []) if x]
    if not to or ev["kind"] not in settings.get("notify_on", []):
        return
    acc = _account(settings, settings.get("wos_from")) or (settings["accounts"][0] if settings["accounts"] else None)
    if not acc:
        return
    try:
        send(acc, to, f"[Revigil] {ev['kind']}: {ev['subject'][:120]}",
             f"Revigil found a review e-mail.\n\nKind: {ev['kind']}\nMailbox: {ev['account']}\nFrom: {ev['from']}\n"
             f"Subject: {ev['subject']}\nManuscript: {ev.get('manuscript_id') or '-'}\n")
    except Exception as e:
        log(f"notify failed: {e}")


LABELS = {"wos_forwarded": "Forwarded to Web of Science", "wos_reply": "Reply from Web of Science", "wos_added": "Reply from Web of Science", "invitation": "Review invitation", "receipt": "Review received by the journal",
          "reminder": "Review reminder", "decision": "Editor decision", "revision": "Revised manuscript", "declined": "Invitation declined",
          "cancelled": "Invitation cancelled by the journal"}


def poll_once(quiet: bool = False, lookback: int | None = None) -> dict:
    """quiet: re-read mail that was skipped before (after the rules learn a new kind), with no balloons or forwards.

    One poll at a time: the timer and "Check now" never scan in parallel."""
    with POLL:
        return _poll_once(quiet, lookback)


def _poll_once(quiet: bool, lookback: int | None) -> dict:
    settings = load_settings()
    seen = {e["key"] for e in load_events()}
    seen_file = EVENTS_FILE.with_name("seen_uids.json")
    try:
        seen_order = list(json.loads(seen_file.read_text(encoding="utf-8")))   # oldest first
    except (OSError, ValueError):
        seen_order = []
    if not quiet:
        seen |= set(seen_order)
    before = set(seen)
    new, errors = [], {}
    for acc in settings["accounts"]:
        if not acc.get("enabled", True):
            continue
        try:
            got = scan_account(acc, int(lookback or settings.get("lookback_days", 30)), seen)
            for ev in got:  # the first scan of a mailbox only lists old mail: no balloons, no auto-forward
                ev["initial"] = quiet or not acc.get("scanned_once")
                if quiet:
                    ev["backfill"] = True
            new += got
            acc["scanned_once"] = True
            acc["last_ok"], acc["last_error"] = datetime.now().isoformat(timespec="minutes"), None
        except Exception as e:
            errors[acc["email"]] = str(e)[:300]
            acc["last_error"] = str(e)[:300]
    # Merge only the status fields: the user may have edited the accounts during the scan.
    fresh = load_settings()
    for a in fresh["accounts"]:
        b = _account(settings, a["email"])
        if b:
            for k in ("last_ok", "last_error", "scanned_once"):
                if k in b:
                    a[k] = b[k]
    save_settings(fresh)
    # keep the most recently seen UIDs (not the alphabetically last ones), so old mail never comes back as new
    known = set(seen_order)
    seen_order += [k for k in seen if k not in known and k not in before] + [k for k in before if k not in known]
    seen_file.write_text(json.dumps(seen_order[-20000:]), encoding="utf-8")
    with EVENTS:                       # the merge reads and writes the events
        new = _merge_new(new)
    _announce(settings, new, quiet)    # outside the lock: it sends mail and may forward to WoS
    return {"new": len(new), "errors": errors, "at": datetime.now().isoformat(timespec="seconds")}


def _merge_new(new: list) -> list:
    events = load_events()             # as they are now: the dashboard may have changed them during the scan
    have = {e["key"] for e in events}
    new = [e for e in new if e["key"] not in have]
    events += new
    save_events(events)
    # a forward to WoS found in Sent (or a WoS confirmation) settles the matching receipt
    norm = lambda s: re.sub(r"[^A-Z0-9]", "", (s or "").upper())
    for w in [e for e in events if e["kind"] == "wos_forwarded"]:
        for e in events:
            if e["kind"] == "receipt" and e.get("wos") in (None, "pending") and (
                    (w.get("manuscript_id") and norm(e.get("manuscript_id")) == norm(w["manuscript_id"]))
                    or norm(w["subject"]).endswith(norm(e["subject"])[-40:])):
                e["wos"], e["wos_sent"] = "sent", w["date"]
        if w.get("article") and not w.get("backfill"):
            store.update_round(w["article"], None, wos_sent=w["date"][:10])
    save_events(events)
    return new


def _announce(settings: dict, new: list, quiet: bool) -> None:
    for ev in new:
        if ev["kind"] == "receipt" and ev.get("article") and not quiet:
            store.update_round(ev["article"], None, review_submitted=ev["date"][:10])
        if not ev["initial"]:
            toast(LABELS.get(ev["kind"], ev["kind"]), ev["subject"])
            _notify_others(settings, ev)
    if settings.get("wos_mode") == "auto":
        fresh_keys = {ev["key"] for ev in new if not ev["initial"]}
        for g in threads(load_events()):
            if g["wos"] == "ready" and any(e["key"] in fresh_keys for e in g["events"]):
                try:
                    forward_to_wos(g["key"])
                except Exception as e:
                    log(f"WoS forward failed: {e}")
                    toast("Web of Science forward failed", str(e))


class Watcher(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="mailwatch")
        self.wake = threading.Event()
        self.last = None

    def run(self):
        time.sleep(5)
        while True:
            try:
                if load_settings()["accounts"]:
                    self.last = poll_once()
                    if self.last["new"] or self.last["errors"]:
                        log(f"mail poll: {self.last}")
            except Exception as e:
                self.last = {"new": 0, "errors": {"*": str(e)}, "at": datetime.now().isoformat(timespec="seconds")}
                log(f"mail poll crashed: {e}")
            minutes = max(2, int(load_settings().get("poll_minutes", 10)))
            self.wake.wait(minutes * 60)
            self.wake.clear()
