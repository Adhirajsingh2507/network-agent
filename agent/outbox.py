"""Outreach lifecycle: draft -> (edit) -> approve & send | skip; reply detection; 7-day follow-up.

Person status: researched -> draft_ready -> sent -> followed_up -> replied | bounced | skipped
Outreach status: draft_ready -> sending -> sent | skipped
"""
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from agent import compose, cv, db, gmail
from agent.push import notify


class Conflict(RuntimeError):
    pass


def _me(p: dict) -> str:
    return p["identity"]["email"].lower()


def attachments(p: dict, kind: str) -> list[dict]:
    """Extra profile files for a first email. Clients get videos of past work, never recommendation letters."""
    return ([{"path": w["video"], "as": w["as"]} for w in compose.work_videos(p)] if kind == "client"
            else p["attachments"])


def _files(p: dict, kind: str) -> list[tuple[Path, str]]:
    files = [(cv.PROFILE_DIR / a["path"], a["as"]) for a in attachments(p, kind)]
    if gone := [str(f) for f, _ in files if not f.is_file()]:
        raise Conflict(f"attachment missing: {', '.join(gone)}")
    return files


def _mime(o, person, p: dict):
    atts = []
    if o["type"] == "initial":
        if o["cv_path"]:
            atts.append((Path(o["cv_path"]), cv.cv_filename(p)))
        atts += _files(p, person["kind"])
    return gmail.build(sender_name=p["identity"]["name"], sender=p["identity"]["email"], to=person["email"],
                       subject=o["subject"], body=o["body"], attachments=atts, in_reply_to=o["in_reply_to"])


def _person(con, pid):
    return con.execute("SELECT * FROM people WHERE id=?", (pid,)).fetchone()


def add_draft(con, person, d: compose.Draft, *, type_: str, cv_path=None, thread_id=None, in_reply_to=None) -> int:
    """Store a draft; mirror it into Gmail drafts when Gmail is connected (email channel only)."""
    cur = con.execute(
        "INSERT INTO outreach (person_id, type, subject, body, cv_path, gmail_thread_id, in_reply_to, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)", (person["id"], type_, d.subject, d.body, cv_path, thread_id, in_reply_to, db.now()))
    oid = cur.lastrowid
    if person["channel"] == "email" and gmail.connected():
        o = con.execute("SELECT * FROM outreach WHERE id=?", (oid,)).fetchone()
        try:
            draft_id = gmail.create_draft(_mime(o, person, cv.load_profile()), thread_id)
        except (gmail.GmailError, httpx.HTTPError) as e:
            # The draft is safe in the app and approve() creates the Gmail one. Raising here would leave the row
            # behind while the person is drafted again next run: two emails to the same person.
            notify(con, None, "draft", f"Could not copy the draft for {person['name']} to Gmail: {e}", "warn")
            return oid
        con.execute("UPDATE outreach SET gmail_draft_id=? WHERE id=?", (draft_id, oid))
    return oid


def edit(con, oid: int, subject: str | None, body: str | None) -> None:
    with db.tx(con):
        o = con.execute("SELECT status FROM outreach WHERE id=?", (oid,)).fetchone()
        if not o or o["status"] != "draft_ready":
            raise Conflict("only drafts can be edited")
        con.execute("UPDATE outreach SET subject=coalesce(?, subject), body=coalesce(?, body) WHERE id=?",
                    (subject, body, oid))


def approve(con, oid: int) -> dict:
    """Approve & send. The ONLY code path that sends email. Idempotent via the 'sending' state."""
    with db.tx(con):
        o = con.execute("SELECT * FROM outreach WHERE id=?", (oid,)).fetchone()
        if not o or o["status"] != "draft_ready":
            raise Conflict(f"outreach {oid} is {o['status'] if o else 'missing'}, not draft_ready")
        person = _person(con, o["person_id"])
        if person["status"] in ("skipped", "bounced"):
            raise Conflict(f"{person['name']} is {person['status']}")
        if compose.POSTAL_TODO in o["body"]:
            raise Conflict(f"replace {compose.POSTAL_TODO} in the message first (US law requires a postal address)")
        p = cv.load_profile()
        if person["kind"] == "client" and o["type"] == "initial":
            _files(p, "client")  # never send without the video the message promises
            if compose.says_attached(o["body"]) and not attachments(p, "client"):
                raise Conflict("the message says a video is attached, but profile.yaml now has a link instead: edit it")
        con.execute("UPDATE outreach SET status='sending' WHERE id=?", (oid,))
    try:
        if person["channel"] == "linkedin_note":  # you send it yourself on LinkedIn; this records it
            msg_id = thread_id = None
        else:
            m = _mime(o, person, p)
            draft_id = o["gmail_draft_id"]
            if draft_id:
                gmail.update_draft(draft_id, m, o["gmail_thread_id"])  # pick up edits made in the app
            else:
                draft_id = gmail.create_draft(m, o["gmail_thread_id"])
            msg_id, thread_id = gmail.send_draft(draft_id)
    except Exception:
        con.execute("UPDATE outreach SET status='draft_ready' WHERE id=?", (oid,))
        raise
    new_status = {"initial": "sent", "follow_up": "followed_up", "reply": "replied"}[o["type"]]
    with db.tx(con):
        con.execute("UPDATE outreach SET status='sent', sent_at=?, gmail_msg_id=?, gmail_thread_id=coalesce(?, gmail_thread_id) "
                    "WHERE id=?", (db.now(), msg_id, thread_id, oid))
        con.execute("UPDATE people SET status=?, updated_at=? WHERE id=?", (new_status, db.now(), person["id"]))
    notify(con, None, "sent", f"Sent to {person['name']} ({person['org']}): {o['subject']}")
    return {"id": oid, "status": "sent"}


