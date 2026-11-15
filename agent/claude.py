"""Run one headless Claude task (Pro subscription) with only our search/fetch tools.

Isolated from the user's personal setup: no user settings/plugins/hooks, no built-in
tools, no session persistence. Output is forced into a JSON schema and validated.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from agent import cv, db

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = Path(__file__).resolve().parent / "prompts"
MODEL = os.environ.get("NA_MODEL", "haiku")
T = TypeVar("T", bound=BaseModel)


class ClaudeError(RuntimeError):
    pass


class UsageLimit(ClaudeError):
    def __init__(self, msg: str, reset: datetime | None):
        super().__init__(msg)
        self.reset = reset


def parse_reset(text: str, now: datetime | None = None) -> datetime | None:
    """Reset time from Claude's limit message: 'limit reached|1762765200' or 'resets 3pm' / 'resets 3:30pm'."""
    now = now or datetime.now().astimezone()
    if m := re.search(r"\|(\d{10})\b", text):
        return datetime.fromtimestamp(int(m.group(1))).astimezone()
    if m := re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.I):
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        t = now.replace(hour=h, minute=int(m.group(2) or 0), second=0, microsecond=0)
        return t if t > now else t + timedelta(days=1)
    return None


def is_limit(text: str) -> bool:
    return bool(re.search(r"usage limit|hit your limit|rate limit|limit reached|out of (extra )?usage", text, re.I))


WRITER = ("You write short, honest, specific emails for {{name}} ({{headline}}, based in {{location}}). "
          "Never invent facts. Today is {{today}}.")
GOAL_REQUIRED = ("country", "study", "intake", "institutions", "programme_language", "tuition",
                 "research_fields", "industry_fields", "industry_regions", "industry_asks")
GOAL_DEFAULTS = {
    "programme_sources": "official university pages and national study-programme databases",
    "advisor_offices": "the programme's student advisor, the central student advisory office, or the International Office",
    "professor_ask": "advice, or a future path into their group (student assistant roles, student projects)",
}


def profile_vars(p: dict) -> dict:
    """Everything about the user that prompts may reference, taken from profile.yaml."""
    g = p["goal"]
    if missing := [k for k in GOAL_REQUIRED if not g.get(k)]:
        raise KeyError(f"profile.yaml goal is missing: {', '.join(missing)} (see examples/profile/profile.yaml)")
    text = lambda v: ", ".join(map(str, v)) if isinstance(v, list) else str(v)
    name = p["identity"]["name"]
    return {"name": name, "first_name": name.split()[0], "headline": p["identity"]["headline"],
            "location": p["identity"]["location"], "project_names": ", ".join(x["name"] for x in p["projects"]),
            **{k: text(g.get(k) or GOAL_DEFAULTS.get(k, "")) for k in (*GOAL_REQUIRED, *GOAL_DEFAULTS)}}


def prompt(name: str, research: bool = True, **vars) -> str:
    head = (PROMPTS / "_rules.md").read_text() if research else WRITER
    text = head + "\n\n" + (PROMPTS / f"{name}.md").read_text()
    for k, v in {**profile_vars(cv.load_profile()), **vars}.items():
        text = text.replace("{{" + k + "}}", v if isinstance(v, str) else json.dumps(v, indent=1, ensure_ascii=False))
    if left := re.findall(r"\{\{(\w+)\}\}", text):
        raise KeyError(f"prompt {name}: unfilled {left}")
    return text


def ask(text: str, schema: type[T], *, run_id: str, task: str, timeout_s: float,
        max_turns: int = 30, tools: bool = True) -> T:
    mcp = {"mcpServers": {"net": {
        "command": sys.executable, "args": ["-m", "agent.tools"],
        "env": {"TAVILY_API_KEY": os.environ.get("TAVILY_API_KEY", ""), "NA_DB": str(db.DB_PATH),
                "NA_RUN_ID": run_id, "NA_TASK": task, "PYTHONPATH": str(ROOT)}}}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(mcp if tools else {"mcpServers": {}}, f)
    cmd = ["claude", "-p", text, "--model", MODEL, "--output-format", "json",
           "--json-schema", json.dumps(schema.model_json_schema()),
           "--mcp-config", f.name, "--strict-mcp-config", "--tools", "",
           "--setting-sources", "project", "--no-session-persistence",
           "--disable-slash-commands", "--max-turns", str(max_turns)]
    if tools:
        cmd += ["--allowedTools", "mcp__net__search,mcp__net__fetch"]
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=max(30, timeout_s))
    except subprocess.TimeoutExpired:
        raise ClaudeError(f"{task}: timed out after {timeout_s:.0f}s")
    finally:
        Path(f.name).unlink(missing_ok=True)
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        msg = (p.stdout + p.stderr).strip()[-500:]
        if is_limit(msg):
            raise UsageLimit(msg, parse_reset(msg))
        raise ClaudeError(f"{task}: bad CLI output: {msg}")
    if out.get("is_error") or out.get("subtype") != "success":
        msg = str(out.get("result") or out.get("subtype"))
        if is_limit(msg) or out.get("api_error_status") == 429:
            raise UsageLimit(msg, parse_reset(msg))
        raise ClaudeError(f"{task}: {msg[:500]}")
    try:
        return schema.model_validate(out.get("structured_output") or json.loads(out["result"]))
    except (ValidationError, json.JSONDecodeError) as e:
        raise ClaudeError(f"{task}: output failed validation: {e}") from e


if __name__ == "__main__":
    base = datetime(2026, 11, 10, 9, 30).astimezone()
    assert parse_reset("Claude AI usage limit reached|1762765200") is not None
    assert parse_reset("You've hit your limit · resets 3pm (Europe/Berlin)", base).hour == 15
    assert parse_reset("resets 2:30am", base).day == 11
    assert parse_reset("something else") is None
    assert is_limit("You've hit your limit") and not is_limit("all good")
    print("ok")
