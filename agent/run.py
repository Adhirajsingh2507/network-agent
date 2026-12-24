"""Daily run controller: ordered tasks, 60-min deadline, resumable after a usage limit."""
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from agent import claude, compose, cv, db, gmail, infomd, outbox, push
from agent.tools import emails_on_page, fetch_page

LOCK = db.ROOT / "data/run.lock"
PREFIX = {"industry": "IND", "advisor": "ADV", "client": "CLI"}
TASK_MINUTES = {"find_industry": 20, "find_advisor": 12, "find_client": 20}


# ---------- Claude output schema ----------
class Evidence(BaseModel):
    claim: str
    source_url: str


class Candidate(BaseModel):
    name: str
    role: str
    org: str
    location: str
    channel: Literal["email", "linkedin_note"] = "email"
    email: str | None = None
    email_source_url: str | None = None
    profile_url: str | None = None
    linkedin_url: str | None = None
    fit_score: int = Field(ge=0, le=100)
    why: str
    hook: str
    hook_url: str
    extra: str
    evidence: list[Evidence]


class Rejected(BaseModel):
    name: str
    org: str
    reason: str
    retry: bool = False  # good fit, blocked by something fixable (e.g. no email found yet)


RETRY_DAYS = 30
# verify() reasons that say nothing about fit: the person may be re-checked after RETRY_DAYS.
RETRYABLE = ("linkedin_note", "no published email", "email source unreachable", "email not found",
             "hook URL not seen", "fewer than 2 verified")


class Found(BaseModel):
    candidates: list[Candidate]
    rejected: list[Rejected] = []
    notes: str = ""


# ---------- verification (deterministic; Claude is not trusted) ----------
def verify(con, run_id: str, kind: str, c: Candidate, dnc: list[dict], avoid: list[str] = ()) -> str | None:
    """Return a rejection reason, or None if the candidate passes. May clear an unverified linkedin_url."""
    if any(d["name"].lower() in c.name.lower() for d in dnc):
        return "on do-not-contact list"
    if con.execute("SELECT 1 FROM people WHERE lower(name)=lower(?) AND lower(org)=lower(?)",
                   (c.name, c.org)).fetchone():
        return "duplicate (already in ledger)"
    if kind == "client":
        if con.execute("SELECT 1 FROM people WHERE kind='client' AND lower(org)=lower(?)", (c.org,)).fetchone():
            return "duplicate business"
        if bad := next((a for a in avoid if a.lower() in c.location.lower()), None):
            return f"in {bad} (avoid_countries)"
    if c.linkedin_url and not ("linkedin.com/in/" in c.linkedin_url and db.was_seen(con, run_id, c.linkedin_url)):
        c.linkedin_url = None  # never keep a LinkedIn URL we did not see in search results
    if c.channel == "linkedin_note":
        if kind != "industry":
            return "linkedin_note only allowed for industry"
        if not c.linkedin_url:
            return "linkedin_note without a verified LinkedIn URL"
        c.email = c.email_source_url = None
    else:
        if not (c.email and c.email_source_url):
            return "no published email"
        c.email = c.email.strip().lower()
        if con.execute("SELECT 1 FROM people WHERE email=?", (c.email,)).fetchone():
            return "duplicate email"
        try:
            _, html = fetch_page(c.email_source_url)
        except Exception as e:
            return f"email source unreachable ({e})"
        if c.email not in emails_on_page(html):
            return "email not found on its source page"
    if not db.was_seen(con, run_id, c.hook_url):
        return "hook URL not seen in research"
    if sum(db.was_seen(con, run_id, e.source_url) for e in c.evidence) < 2:
        return "fewer than 2 verified evidence sources"
    return None


# ---------- profile slices for prompts ----------
def region_for(regions: list[str], day: date) -> str:
    """One region per day, in order. Repeat a region in profile.yaml to visit it more often."""
    return regions[day.toordinal() % len(regions)]


def profile_for(kind: str, p: dict) -> dict:
    if kind == "client":
        return compose.client_facts(p)
    out = {
        "name": p["identity"]["name"], "location": p["identity"]["location"],
        "goal": p["goal"], "links": p["links"],
        "experience": [{"role": e["role"], "org": e["org"], "dates": e["dates"],
                        "bullets": [b["text"] for b in e["bullets"]]} for e in p["experience"]],
        "education": [e["degree"] + ", " + e["org"] for e in p["education"]],
        "projects": [{"name": x["name"], "title": x["title"], "repo": x["repo"],
                      "facts": [b["text"] for b in x["bullets"]]} for x in p["projects"]],
        "awards": [a["title"] + " (" + a["org"] + ")" for a in p["awards"]],
    }
    if kind == "advisor":
        out["advisor_context"] = p["advisor_context"]
    return out


# ---------- tasks ----------
class Ctx:
    def __init__(self, con, run_id: str, deadline: float):
        self.con, self.run_id, self.deadline = con, run_id, deadline
        self.p = cv.load_profile()
        self.s = db.get_settings(con)
        self.found: dict[str, list[str]] = {}

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def say(self, task: str, msg: str, level: str = "info", data: dict | None = None) -> None:
        push.notify(self.con, self.run_id, task, msg, level, data)


