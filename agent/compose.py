"""Write emails / LinkedIn notes / follow-ups / reply suggestions, and pick CV content.

Claude writes; Python validates (length, links, no marks up front) and appends the signature.
"""
import re
from datetime import date

from pydantic import BaseModel

from agent import claude, cv, db

PURPOSE = {
    "industry": ("Build a professional connection. {first_name} is open to: {industry_asks}. Pick the ONE ask that best "
                 "fits this person (e.g. a 15-minute call for advice, or whether their team takes interns), and keep it "
                 "modest."),
    "advisor": ("{first_name} wants to start the programme named in the PERSON details ({study}, intake {intake}). Ask "
                "1-2 concrete eligibility/application questions from `advisor_context.questions` that fit this programme. "
                "You MAY state their qualifications and test/language progress from `advisor_context` in the middle of "
                "the email (not the opening). Keep the projects part to one sentence."),
}
POSTAL_TODO = "[your postal address]"  # outbox.approve refuses to send while this is in the body
NOTE_RULE = ("This person has NO public email: instead of an email, write `body` as a LinkedIn connection note of at most "
             "280 characters (greeting, the specific hook, one line about the sender's relevant project, a soft ask). "
             "Set `subject` to \"LinkedIn note\". Still fill `cv`.")
URL_RE = re.compile(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}/[^\s)>\],]*|https?://[^\s)>\],]+", re.I)


class ProjectPick(BaseModel):
    id: str
    bullets: list[str]


class Tailoring(BaseModel):
    summary: str
    projects: list[ProjectPick]


class Draft(BaseModel):
    subject: str
    body: str
    cv: Tailoring | None = None


def facts(p: dict, with_ids: bool = False) -> dict:
    return {
        "links": p["links"], "goal": p["goal"],
        "experience": [{"role": e["role"], "org": e["org"], "dates": e["dates"],
                        "facts": [b["text"] for b in e["bullets"]]} for e in p["experience"]],
        "education": [f"{e['degree']}, {e['org']} ({e['dates']})" for e in p["education"]],
        "projects": [{"id": x["id"], "name": x["name"], "title": x["title"], "repo": x["repo"],
                      **({"demo": x["demo"]} if x.get("demo") else {}),
                      "bullets": ([{"id": b["id"], "text": b["text"]} for b in x["bullets"]] if with_ids
                                  else [b["text"] for b in x["bullets"]])} for x in p["projects"]],
        "awards": [f"{a['title']} ({a['org']})" for a in p["awards"]],
        "default_profile_paragraph": p["summary"].strip(),
    }


def client_facts(p: dict) -> dict:
    c = p["clients"]
    return {"name": p["identity"]["name"], "location": p["identity"]["location"], "website": p["links"]["website"],
            "offer": c["offer"], "facts": c["facts"],
            "work": [{"name": w["name"], "about": w["about"], "link": w.get("url") or "(none yet)"} for w in c.get("work", [])]}


def work_videos(p: dict) -> list[dict]:
    """Work items sent as a video file because they have no link yet."""
    return [w for w in p["clients"].get("work", []) if w.get("video") and not w.get("url")]


def work_links(p: dict) -> list[str]:
    return [w["url"] for w in p["clients"].get("work", []) if w.get("url")]


def client_brief(p: dict) -> str:
    """The exact lines about past work that a first client email must carry."""
    lines = [f"- {w['name']}: {w['about']}. Link: {w['url']}" for w in p["clients"].get("work", []) if w.get("url")]
    lines += [f"- {w['name']}: {w['about']}. No link; a short video of the site is attached. "
              "It shows a demo catalogue, so never call it the live store." for w in work_videos(p)]
    return "\n".join(lines + [f"- Own website: {p['links']['website']}"])


def allowed_urls(p: dict, extra: list[str]) -> set[str]:
    urls = list(p["links"].values()) + extra
    for x in p["projects"]:
        urls += [x["repo"]] + ([x["demo"]] if x.get("demo") else [])
    if p.get("clients"):
        urls += work_links(p)
    return {db.norm_url(u) for u in urls if u}


def check(d: Draft, *, p: dict, note: bool, extra_urls: list[str], min_w: int, max_w: int,
          client: bool = False) -> str | None:
    words = len(d.body.split())
    if note:
        if len(d.body) > 300:
            return f"LinkedIn note is {len(d.body)} characters; max 300"
    elif not (min_w <= words <= max_w):
        return f"body has {words} words; must be {min_w}-{max_w}"
    ok = allowed_urls(p, extra_urls)
    found = {db.norm_url(u.rstrip(".,;:!?")): u for u in URL_RE.findall(d.body)}
    if bad := [u for n, u in found.items() if n not in ok]:
        return f"link not allowed: {bad[0]}"
    if client:  # first client email: every piece of work must really be shown
        if gone := [u for u in [*work_links(p), p["links"]["website"]] if db.norm_url(u) not in found]:
            return f"missing link: {', '.join(gone)}"
        for w in work_videos(p):
            if w["name"].lower() not in d.body.lower() or not re.search(r"\bvideo\b", d.body, re.I) or not says_attached(d.body):
                return f"must say that a short video of the {w['name']} site is attached"
        if not work_videos(p) and says_attached(d.body):
            return "says something is attached, but nothing is"
    if re.search(r"\b(cgpa|gpa|percent|marks)\b|%|\d\.\d\d?/10", d.body[:220], re.I):
        return "marks/grades mentioned in the opening"
    if re.search(r"\n\s*(best|kind|warm)?\s*regards|sincerely,?\s*\n", d.body, re.I):
        return "body contains a sign-off; it is added automatically"
    return None


