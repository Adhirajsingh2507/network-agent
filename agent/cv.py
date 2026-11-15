"""Render a (tailored) one-page CV PDF from profile/profile.yaml + agent/templates/cv.html.

Tailoring is a dict produced by Claude that may only reference fact ids:
    {"summary": "...", "projects": [{"id": "proj1", "bullets": ["proj1.core", ...]}, ...]}
Anything not in the profile is rejected.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import os

import jinja2
import yaml

ROOT = Path(__file__).resolve().parent.parent
PROFILE_DIR = Path(os.environ.get("NA_PROFILE_DIR") or ROOT / "profile")  # your private files (git-ignored)
TEMPLATES = ROOT / "agent/templates"
CHROME = "google-chrome"
MAX_SUMMARY_CHARS = 520  # ponytail: keeps the PDF to one page; page check below is the real guard


class TailoringError(ValueError):
    pass


def load_profile() -> dict:
    f = PROFILE_DIR / "profile.yaml"
    if not f.exists():
        raise FileNotFoundError(f"Missing {f}. Start from the example: cp -r examples/profile profile")
    p = yaml.safe_load(f.read_text())
    p.setdefault("attachments", [])
    p.setdefault("do_not_contact", [])
    p.setdefault("awards", [])
    return p


def cv_filename(p: dict) -> str:
    return re.sub(r"\W+", "_", p["identity"]["name"]).strip("_") + "_CV.pdf"


def default_tailoring(p: dict) -> dict:
    """Master CV: the first two projects in profile.yaml, first bullet each."""
    return {"summary": p["summary"].strip(),
            "projects": [{"id": x["id"], "bullets": [x["bullets"][0]["id"]]} for x in p["projects"][:2]]}


def resolve(p: dict, t: dict) -> tuple[str, list[dict]]:
    """Validate tailoring against the profile; return (summary, projects-to-render)."""
    summary = (t.get("summary") or p["summary"]).strip()
    if len(summary) > MAX_SUMMARY_CHARS:
        raise TailoringError(f"summary too long ({len(summary)} chars)")
    by_id = {pr["id"]: pr for pr in p["projects"]}
    out = []
    for sel in t.get("projects") or []:
        pr = by_id.get(sel.get("id"))
        if pr is None:
            raise TailoringError(f"unknown project id: {sel.get('id')!r}")
        bullets = {b["id"]: b for b in pr["bullets"]}
        chosen = [bullets.get(bid) for bid in sel.get("bullets") or [pr["bullets"][0]["id"]]]
        if None in chosen:
            raise TailoringError(f"unknown bullet id in {pr['id']}: {sel.get('bullets')}")
        out.append({**pr, "bullets": chosen})
    if not out:
        raise TailoringError("no projects selected")
    return summary, out


def render_html(p: dict, t: dict) -> str:
    summary, projects = resolve(p, t)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    return env.get_template("cv.html").render(p=p, summary=summary, projects=projects,
                                              base=TEMPLATES.as_uri())


def page_count(pdf: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf.read_bytes()))


def _print(html: str, out: Path) -> int:
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(html)
    try:
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--print-to-pdf={out}",
                        Path(f.name).as_uri()],
                       check=True, capture_output=True, timeout=60)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return page_count(out)


def trim(t: dict) -> dict | None:
    """Drop the least relevant content (lists are ordered most-relevant first):
    last extra bullet of the last project that has >1, else the last project."""
    projects = [dict(pr, bullets=list(pr.get("bullets") or [])) for pr in t["projects"]]
    for pr in reversed(projects):
        if len(pr["bullets"]) > 1:
            pr["bullets"].pop()
            return {**t, "projects": projects}
    if len(projects) > 1:
        return {**t, "projects": projects[:-1]}
    return None


def render_pdf(out: Path, tailoring: dict | None = None) -> tuple[Path, dict]:
    """Strict one page: trims until it fits. Returns (pdf, tailoring actually used)."""
    p = load_profile()
    t = tailoring or default_tailoring(p)
    resolve(p, t)  # validate before any trimming
    out.parent.mkdir(parents=True, exist_ok=True)
    while True:
        if _print(render_html(p, t), out) == 1:
            return out, t
        t = trim(t)
        if t is None:
            raise TailoringError("cannot fit CV on one page even with one project")


if __name__ == "__main__":
    # Self-check: master CV renders to one page; bad ids are rejected.
    p = load_profile()
    first = p["projects"][0]["id"]
    for bad in ({"projects": [{"id": "nope"}]},
                {"projects": [{"id": first, "bullets": [first + ".fake"]}]},
                {"summary": "x" * 600, "projects": [{"id": first}]}):
        try:
            resolve(p, bad)
        except TailoringError:
            continue
        sys.exit(f"FAIL: accepted invalid tailoring {bad}")
    assert trim({"projects": [{"id": "a", "bullets": [1, 2]}, {"id": "b", "bullets": [1]}]}) \
        == {"projects": [{"id": "a", "bullets": [1]}, {"id": "b", "bullets": [1]}]}
    assert trim({"projects": [{"id": "a", "bullets": [1]}, {"id": "b", "bullets": [1]}]}) \
        == {"projects": [{"id": "a", "bullets": [1]}]}
    assert trim({"projects": [{"id": "a", "bullets": [1]}]}) is None
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/outbox"
    master, used = render_pdf(out_dir / "master_cv.pdf")
    assert used == default_tailoring(p), "master CV must fit without trimming"
    # Overflow case: everything selected must trim down to one page.
    full = {"projects": [{"id": pr["id"], "bullets": [b["id"] for b in pr["bullets"]]}
                         for pr in p["projects"]]}
    big, used = render_pdf(out_dir / "full_cv.pdf", full)
    print(f"ok: {master}\nok: {big} kept {[(x['id'], len(x['bullets'])) for x in used['projects']]}")