def t_preflight(x: Ctx) -> None:
    if not os.environ.get("TAVILY_API_KEY"):
        raise RuntimeError("TAVILY_API_KEY missing in .env")
    if gmail.connected():
        try:
            gmail.profile_email()
        except Exception as e:  # expired/revoked login: keep going, drafts stay in the app
            x.say("preflight", f"Gmail problem: {e}", "error")
    cap = x.s["search_monthly_quota"] // 31
    x.say("preflight", f"Ready. {len(db.known_people(x.con))} people in ledger; "
                       f"searches today {db.searches_today(x.con)}/{cap}; {x.left() / 60:.0f} min budget.")


def find(x: Ctx, kind: str) -> None:
    task = f"find_{kind}"
    n = x.s[f"{kind}_max"]
    if n <= 0:
        return x.say(task, "Skipped (target is 0).")
    clients = x.p.get("clients")
    if kind == "client" and not clients:
        return x.say(task, "Skipped: no `clients` section in profile.yaml.")
    timeout = min(TASK_MINUTES[task] * 60, x.left() - 180)
    if timeout < 120:
        return x.say(task, "Skipped: not enough time left in the 1-hour budget.", "warn")
    x.say(task, f"Searching for up to {n} {kind} contact(s)…")
    dnc = x.p.get("do_not_contact", [])
    vars = {"today": date.today().isoformat(), "max": str(n), "profile": profile_for(kind, x.p),
            "exclude": db.known_people(x.con) + [f"{d['name']} ({d['org']})" for d in dnc] or ["(none yet)"]}
    avoid = []
    if kind == "client":
        avoid = clients.get("avoid_countries", [])
        vars |= {"region": region_for(clients["regions"], date.today()), "avoid_countries": ", ".join(avoid) or "(none)",
                 "business_types": ", ".join(clients["business_types"])}
    out = claude.ask(claude.prompt(task, **vars), Found, run_id=x.run_id, task=task, timeout_s=timeout)

    accepted, rejected = [], []
    for c in sorted(out.candidates, key=lambda c: -c.fit_score):
        reason = (f"fit {c.fit_score} < {x.s['fit_min']}" if c.fit_score < x.s["fit_min"]
                  else "over today's target" if len(accepted) >= n
                  else verify(x.con, x.run_id, kind, c, dnc, avoid))
        if reason:
            rejected.append((c.name, c.org, reason))
            continue
        save_person(x, kind, c)
        accepted.append(f"{c.name} ({c.org}, fit {c.fit_score}{', LinkedIn note' if c.channel == 'linkedin_note' else ''})")
    rejected = [(nm, org, why, why.startswith(RETRYABLE)) for nm, org, why in rejected]
    rejected += [(r.name, r.org, r.reason, r.retry) for r in out.rejected]
    retry_on = (date.today() + timedelta(days=RETRY_DAYS)).isoformat()
    x.con.executemany("INSERT OR REPLACE INTO rejected (name, org, reason, run_id, created_at, retry_after) "
                      "VALUES (?,?,?,?,?,?)",
                      [(nm, org, why, x.run_id, db.now(), retry_on if retry else None)
                       for nm, org, why, retry in rejected if not why.startswith("over today")])
    x.found[kind] = accepted
    x.say(task, (f"Found {len(accepted)}: " + "; ".join(accepted) if accepted else "No one met the bar today.")
          + (f" Rejected {len(rejected)}." if rejected else ""), "info" if accepted else "warn")


def save_person(x: Ctx, kind: str, c: Candidate) -> None:
    day = date.today().strftime("%Y%m%d")
    with db.tx(x.con):
        k = x.con.execute("SELECT count(*) FROM people WHERE id LIKE ?", (f"{PREFIX[kind]}-{day}-%",)).fetchone()[0]
        pid = f"{PREFIX[kind]}-{day}-{k + 1}"
        x.con.execute(
            """INSERT INTO people (id, kind, name, role, org, location, channel, email, email_source_url,
               profile_url, linkedin_url, fit_score, why, hook, hook_url, extra, status, run_id, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'researched',?,?,?)""",
            (pid, kind, c.name, c.role, c.org, c.location, c.channel, c.email, c.email_source_url,
             c.profile_url, c.linkedin_url, c.fit_score, c.why, c.hook, c.hook_url, c.extra,
             x.run_id, db.now(), db.now()))
        x.con.executemany("INSERT INTO evidence VALUES (?,?,?,?)",
                          [(pid, e.claim, e.source_url, db.now()) for e in c.evidence
                           if db.was_seen(x.con, x.run_id, e.source_url)])


def t_draft(x: Ctx) -> None:
    if not gmail.connected():
        x.say("draft", "Gmail not connected: drafts are kept in the app and go to Gmail when you approve.", "warn")
    n = outbox.draft_initials(x.con, x.run_id, x.left, x.say)
    if n == 0:
        x.say("draft", "Nothing new to draft.")