def skip(con, oid: int, suppress: bool = False) -> None:
    with db.tx(con):
        o = con.execute("SELECT * FROM outreach WHERE id=?", (oid,)).fetchone()
        if not o or o["status"] != "draft_ready":
            raise Conflict("only drafts can be skipped")
        con.execute("UPDATE outreach SET status='skipped' WHERE id=?", (oid,))
        if o["type"] == "initial" or suppress:
            con.execute("UPDATE people SET status='skipped', updated_at=? WHERE id=?", (db.now(), o["person_id"]))
    if o["gmail_draft_id"]:
        try:
            gmail.delete_draft(o["gmail_draft_id"])
        except gmail.GmailError:
            pass


def draft_initials(con, run_id: str, deadline_left, say) -> int:
    """T6-T8: tailored CV + email (or LinkedIn note) for everyone researched but not yet drafted."""
    p, n = cv.load_profile(), 0
    for person in con.execute("SELECT * FROM people WHERE status='researched' ORDER BY created_at").fetchall():
        if deadline_left() < 240:
            say("draft", "Stopping drafting: 1-hour budget nearly used; the rest will be drafted next run.", "warn")
            break
        try:
            if person["channel"] == "email":
                _files(p, person["kind"])  # fail before spending a Claude call
            d, cv_path = compose.initial(person, p, run_id, timeout_s=min(300, deadline_left() - 120))
            add_draft(con, person, d, type_="initial", cv_path=cv_path)
        except (compose.claude.UsageLimit, KeyboardInterrupt):
            raise
        except Exception as e:  # one bad draft must not block the others; retried next run
            say("draft", f"Could not draft for {person['name']}: {e}", "error")
            continue
        con.execute("UPDATE people SET status='draft_ready', updated_at=? WHERE id=?", (db.now(), person["id"]))
        n += 1
        n_att = len(attachments(p, person["kind"]))
        kind = ("LinkedIn note" if person["channel"] == "linkedin_note"
                else "Email" + (" + tailored CV" if cv_path else "") + (f" + {n_att} attachment(s)" if n_att else ""))
        say("draft", f"{kind} ready for {person['name']} ({person['org']}): \"{d.subject}\". Review in the app.")
    return n


def check_replies(con, run_id: str | None, say) -> int:
    """New inbound messages on our threads -> mark replied + draft a suggested response."""
    if not gmail.connected():
        return 0
    p, n = cv.load_profile(), 0
    rows = con.execute("""SELECT o.gmail_thread_id AS tid, pe.* FROM people pe
                          JOIN outreach o ON o.person_id = pe.id AND o.type='initial' AND o.status='sent'
                          WHERE pe.status IN ('sent','followed_up','replied') AND o.gmail_thread_id IS NOT NULL""").fetchall()
    for person in rows:
        msgs = [m for m in gmail.thread(person["tid"]) if "DRAFT" not in m["labels"]]
        if not msgs or msgs[-1]["from"] == _me(p) or msgs[-1]["auto"]:
            continue
        last = msgs[-1]
        if "mailer-daemon" in last["from"] or "postmaster" in last["from"]:
            if person["status"] != "bounced":
                con.execute("UPDATE people SET status='bounced', updated_at=? WHERE id=?", (db.now(), person["id"]))
                say("replies", f"Email to {person['name']} bounced. Marked bounced.", "warn")
            continue
        if con.execute("SELECT 1 FROM outreach WHERE person_id=? AND type='reply' AND status IN ('draft_ready','sending')",
                       (person["id"],)).fetchone():
            continue  # suggestion already waiting
        if con.execute("SELECT 1 FROM outreach WHERE person_id=? AND type='reply' AND in_reply_to=?",
                       (person["id"], last["message_id"])).fetchone():
            continue  # already handled this message (e.g. suggestion skipped)
        con.execute("UPDATE people SET status='replied', updated_at=? WHERE id=?", (db.now(), person["id"]))
        thread_text = "\n---\n".join(f"From: {m['from']}\nSubject: {m['subject']}\n\n{m['text'][:3000]}" for m in msgs)
        d = compose.reply(thread_text, person["id"], p, run_id, timeout_s=240, kind=person["kind"])
        add_draft(con, person, d, type_="reply", thread_id=person["tid"], in_reply_to=last["message_id"])
        say("replies", f"{person['name']} ({person['org']}) replied! Suggested response drafted. Review in the app.",
            data={"person_id": person["id"]})
        n += 1
    return n


def draft_followups(con, run_id: str, days: int, say) -> int:
    """One follow-up, `days` after the first email, only if no reply. Never a second one."""
    if not gmail.connected():
        return 0
    p, n = cv.load_profile(), 0
    cutoff = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
    rows = con.execute("""SELECT o.* FROM outreach o JOIN people pe ON pe.id=o.person_id
                          WHERE o.type='initial' AND o.status='sent' AND o.sent_at <= ? AND pe.status='sent'
                          AND pe.channel='email'
                          AND NOT EXISTS (SELECT 1 FROM outreach f WHERE f.person_id=o.person_id AND f.type='follow_up')""",
                       (cutoff,)).fetchall()
    for o in rows:
        msgs = gmail.thread(o["gmail_thread_id"])
        person = _person(con, o["person_id"])
        d = compose.followup(o, p, run_id, days, timeout_s=180, kind=person["kind"])
        add_draft(con, person, d, type_="follow_up", thread_id=o["gmail_thread_id"],
                  in_reply_to=msgs[-1]["message_id"] if msgs else None)
        say("followups", f"Follow-up drafted for {person['name']} (no reply in {days} days).")
        n += 1
    return n


def say_fn(con, run_id):
    return lambda task, msg, level="info", data=None: notify(con, run_id, task, msg, level, data)
