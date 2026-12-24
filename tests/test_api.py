"""Offline API + outbox + draft-validation checks. Run: .venv/bin/python tests/test_api.py"""
import base64
import copy
import email
import email.policy
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["NA_DB"] = str(Path(tempfile.mkdtemp()) / "t.db")
os.environ["NA_PROFILE_DIR"] = str(Path(__file__).resolve().parent.parent / "examples/profile")  # never your real one
os.environ["NA_API_TOKEN"] = "secret"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from agent import compose, cv, db, gmail, outbox  # noqa: E402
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

# client emails: opt-out + address footer, own signature, never the letters; other kinds unchanged
s = compose.signed("Hi", p, "client")
assert "no thanks" in s and compose.POSTAL_TODO in s and "Web developer, Nairobi" in s
p2 = {**p, "clients": {**p["clients"], "postal_address": "1 Road"}, "attachments": [{"path": "x", "as": "y"}]}
assert "1 Road" in compose.signed("Hi", p2, "client") and compose.POSTAL_TODO not in compose.signed("Hi", p2, "client")
assert "no thanks" not in compose.signed("Hi", p, "industry") and "no thanks" not in compose.signed("Hi", p, "client", footer=False)
assert len(outbox.attachments(p2, "industry")) == 1

# client emails show the work: a video until the item gets a url, then only the link
VIDEO = "Baobab_Crafts_Website_Demo.mp4"
assert [a["as"] for a in outbox.attachments(p2, "client")] == [VIDEO]  # and no letters
live = copy.deepcopy(p)
live["clients"]["work"][0]["url"] = "https://baobab.example/"
assert outbox.attachments(live, "client") == []
ckw = dict(note=False, extra_urls=[], min_w=10, max_w=190, client=True)
site = p["links"]["website"]
links = f"Example Bakery: https://bakery.example/ and my own site {site}"
good = "Hi Bo Gifts team,\n\n" + "word " * 20 + f"A short video of the Baobab Crafts site is attached.\n{links}"
bad = lambda body, prof=p: compose.check(D(subject="s", body=body), p=prof, **ckw)  # noqa: E731
assert bad(good) is None
assert "missing link" in bad(good.replace("https://bakery.example/", "online"))
assert "missing link" in bad(good.replace(site, "online"))
assert "video" in bad(good.replace(" is attached", ""))
assert "not allowed" in bad(good + " https://evil.example/x")
assert "missing link: https://baobab.example/" in bad(good, live)
assert "nothing is" in bad(good + " https://baobab.example/", live)
assert bad(good.replace("A short video of the Baobab Crafts site is attached.", "Baobab Crafts: https://baobab.example/."), live) is None
assert "video" in compose.client_brief(p) and "video" not in compose.client_brief(live)

# --- API ---
con = db.connect()
con.execute("INSERT INTO people (id, kind, name, role, org, channel, linkedin_url, status, created_at, updated_at) "
            "VALUES ('IND-1','industry','Ada','CTO','Acme','linkedin_note','https://linkedin.com/in/ada','draft_ready','t','t')")
con.execute("INSERT INTO outreach (person_id, type, subject, body, created_at) VALUES ('IND-1','initial','LinkedIn note','Hi Ada','t')")
con.execute("INSERT INTO people (id, kind, name, org, email, status, created_at, updated_at) "
            "VALUES ('CLI-1','client','Bo','Bo Gifts','bo@example.com','draft_ready','t','t')")
con.execute("INSERT INTO outreach (id, person_id, type, subject, body, status, created_at) VALUES (50,'CLI-1','initial','s',?,'held','t')", (s,))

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
    con.execute("UPDATE outreach SET status='draft_ready' WHERE id=50")
    assert c.get("/outreach/50", headers=h).json()["attachments"] == [VIDEO]
    r = c.post("/outreach/50/approve", headers=h)  # blocked before Gmail is touched: no postal address yet
    assert r.status_code == 409 and "postal address" in r.json()["detail"]
    assert c.get("/outreach/50", headers=h).json()["status"] == "draft_ready"
    assert c.get("/outreach/999/cv?token=secret").status_code == 404
    assert c.post("/devices", json={"token": "junk"}, headers=h).status_code == 422
    assert c.post("/devices", json={"token": "ExponentPushToken[abc]"}, headers=h).json()["ok"]
    assert any("Sent to Ada" in e["message"] for e in c.get("/events", headers=h).json())

# --- client video: missing file, upload route, follow-up (Gmail replaced by a mock transport) ---
calls = []


def fake_gmail(req):
    calls.append((req.method, str(req.url), req.headers["content-type"], req.read()))
    return httpx.Response(200, json={"id": "D1", "threadId": "T1"})