def t_replies(x: Ctx) -> None:
    n = outbox.check_replies(x.con, x.run_id, x.say)
    f = outbox.draft_followups(x.con, x.run_id, x.s["follow_up_days"], x.say)
    x.say("replies", f"Checked inbox: {n} new repl{'y' if n == 1 else 'ies'}, {f} follow-up(s) drafted."
          if gmail.connected() else "Skipped reply check: Gmail not connected.", "info" if gmail.connected() else "warn")


def t_info(x: Ctx) -> None:
    infomd.write(x.con)  # local only: it names real people, so it is git-ignored and never pushed
    x.say("info_md", "info.md updated.")


TASKS = [("preflight", t_preflight),
         ("replies", t_replies),
         ("find_client", lambda x: find(x, "client")),
         ("find_industry", lambda x: find(x, "industry")),
         ("find_advisor", lambda x: find(x, "advisor")),
         ("draft", t_draft),
         ("info_md", t_info)]


# ---------- controller ----------
def schedule_retry(x: Ctx, reset: datetime | None) -> None:
    retries = x.con.execute("SELECT retries FROM runs WHERE id=?", (x.run_id,)).fetchone()[0]
    if reset is None or retries >= 1 or reset.date() != date.today():
        return x.say("limit", "Claude usage limit hit. Saved progress; will continue at tomorrow's run.", "warn")
    when = reset + timedelta(minutes=2)
    exe = db.ROOT / ".venv/bin/network-agent"
    r = subprocess.run(["systemd-run", "--user", f"--unit=network-agent-retry-{x.run_id}",
                        f"--on-calendar={when:%Y-%m-%d %H:%M:%S}", f"--setenv=PATH={os.environ.get('PATH', '')}",
                        f"--working-directory={db.ROOT}", str(exe), "run"],
                       capture_output=True, text=True)
    if r.returncode == 0:
        x.con.execute("UPDATE runs SET retries=retries+1 WHERE id=?", (x.run_id,))
        x.say("limit", f"Claude usage limit hit. Progress saved; retrying once at {when:%H:%M}.", "warn")
    else:
        x.say("limit", f"Usage limit hit; could not schedule retry ({r.stderr.strip()[:200]}).", "error")


def pick_run(con, force: bool) -> str | None:
    """Resume today's unfinished run; skip if today's run completed (unless force)."""
    today = date.today().strftime("%Y%m%d")
    last = con.execute("SELECT id, status FROM runs WHERE id LIKE ? ORDER BY started DESC LIMIT 1",
                       (f"R-{today}%",)).fetchone()
    if last and last["status"] != "completed":
        con.execute("UPDATE runs SET status='running' WHERE id=?", (last["id"],))
        return last["id"]
    if last and not force:
        return None
    n = con.execute("SELECT count(*) FROM runs WHERE id LIKE ?", (f"R-{today}%",)).fetchone()[0]
    rid = f"R-{today}" + (f"-{n + 1}" if n else "")
    con.execute("INSERT INTO runs (id, started) VALUES (?, ?)", (rid, db.now()))
    return rid


def run(force: bool = False) -> int:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Another run is in progress.", file=sys.stderr)
        return 1
    con = db.connect()
    if db.get_settings(con)["paused"] and not force:
        db.event(con, None, "schedule", "Daily run skipped: schedule is paused.")
        return 0
    run_id = pick_run(con, force)
    if run_id is None:
        print("Today's run already completed (use --force to run again).")
        return 0
    x = Ctx(con, run_id, time.monotonic() + db.get_settings(con)["max_runtime_min"] * 60)
    done = json.loads(con.execute("SELECT done_tasks FROM runs WHERE id=?", (run_id,)).fetchone()[0])
    x.say("run", f"Run {run_id} {'resumed' if done else 'started'}.")
    status = "completed"
    for name, fn in TASKS:
        if name in done:
            continue
        try:
            fn(x)
        except claude.UsageLimit as e:
            status = "limit"
            schedule_retry(x, e.reset)
            break
        except Exception as e:  # one task failing must not kill the run
            x.say(name, f"Failed: {e}", "error")
            if name == "preflight":
                status = "failed"
                break
        done.append(name)
        con.execute("UPDATE runs SET done_tasks=? WHERE id=?", (json.dumps(done), run_id))
    con.execute("UPDATE runs SET status=?, finished=? WHERE id=?", (status, db.now(), run_id))
    infomd.write(con)
    f = x.found
    pending = con.execute("SELECT count(*) FROM outreach WHERE status='draft_ready'").fetchone()[0]
    x.say("summary", f"Run {run_id} {status}. Found: clients {len(f.get('client', []))}, "
                     f"industry {len(f.get('industry', []))}, advisors {len(f.get('advisor', []))}. "
                     f"{pending} draft(s) waiting for your approval. Searches today {db.searches_today(con)}.",
          "info" if status == "completed" else "warn", {"screen": "approve"})
    return 0 if status == "completed" else 2
