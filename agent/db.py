"""SQLite store: the source of truth. info.md is rendered from it."""
import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("NA_DB", ROOT / "data/network.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
  id TEXT PRIMARY KEY,               -- IND-20261111-1 / ADV-... / CLI-... (PROF-... = history only)
  kind TEXT NOT NULL CHECK (kind IN ('industry','advisor','professor','client')),
  name TEXT NOT NULL, role TEXT, org TEXT NOT NULL, location TEXT,
  channel TEXT NOT NULL DEFAULT 'email' CHECK (channel IN ('email','linkedin_note')),
  email TEXT UNIQUE, email_source_url TEXT,
  profile_url TEXT, linkedin_url TEXT,
  fit_score INTEGER, why TEXT, hook TEXT, hook_url TEXT, extra TEXT,  -- extra: programme / overlap
  status TEXT NOT NULL DEFAULT 'researched',
  run_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE (name, org)
);
CREATE TABLE IF NOT EXISTS evidence (
  person_id TEXT NOT NULL REFERENCES people(id), claim TEXT NOT NULL,
  source_url TEXT NOT NULL, retrieved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outreach (
  id INTEGER PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id),
  type TEXT NOT NULL CHECK (type IN ('initial','follow_up','reply')),
  subject TEXT, body TEXT, cv_path TEXT, gmail_draft_id TEXT, gmail_msg_id TEXT,
  gmail_thread_id TEXT, in_reply_to TEXT,
  status TEXT NOT NULL DEFAULT 'draft_ready',  -- draft_ready | sending | sent | skipped
  sent_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejected (
  name TEXT NOT NULL, org TEXT NOT NULL, reason TEXT, run_id TEXT, created_at TEXT NOT NULL,
  retry_after TEXT,  -- NULL = never suggest again (poor fit); a date = may be re-checked after it
  UNIQUE (name, org)
);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, started TEXT NOT NULL, finished TEXT,
  status TEXT NOT NULL DEFAULT 'running', done_tasks TEXT NOT NULL DEFAULT '[]',
  retries INTEGER NOT NULL DEFAULT 0, notes TEXT
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, run_id TEXT, task TEXT, level TEXT NOT NULL,
  message TEXT NOT NULL, ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, searches INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS seen_urls (run_id TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY (run_id, url));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices (token TEXT PRIMARY KEY, created_at TEXT NOT NULL);
"""

DEFAULTS = {
    "paused": False,
    "industry_max": 2,
    "advisor_max": 1,
    "client_max": 3,
    "fit_min": 75,
    "search_monthly_quota": 1000,   # Tavily free tier: 1000 credits/mo (basic search = 1); daily cap = quota // 31
    "max_runtime_min": 60,
    "follow_up_days": 7,
}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30, isolation_level=None)  # autocommit; use `with tx(con)`
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    # CREATE IF NOT EXISTS never alters an existing table: add columns introduced after a DB was created.
    if "in_reply_to" not in {r["name"] for r in con.execute("PRAGMA table_info(outreach)")}:
        con.execute("ALTER TABLE outreach ADD COLUMN in_reply_to TEXT")
    if "retry_after" not in {r["name"] for r in con.execute("PRAGMA table_info(rejected)")}:
        con.execute("ALTER TABLE rejected ADD COLUMN retry_after TEXT")
    _allow_clients(con)
    return con


def _allow_clients(con) -> None:
    """Databases created before 'client' existed: SQLite cannot alter a CHECK, so rebuild `people` once."""
    old = "('industry','advisor','professor')"
    sql = lambda: con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='people'").fetchone()[0]
    if old not in sql():
        return
    con.execute("PRAGMA foreign_keys=OFF")  # no effect inside a transaction, so set it first
    try:
        with tx(con):
            if old in (s := sql()):  # re-check: another process may have just done it
                con.execute(s.replace("CREATE TABLE people", "CREATE TABLE people_new", 1)
                            .replace(old, "('industry','advisor','professor','client')"))
                con.execute("INSERT INTO people_new SELECT * FROM people")
                con.execute("DROP TABLE people")
                con.execute("ALTER TABLE people_new RENAME TO people")
    finally:
        con.execute("PRAGMA foreign_keys=ON")


class tx:
    """`with tx(con):` -> one atomic transaction."""
    def __init__(self, con): self.con = con
    def __enter__(self): self.con.execute("BEGIN IMMEDIATE"); return self.con
    def __exit__(self, exc, *_): self.con.execute("ROLLBACK" if exc else "COMMIT")


def get_settings(con) -> dict:
    s = dict(DEFAULTS)
    s.update({r["key"]: json.loads(r["value"]) for r in con.execute("SELECT key, value FROM settings")})
    return s


def set_setting(con, key: str, value) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    con.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))


def event(con, run_id: str | None, task: str, message: str, level: str = "info") -> int:
    cur = con.execute("INSERT INTO events (run_id, task, level, message, ts) VALUES (?,?,?,?,?)",
                      (run_id, task, level, message, now()))
    return cur.lastrowid


def searches_today(con) -> int:
    r = con.execute("SELECT searches FROM usage WHERE day=?", (date.today().isoformat(),)).fetchone()
    return r["searches"] if r else 0


def take_search(con) -> bool:
    """Atomically consume one search from today's cap. False when the cap is reached."""
    cap = get_settings(con)["search_monthly_quota"] // 31
    with tx(con):
        if searches_today(con) >= cap:
            return False
        con.execute("INSERT INTO usage VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET searches=searches+1",
                    (date.today().isoformat(),))
    return True


def norm_url(url: str) -> str:
    u = url.strip().lower().split("#")[0]
    return u.removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")


def mark_seen(con, run_id: str | None, urls: list[str]) -> None:
    con.executemany("INSERT OR IGNORE INTO seen_urls VALUES (?, ?)", [(run_id or "", norm_url(u)) for u in urls])


def was_seen(con, run_id: str, url: str) -> bool:
    return con.execute("SELECT 1 FROM seen_urls WHERE run_id=? AND url=?",
                       (run_id, norm_url(url))).fetchone() is not None


def known_people(con) -> list[str]:
    """'Name (Org)' for everyone already found, or rejected and not yet due for a retry, so Claude skips them."""
    rows = con.execute("SELECT name, org FROM people UNION SELECT name, org FROM rejected "
                       "WHERE retry_after IS NULL OR retry_after > date('now', 'localtime')").fetchall()
    return [f"{r['name']} ({r['org']})" for r in rows]