gmail.httpx.request = httpx.Client(transport=httpx.MockTransport(fake_gmail)).request
gmail._creds = lambda: type("C", (), {"token": "t"})
gmail.connected = lambda: True
compose.initial = lambda person, *a, **k: (drafted.append(person["id"]), (D(subject="s", body=good), None))[1]
outbox.notify = lambda *a, **k: None
cv.PROFILE_DIR, drafted, said = Path(tempfile.mkdtemp()), [], []
cv.load_profile = lambda: p
say = lambda phase, msg, *a, **k: said.append(msg)  # noqa: E731
con.execute("INSERT INTO people (id, kind, name, org, email, status, created_at, updated_at) "
            "VALUES ('CLI-2','client','Cy','Cy Gifts','cy@example.com','researched','t','t')")
status = lambda: con.execute("SELECT status FROM people WHERE id='CLI-2'").fetchone()[0]  # noqa: E731
rows = lambda: con.execute("SELECT count(*) FROM outreach WHERE person_id='CLI-2'").fetchone()[0]  # noqa: E731
assert outbox.draft_initials(con, "R", lambda: 3000, say) == 0
assert "attachment missing" in said[0] and "Cy" in said[0]
assert (status(), rows(), drafted, calls) == ("researched", 0, [], [])  # retried next run, nothing written or sent

clip = cv.PROFILE_DIR / p["clients"]["work"][0]["video"]
clip.parent.mkdir()
clip.write_bytes(os.urandom(8_000_000))
assert outbox.draft_initials(con, "R", lambda: 3000, say) == 1 and status() == "draft_ready"
o = con.execute("SELECT * FROM outreach WHERE person_id='CLI-2'").fetchone()
con.execute("UPDATE outreach SET body=? WHERE id=?", (good + "\n1 Road", o["id"]))
clip.rename(clip.with_suffix(".bak"))
try:
    outbox.approve(con, o["id"])
    raise SystemExit("approved without the video")
except outbox.Conflict as e:
    assert "attachment missing" in str(e)
clip.with_suffix(".bak").rename(clip)
assert outbox.approve(con, o["id"])["status"] == "sent"
base = "https://gmail.googleapis.com/upload/gmail/v1/users/me/drafts"
assert [c[:2] for c in calls] == [("POST", base + "?uploadType=multipart"), ("PUT", base + "/D1?uploadType=multipart"),
                                  ("POST", "https://gmail.googleapis.com/gmail/v1/users/me/drafts/send")]
for (_, _, ctype, raw), want in zip(calls, ({"message": {}}, {"id": "D1", "message": {}})):
    outer = email.message_from_bytes(b"Content-Type: " + ctype.encode() + b"\r\n\r\n" + raw, policy=email.policy.default)
    meta, mail = outer.get_payload()
    assert ctype.startswith("multipart/related") and json.loads(meta.get_payload()) == want
    att = list(mail.get_payload(0).iter_attachments())
    assert mail.get_content_type() == "message/rfc822" and [a.get_filename() for a in att] == [VIDEO]
    assert att[0].get_content_type() == "video/mp4" and att[0].get_content() == clip.read_bytes()

# the follow-up goes out in the same thread, without the video, as plain JSON
calls.clear()
person = con.execute("SELECT * FROM people WHERE id='CLI-2'").fetchone()
outbox.add_draft(con, person, D(subject="Re: s", body="Hi again"), type_="follow_up", thread_id="T1")
assert calls[0][1].endswith("/gmail/v1/users/me/drafts") and "upload" not in calls[0][1]
msg = json.loads(calls[0][3])["message"]
assert msg["threadId"] == "T1" and VIDEO.encode() not in base64.urlsafe_b64decode(msg["raw"])

# Gmail refusing the draft keeps exactly one draft in the app, so nobody is drafted twice
con.execute("UPDATE people SET status='researched' WHERE id='CLI-1'")
con.execute("DELETE FROM outreach WHERE person_id='CLI-1'")
gmail.httpx.request = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="x"))).request
assert outbox.draft_initials(con, "R", lambda: 3000, say) == 1
assert [r["gmail_draft_id"] for r in con.execute("SELECT * FROM outreach WHERE person_id='CLI-1'")] == [None]

# giving the item a url after the draft was written blocks the stale "video attached" text
cv.load_profile = lambda: live
try:
    outbox.approve(con, con.execute("SELECT id FROM outreach WHERE person_id='CLI-1'").fetchone()[0])
    raise SystemExit("approved a stale draft")
except outbox.Conflict as e:
    assert "link instead" in str(e)

print("ok")
