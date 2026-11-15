"""Offline API + outbox + draft-validation checks. Run: .venv/bin/python tests/test_api.py"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["NA_DB"] = str(Path(tempfile.mkdtemp()) / "t.db")
os.environ["NA_PROFILE_DIR"] = str(Path(__file__).resolve().parent.parent / "examples/profile")  # never your real one
os.environ["NA_API_TOKEN"] = "secret"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from agent import compose, cv, db, gmail  # noqa: E402
from agent.api import app  # noqa: E402

if gmail.connected():
    print("note: real Gmail token present; test uses linkedin_note only")
p = cv.load_profile()

# --- draft validation ---
D = compose.Draft
long_ok = "Dear Prof. X,\n\n" + "word " * 120 + "github.com/alex-example/chestscan"
kw = dict(p=p, note=False, extra_urls=["https://lab.example/paper"], min_w=90, max_w=220)
assert compose.check(D(subject="s", body=long_ok), **kw) is None
assert "words" in compose.check(D(subject="s", body="too short"), **kw)
assert "not allowed" in compose.check(D(subject="s", body=long_ok + " evil.com/x"), **kw)
assert compose.check(D(subject="s", body=long_ok + " https://lab.example/paper"), **kw) is None
assert "marks" in compose.check(D(subject="s", body="Dear X, my CGPA is 8.31/10. " + "w " * 100), **kw)
assert "sign-off" in compose.check(D(subject="s", body=long_ok + "\n\nBest regards,\nAlex"), **kw)
assert "300" in compose.check(D(subject="s", body="x" * 301), **{**kw, "note": True})

# --- API ---
con = db.connect()
con.execute("INSERT INTO people (id, kind, name, role, org, channel, linkedin_url, status, created_at, updated_at) "
            "VALUES ('IND-1','industry','Ada','CTO','Acme','linkedin_note','https://linkedin.com/in/ada','draft_ready','t','t')")
con.execute("INSERT INTO outreach (person_id, type, subject, body, created_at) VALUES ('IND-1','initial','LinkedIn note','Hi Ada','t')")

with TestClient(app) as c:
    assert c.get("/status").status_code == 401
    assert c.get("/status", headers={"Authorization": "Bearer nope"}).status_code == 401
    h = {"Authorization": "Bearer secret"}
    s = c.get("/status", headers=h).json()
    assert s["pending_drafts"] == 1 and s["running"] is False
    assert c.patch("/settings", json={"fit_min": 80}, headers=h).json()["fit_min"] == 80
    assert c.patch("/settings", json={"fit_min": "80"}, headers=h).status_code == 422
    assert c.patch("/settings", json={"nope": 1}, headers=h).status_code == 422
    [o] = c.get("/outreach", headers=h).json()
    assert o["name"] == "Ada" and o["channel"] == "linkedin_note"
    assert c.patch(f"/outreach/{o['id']}", json={"body": "Hi Ada, edited"}, headers=h).json()["body"] == "Hi Ada, edited"
    assert c.post(f"/outreach/{o['id']}/approve", headers=h).json()["status"] == "sent"
    assert c.post(f"/outreach/{o['id']}/approve", headers=h).status_code == 409  # never twice
    assert c.patch(f"/outreach/{o['id']}", json={"body": "x"}, headers=h).status_code == 409
    assert c.get("/contacts/IND-1", headers=h).json()["status"] == "sent"
    assert c.get("/outreach/999/cv?token=secret").status_code == 404
    assert c.post("/devices", json={"token": "junk"}, headers=h).status_code == 422
    assert c.post("/devices", json={"token": "ExponentPushToken[abc]"}, headers=h).json()["ok"]
    assert any("Sent to Ada" in e["message"] for e in c.get("/events", headers=h).json())

print("ok")