def says_attached(body: str) -> bool:
    return bool(re.search(r"\battach", body, re.I))


def ask_checked(text: str, *, run_id: str, task: str, timeout_s: float, **check_kw) -> Draft:
    """One retry with the validation error fed back."""
    for attempt in range(2):
        d = claude.ask(text, Draft, run_id=run_id, task=task, timeout_s=timeout_s, max_turns=3, tools=False)
        err = check(d, **check_kw)
        if not err:
            return d
        text += f"\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED: {err}. Fix it.\nPrevious body:\n{d.body}"
    raise claude.ClaudeError(f"{task}: draft failed validation twice ({err})")


def signed(body: str, p: dict, kind: str, footer: bool = True) -> str:
    """Append the signature. Sales email to clients also gets an opt-out and postal address (US CAN-SPAM)."""
    c = p["clients"] if kind == "client" else {}
    out = body.rstrip() + "\n\nBest regards,\n" + (c.get("signature") or p["signature"]).rstrip()
    if c and footer:
        out += ("\n\n--\nNot interested? Reply \"no thanks\" and I won't email you again.\n"
                + (c.get("postal_address") or POSTAL_TODO))
    return out


def initial(person, p: dict, run_id: str, timeout_s: float) -> tuple[Draft, str | None]:
    """Returns (draft with signed body, cv_path or None)."""
    kind, note = person["kind"], person["channel"] == "linkedin_note"
    info = {k: person[k] for k in ("name", "role", "org", "location", "why", "hook", "hook_url", "extra")}
    if kind == "client":
        text = claude.prompt("write_client", research=False, today=date.today().isoformat(), person=info,
                             profile=client_facts(p), hook=person["hook"], work=client_brief(p))
        d = ask_checked(text, run_id=run_id, task=f"write:{person['id']}", timeout_s=timeout_s, p=p, note=False,
                        extra_urls=[person["hook_url"]], min_w=60, max_w=190, client=True)
        d.body = signed(d.body, p, kind)
        return d, None  # no CV or recommendation letters for clients
    f = facts(p, with_ids=True)
    if kind == "advisor":
        f["advisor_context"] = p["advisor_context"]
    extra = p.get("attachments_note") or ", ".join(a["as"] for a in p["attachments"])
    att = ("Mention that their CV" + (f" and {extra} are attached." if p["attachments"] else " is attached."))
    text = claude.prompt("write_email", research=False, today=date.today().isoformat(), person=info,
                         purpose=PURPOSE[kind].format(**claude.profile_vars(p)), profile=f, hook=person["hook"],
                         attachments_line=att, note_rule=NOTE_RULE if note else "")
    d = ask_checked(text, run_id=run_id, task=f"write:{person['id']}", timeout_s=timeout_s, p=p, note=note,
                    extra_urls=[person["hook_url"]], min_w=90, max_w=220)
    cv_path = None
    if not note and d.cv:
        out = db.ROOT / "data/outbox" / date.today().isoformat() / person["id"] / cv.cv_filename(p)
        try:
            cv_path, _ = cv.render_pdf(out, d.cv.model_dump())
        except cv.TailoringError:
            cv_path, _ = cv.render_pdf(out)  # invalid selection -> master CV, never block the email
    if not note:
        d.body = signed(d.body, p, kind)
    return d, (str(cv_path) if cv_path else None)


def followup(o, p: dict, run_id: str, days: int, timeout_s: float, kind: str) -> Draft:
    text = claude.prompt("followup", research=False, today=date.today().isoformat(), days=str(days),
                         sent_at=o["sent_at"][:10], subject=o["subject"], body=o["body"],
                         facts=client_facts(p) if kind == "client" else facts(p)["projects"])
    d = ask_checked(text, run_id=run_id, task=f"followup:{o['person_id']}", timeout_s=timeout_s, p=p,
                    note=False, extra_urls=[], min_w=30, max_w=100)
    d.body = signed(d.body, p, kind)
    return d


def reply(thread_text: str, person_id: str, p: dict, run_id: str | None, timeout_s: float, kind: str) -> Draft:
    text = claude.prompt("reply", research=False, today=date.today().isoformat(), thread=thread_text,
                         facts=client_facts(p) if kind == "client" else facts(p))
    d = ask_checked(text, run_id=run_id or "", task=f"reply:{person_id}", timeout_s=timeout_s, p=p,
                    note=False, extra_urls=[], min_w=20, max_w=180)
    d.body = signed(d.body, p, kind, footer=False)
    return d
