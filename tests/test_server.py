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


def test_cloud_ai_needs_acknowledgement():
    call("/api/agreement/accept", {"accept": True})
    assert call("/api/settings", {"cloud_ai_enabled": True})[0] == 400
    assert call("/api/settings", {"cloud_ai_enabled": True, "cloud_ack": True})[1]["cloud_ai_enabled"] is True
    call("/api/settings", {"cloud_ai_enabled": False})
