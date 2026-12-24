"""FastAPI backend for the Android app. Bind to the Tailscale IP only; bearer token on every request."""
import asyncio
import fcntl
import os
import secrets
import subprocess
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse

from agent import cv, db, gmail, outbox
from agent.run import LOCK

REPLY_CHECK_MIN = 30


def auth(authorization: str = Header(""), token: str = Query("")) -> None:
    expected = os.environ.get("NA_API_TOKEN", "")
    given = authorization.removeprefix("Bearer ").strip() or token
    if not expected or not secrets.compare_digest(given, expected):
        raise HTTPException(401, "bad token")


def con():
    c = db.connect()
    try:
        yield c
    finally:
        c.close()


async def reply_loop():
    """Check Gmail for replies every 30 min while the laptop is on (cheap; Claude only drafts when one arrives)."""
    while True:
        await asyncio.sleep(REPLY_CHECK_MIN * 60)
        try:
            await asyncio.to_thread(_check_replies)
        except Exception as e:  # noqa: BLE001  keep the loop alive
            print(f"reply check failed: {e}")


def _check_replies():
    c = db.connect()
    try:
        outbox.check_replies(c, None, outbox.say_fn(c, None))
    finally:
        c.close()


@asynccontextmanager
async def lifespan(_):
    task = asyncio.create_task(reply_loop())
    yield
    task.cancel()


app = FastAPI(title="network-agent", lifespan=lifespan, dependencies=[Depends(auth)])


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur]


def running() -> bool:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
            return False
        except BlockingIOError:
            return True


@app.get("/status")
def status(c=Depends(con)):
    s = db.get_settings(c)
    last = c.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 1").fetchone()
    return {"running": running(), "paused": s["paused"], "gmail_connected": gmail.connected(),
            "searches_today": db.searches_today(c), "search_cap": s["search_monthly_quota"] // 31,
            "pending_drafts": c.execute("SELECT count(*) FROM outreach WHERE status='draft_ready'").fetchone()[0],
            "last_run": dict(last) if last else None}


@app.get("/events")
def events(after: int = 0, limit: int = 200, c=Depends(con)):
    return rows(c.execute("SELECT * FROM events WHERE id > ? AND task NOT IN ('smoke') ORDER BY id DESC LIMIT ?",
                          (after, min(limit, 500))))


@app.get("/runs")
def runs(c=Depends(con)):
    return rows(c.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 30"))


@app.post("/runs", status_code=202)
def start_run():
    if running():
        raise HTTPException(409, "a run is already in progress")
    exe = db.ROOT / ".venv/bin/network-agent"
    log = open(db.ROOT / "data/manual-run.log", "a")
    subprocess.Popen([str(exe), "run", "--force"], cwd=db.ROOT, stdout=log, stderr=log, start_new_session=True)
    return {"started": True}


@app.get("/settings")
def get_settings(c=Depends(con)):
    return db.get_settings(c)


@app.patch("/settings")
def patch_settings(changes: dict = Body(...), c=Depends(con)):
    for k, v in changes.items():
        if k not in db.DEFAULTS or type(v) is not type(db.DEFAULTS[k]):
            raise HTTPException(422, f"bad setting {k}={v!r}")
        if isinstance(v, int) and not isinstance(v, bool) and v < 0:
            raise HTTPException(422, f"{k} must be >= 0")
        db.set_setting(c, k, v)
    return db.get_settings(c)


@app.get("/contacts")
def contacts(kind: str | None = None, c=Depends(con)):
    q = "SELECT * FROM people" + (" WHERE kind=?" if kind else "") + " ORDER BY created_at DESC"
    return rows(c.execute(q, (kind,) if kind else ()))


@app.get("/contacts/{pid}")
def contact(pid: str, c=Depends(con)):
    p = c.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()
    if not p:
        raise HTTPException(404)
    return {**dict(p),
            "evidence": rows(c.execute("SELECT claim, source_url FROM evidence WHERE person_id=?", (pid,))),
            "outreach": rows(c.execute("SELECT * FROM outreach WHERE person_id=? ORDER BY created_at", (pid,)))}


OUTREACH_Q = """SELECT o.*, p.name, p.org, p.role, p.kind, p.channel, p.email, p.email_source_url, p.linkedin_url,
                p.why, p.hook, p.hook_url, p.fit_score, p.extra FROM outreach o JOIN people p ON p.id=o.person_id"""


@app.get("/outreach")
def outreach_list(status: str = "draft_ready", c=Depends(con)):
    return rows(c.execute(OUTREACH_Q + " WHERE o.status=? ORDER BY o.created_at", (status,)))


@app.get("/outreach/{oid}")
def outreach_get(oid: int, c=Depends(con)):
    o = c.execute(OUTREACH_Q + " WHERE o.id=?", (oid,)).fetchone()
    if not o:
        raise HTTPException(404)
    p = cv.load_profile()
    return {**dict(o), "attachments": ([cv.cv_filename(p)] if o["cv_path"] else [])
            + ([a["as"] for a in outbox.attachments(p, o["kind"])] if o["type"] == "initial" and o["channel"] == "email" else [])}


def _call(fn, *a):
    try:
        return fn(*a)
    except outbox.Conflict as e:
        raise HTTPException(409, str(e))
    except gmail.GmailError as e:
        raise HTTPException(502, str(e))


@app.patch("/outreach/{oid}")
def outreach_edit(oid: int, body: dict = Body(...), c=Depends(con)):
    _call(outbox.edit, c, oid, body.get("subject"), body.get("body"))
    return outreach_get(oid, c)


@app.post("/outreach/{oid}/approve")
def outreach_approve(oid: int, c=Depends(con)):
    return _call(outbox.approve, c, oid)


@app.post("/outreach/{oid}/skip")
def outreach_skip(oid: int, body: dict = Body(default={}), c=Depends(con)):
    _call(outbox.skip, c, oid, bool(body.get("suppress")))
    return {"id": oid, "status": "skipped"}


@app.get("/outreach/{oid}/cv")
def outreach_cv(oid: int, c=Depends(con)):
    o = c.execute("SELECT cv_path FROM outreach WHERE id=?", (oid,)).fetchone()
    if not o or not o["cv_path"]:
        raise HTTPException(404)
    return FileResponse(o["cv_path"], media_type="application/pdf", filename=cv.cv_filename(cv.load_profile()))


@app.post("/devices")
def register_device(body: dict = Body(...), c=Depends(con)):
    tok = str(body.get("token", ""))
    if not tok.startswith("ExponentPushToken["):
        raise HTTPException(422, "not an Expo push token")
    c.execute("INSERT OR IGNORE INTO devices VALUES (?, ?)", (tok, db.now()))
    return {"ok": True}
