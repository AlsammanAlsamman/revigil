"""The dashboard server on invented demo data: agreement gate, token, Host check, bad input."""
import json
import threading
import urllib.error
import urllib.request

from revigil import server

SRV = server.make_server(0)
PORT = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()


def call(path, body=None, token=True, host="127.0.0.1"):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Host", host)
    if token:
        req.add_header("X-Revigil-Token", server.TOKEN)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_overview_reads_demo_articles():
    code, ov = call("/api/overview")
    assert code == 200 and ov["kpi"]["articles"] == 3


def test_bad_host_rejected():
    assert call("/api/overview", host="evil.example")[0] == 403


def test_post_needs_token():
    assert call("/api/settings", {}, token=False)[0] == 403


def test_agreement_gate_then_accept():
    assert call("/api/settings", {"poll_minutes": 5})[0] == 409
    code, a = call("/api/agreement")
    assert code == 200 and not a["accepted"] and "confidential" in a["text"]
    assert call("/api/agreement/accept", {"accept": True})[0] == 200
    assert call("/api/settings", {"poll_minutes": 5})[1]["poll_minutes"] == 5


def test_bad_numbers_are_not_500():
    call("/api/agreement/accept", {"accept": True})
    assert call("/api/settings", {"poll_minutes": None})[0] == 200
    assert call("/api/article/2026-10-demo-cohort-study/checks/integrity?round=x")[0] == 200


AID = "2026-10-demo-cohort-study"          # journal "Sample Reports" in the demo data
CHECKS = {"read_warning": True, "journal_policies": True, "responsible": True}


def _prepared():
    from revigil import store
    rd = store.round_dir(AID)
    (rd / "prepared").mkdir(parents=True, exist_ok=True)
    (rd / "prepared" / "manuscript.txt").write_text("Abstract\nBackground: x.\nIntroduction\nBody text.\n", encoding="utf-8")
    return rd


def test_cloud_setup_needs_every_condition():
    from revigil import cloud
    call("/api/agreement/accept", {"accept": True})
    code, st = call("/api/cloud/status")
    assert code == 200 and not any(p["accepted"] for p in st["providers"].values())   # off by default
    base = {"provider": "claude", "checks": CHECKS, "phrase": cloud.PHRASE, "api_key": "sk-ant-test"}
    assert call("/api/cloud/accept", {**base, "phrase": "ok"})[0] == 400
    assert call("/api/cloud/accept", {**base, "checks": {**CHECKS, "responsible": False}})[0] == 400
    assert call("/api/cloud/accept", {**base, "provider": "deepseek"})[0] == 400        # the China statement is required
    try:
        code, p = call("/api/cloud/accept", base)
        assert code == 200 and p["ready"] and p["model"] == "claude-opus-5-5"
    finally:
        call("/api/cloud/remove", {"provider": "claude"})
    assert not cloud.status()["claude"]["has_key"]


def test_cloud_run_needs_per_article_confirmation(monkeypatch):
    from revigil import cloud, cloud_claude
    call("/api/agreement/accept", {"accept": True})
    _prepared()
    call("/api/cloud/accept", {"provider": "claude", "checks": CHECKS, "phrase": cloud.PHRASE, "api_key": "sk-ant-test"})
    sent = []

    def fake_chat(provider, key, model, system, prompt, schema=None):
        sent.append(model)
        return {"json": {"aim": "a", "design": "d", "sample_sizes": [], "main_claims": [], "mismatches": [], "claims": []},
                "seconds": 0, "tokens": 1, "tokens_per_s": None}
    monkeypatch.setattr(cloud_claude, "chat", fake_chat)
    try:
        run = lambda confirm: call(f"/api/article/{AID}/run", {"check": "ai", "engine": "claude", "confirm": confirm})
        assert run({})[0] == 400                                                        # no confirmation
        assert run({"journal_allows": True, "responsible": True, "typed": "Other Journal"})[0] == 400
        code, r = run({"journal_allows": True, "responsible": True, "typed": "sample reports"})
        assert code == 200 and r["started"]
        import time
        for _ in range(50):
            if call("/api/jobs")[1].get(f"{AID}:ai", {}).get("state") != "running":
                break
            time.sleep(0.1)
        assert call("/api/jobs")[1][f"{AID}:ai"]["state"] == "done", call("/api/jobs")[1]
        code, res = call(f"/api/article/{AID}/checks/ai")
        assert res["engine"] == "claude" and res["consent"]["typed"] == "sample reports" and sent == ["claude-opus-5-5"] * len(sent)
        assert cloud.LOG.exists()
    finally:
        call("/api/cloud/remove", {"provider": "claude"})


def test_cloud_chat_refuses_without_consent():
    import pytest
    from revigil import cloud
    with pytest.raises(PermissionError):
        cloud.chat("claude", "claude-opus-5-5", "s", "p")
