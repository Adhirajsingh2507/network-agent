"""Offline checks (no network, no Claude). Run: .venv/bin/python tests/test_offline.py"""
import os
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path

os.environ["NA_DB"] = str(Path(tempfile.mkdtemp()) / "t.db")
os.environ["NA_PROFILE_DIR"] = str(Path(__file__).resolve().parent.parent / "examples/profile")  # never your real one
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import claude, db, infomd  # noqa: E402
from agent.run import Candidate, Evidence, region_for, verify  # noqa: E402
from agent.tools import check_url, emails_on_page  # noqa: E402

# email extraction incl. German obfuscation styles
assert emails_on_page('<a href="mailto:Jane.Doe@TU-Berlin.de">x</a>') == {"jane.doe@tu-berlin.de"}
assert "max.muster@uni-bonn.de" in emails_on_page("max.muster [at] uni-bonn [dot] de")
assert "a.b@kit.edu" in emails_on_page("a.b(at)kit.edu")
assert not emails_on_page("logo@2x.png")

# SSRF / LinkedIn guard
assert check_url("file:///etc/passwd")
assert check_url("http://127.0.0.1:8000/")
assert "blocked" in check_url("https://www.linkedin.com/in/someone")

# all prompts fill completely
for name in ("find_industry", "find_advisor"):
    assert "the Netherlands" in claude.prompt(name, today="2026-11-10", max="1", profile={}, exclude=[])
claude.prompt("find_client", today="x", max="1", profile={}, exclude=[], region="x", business_types="x", avoid_countries="x")
claude.prompt("write_client", research=False, today="x", person={}, profile={}, hook="x", work="x")
claude.prompt("reply", research=False, today="x", thread="x", facts={})
claude.prompt("followup", research=False, today="x", days="7", sent_at="x", subject="x", body="x", facts={})

# verification rejects unseen sources, duplicates, do-not-contact
con = db.connect()
db.mark_seen(con, "R1", ["https://lab.example/hook", "https://lab.example/a", "https://lab.example/b",
                         "https://linkedin.com/in/real"])
base = dict(name="Ada L", role="Prof", org="TU X", location="Berlin", fit_score=90, why="w", hook="h",
            hook_url="https://lab.example/hook", extra="e",
            evidence=[Evidence(claim="c", source_url="https://lab.example/a"),
                      Evidence(claim="c", source_url="https://lab.example/b/")])
dnc = [{"name": "Jane Placeholder", "org": "Example University"}]
assert verify(con, "R1", "advisor", Candidate(**base | {"name": "Prof. Jane Placeholder"}), dnc) == "on do-not-contact list"
assert verify(con, "R1", "advisor", Candidate(**base), dnc) == "no published email"
assert verify(con, "R1", "advisor", Candidate(**base, channel="linkedin_note",
              linkedin_url="https://linkedin.com/in/real"), dnc) == "linkedin_note only allowed for industry"
c = Candidate(**base, channel="linkedin_note", linkedin_url="https://linkedin.com/in/FAKE")
assert verify(con, "R1", "industry", c, dnc) == "linkedin_note without a verified LinkedIn URL"
ok = Candidate(**base, channel="linkedin_note", linkedin_url="https://www.linkedin.com/in/real/")
assert verify(con, "R1", "industry", ok, dnc) is None
bad_ev = Candidate(**base | {"evidence": [Evidence(claim="c", source_url="https://made.up/x")]},
                   channel="linkedin_note", linkedin_url="https://linkedin.com/in/real")
assert verify(con, "R1", "industry", bad_ev, dnc) == "fewer than 2 verified evidence sources"

# clients: one contact per business, no avoided countries, one region per day
con.execute("INSERT INTO people (id, kind, name, org, created_at, updated_at) VALUES ('CLI-1','client','Bo','Bo Gifts','t','t')")
shop = lambda **k: Candidate(**base | {"location": "Austin, United States"} | k)
assert verify(con, "R1", "client", shop(org="bo gifts"), dnc, ["Germany"]) == "duplicate business"
assert "avoid_countries" in verify(con, "R1", "client", shop(location="Bonn, Germany"), dnc, ["Germany"])
assert verify(con, "R1", "client", shop(), dnc, ["Germany"]) == "no published email"
assert [region_for(["a", "b", "a", "c"], date.fromordinal(n)) for n in range(4, 8)] == ["a", "b", "a", "c"]

# a database made before clients existed is upgraded without losing rows or links
old = sqlite3.connect(Path(tempfile.mkdtemp()) / "old.db", isolation_level=None)
old_path = old.execute("PRAGMA database_list").fetchone()[2]
old.executescript(db.SCHEMA.replace(",'client'))", "))"))
old.execute("INSERT INTO people (id, kind, name, org, created_at, updated_at) VALUES ('PROF-1','professor','P','U','t','t')")
old.execute("INSERT INTO outreach (person_id, type, created_at) VALUES ('PROF-1','initial','t')")
old.close()
real, db.DB_PATH = db.DB_PATH, Path(old_path)
for _ in range(2):  # second connect must be a no-op
    up = db.connect()
    assert up.execute("SELECT count(*) FROM people JOIN outreach ON person_id=people.id").fetchone()[0] == 1
    assert not up.execute("PRAGMA foreign_key_check").fetchall()
    assert up.execute("PRAGMA foreign_keys").fetchone()[0] == 1
up.execute("INSERT INTO people (id, kind, name, org, created_at, updated_at) VALUES ('CLI-1','client','B','S','t','t')")
db.DB_PATH = real

# search cap
db.set_setting(con, "search_monthly_quota", 62)  # -> 2/day
assert db.take_search(con) and db.take_search(con) and not db.take_search(con)

# info.md renders and escapes pipes
con.execute("INSERT INTO people (id, kind, name, role, org, channel, linkedin_url, why, created_at, updated_at) "
            "VALUES ('IND-1','industry','A|B','r','o','linkedin_note','https://linkedin.com/in/real','x|y','t','t')")
md = infomd.render(con)
assert "| A\\|B |" in md and "x\\|y" in md and "[profile](https://linkedin.com/in/real)" in md

print("ok")
