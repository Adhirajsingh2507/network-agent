"""Render info.md (tables) from SQLite. Atomic write."""
import os
from datetime import datetime

from agent import db

PATH = db.ROOT / "info.md"


class Raw(str):
    """Already-escaped markdown (e.g. a link)."""


def cell(v) -> str:
    if isinstance(v, Raw):
        return v
    return "" if v is None else str(v).replace("|", "\\|").replace("\n", " ").strip()


def link(text, url) -> str:
    return Raw(f"[{cell(text)}]({cell(url).replace(')', '%29')})" if url else cell(text))


def table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def contact(r) -> str:
    if r["channel"] == "linkedin_note":
        return Raw("LinkedIn note: " + link("profile", r["linkedin_url"]))
    return link(r["email"], r["email_source_url"])


def last_sent(con, pid):
    r = con.execute("SELECT sent_at FROM outreach WHERE person_id=? AND sent_at IS NOT NULL "
                    "ORDER BY sent_at DESC LIMIT 1", (pid,)).fetchone()
    return r["sent_at"][:10] if r else ""


def render(con) -> str:
    people = lambda kind: con.execute("SELECT * FROM people WHERE kind=? ORDER BY created_at DESC", (kind,)).fetchall()
    last = con.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 1").fetchone()
    parts = [
        "# Networking Ledger",
        f"Last updated: {datetime.now():%Y-%m-%d %H:%M} · Last run: "
        + (f"`{last['id']}` ({last['status']})" if last else "none yet"),
        "## Industry professionals",
        table(["ID", "Name", "Role", "Company", "Location", "Fit", "Why relevant", "Hook", "Contact", "Status", "Sent"],
              [[r["id"], link(r["name"], r["profile_url"]), r["role"], r["org"], r["location"], r["fit_score"],
                r["why"], link(r["hook"], r["hook_url"]), contact(r), r["status"], last_sent(con, r["id"])]
               for r in people("industry")]),
        "## Clients",
        table(["ID", "Name", "Role", "Business", "Location", "Fit", "Details", "Hook", "Contact", "Status", "Sent"],
              [[r["id"], link(r["name"], r["profile_url"]), r["role"], r["org"], r["location"], r["fit_score"],
                r["extra"], link(r["hook"], r["hook_url"]), contact(r), r["status"], last_sent(con, r["id"])]
               for r in people("client")]),
        "## Universities: advisors",
        table(["ID", "Name", "Office", "University", "Programme", "Contact", "Status", "Sent"],
              [[r["id"], link(r["name"], r["profile_url"]), r["role"], r["org"], r["extra"], contact(r),
                r["status"], last_sent(con, r["id"])] for r in people("advisor")]),
        "## Universities: professors (no longer searched)",
        table(["ID", "Name", "Chair / Group", "University", "Fit", "Research overlap", "Hook", "Contact", "Status", "Sent"],
              [[r["id"], link(r["name"], r["profile_url"]), r["role"], r["org"], r["fit_score"], r["extra"],
                link(r["hook"], r["hook_url"]), contact(r), r["status"], last_sent(con, r["id"])]
               for r in people("professor")]),
        "## Outreach log",
        table(["Date", "ID", "Type", "Subject", "Status"],
              [[(r["sent_at"] or r["created_at"])[:10], r["person_id"], r["type"], r["subject"], r["status"]]
               for r in con.execute("SELECT * FROM outreach ORDER BY created_at DESC")]),
        "## Runs",
        table(["Run", "Started", "Finished", "Status", "Clients", "Industry", "Advisors"],
              [[r["id"], r["started"][:16].replace("T", " "), (r["finished"] or "")[11:16], r["status"],
                *[con.execute("SELECT count(*) FROM people WHERE run_id=? AND kind=?", (r["id"], k)).fetchone()[0]
                  for k in ("client", "industry", "advisor")]]
               for r in con.execute("SELECT * FROM runs ORDER BY started DESC LIMIT 30")]),
        "## Rejected",
        table(["Name", "Organisation", "Reason", "Date"],
              [[r["name"], r["org"], r["reason"], r["created_at"][:10]]
               for r in con.execute("SELECT * FROM rejected ORDER BY created_at DESC LIMIT 50")]),
    ]
    return "\n\n".join(parts) + "\n"


def write(con) -> None:
    tmp = PATH.with_suffix(".md.tmp")
    tmp.write_text(render(con))
    os.replace(tmp, PATH)
