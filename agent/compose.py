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
    "professor": ("Show the professor {first_name}'s work, because it overlaps their research. {first_name} plans to "
                  "start {study} in {country} and hopes to contribute to research early. Ask for brief feedback on the "
                  "most relevant project, or about {professor_ask}. Do not ask for admission help."),
}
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


def allowed_urls(p: dict, extra: list[str]) -> set[str]:
    urls = list(p["links"].values()) + extra
    for x in p["projects"]:
        urls += [x["repo"]] + ([x["demo"]] if x.get("demo") else [])
    return {db.norm_url(u) for u in urls if u}


def check(d: Draft, *, p: dict, note: bool, extra_urls: list[str], min_w: int, max_w: int) -> str | None:
    words = len(d.body.split())
    if note:
        if len(d.body) > 300:
            return f"LinkedIn note is {len(d.body)} characters; max 300"
    elif not (min_w <= words <= max_w):
        return f"body has {words} words; must be {min_w}-{max_w}"
    ok = allowed_urls(p, extra_urls)
    for u in URL_RE.findall(d.body):
        if db.norm_url(u.rstrip(".")) not in ok:
            return f"link not allowed: {u}"
    if re.search(r"\b(cgpa|gpa|percent|marks)\b|%|\d\.\d\d?/10", d.body[:220], re.I):
        return "marks/grades mentioned in the opening"
    if re.search(r"\n\s*(best|kind|warm)?\s*regards|sincerely,?\s*\n", d.body, re.I):
        return "body contains a sign-off; it is added automatically"
    return None


def ask_checked(text: str, *, run_id: str, task: str, timeout_s: float, **check_kw) -> Draft:
    """One retry with the validation error fed back."""
    for attempt in range(2):
        d = claude.ask(text, Draft, run_id=run_id, task=task, timeout_s=timeout_s, max_turns=3, tools=False)
        err = check(d, **check_kw)
        if not err:
            return d
        text += f"\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED: {err}. Fix it.\nPrevious body:\n{d.body}"
    raise claude.ClaudeError(f"{task}: draft failed validation twice ({err})")


def signed(body: str, p: dict) -> str:
    return body.rstrip() + "\n\nBest regards,\n" + p["signature"].rstrip()


def initial(person, p: dict, run_id: str, timeout_s: float) -> tuple[Draft, str | None]:
    """Returns (draft with signed body, cv_path or None)."""
    kind, note = person["kind"], person["channel"] == "linkedin_note"
    info = {k: person[k] for k in ("name", "role", "org", "location", "why", "hook", "hook_url", "extra")}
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
        d.body = signed(d.body, p)
    return d, (str(cv_path) if cv_path else None)


def followup(o, p: dict, run_id: str, days: int, timeout_s: float) -> Draft:
    text = claude.prompt("followup", research=False, today=date.today().isoformat(), days=str(days),
                         sent_at=o["sent_at"][:10], subject=o["subject"], body=o["body"],
                         facts=facts(p)["projects"])
    d = ask_checked(text, run_id=run_id, task=f"followup:{o['person_id']}", timeout_s=timeout_s, p=p,
                    note=False, extra_urls=[], min_w=30, max_w=100)
    d.body = signed(d.body, p)
    return d


def reply(thread_text: str, person_id: str, p: dict, run_id: str | None, timeout_s: float) -> Draft:
    text = claude.prompt("reply", research=False, today=date.today().isoformat(), thread=thread_text,
                         facts=facts(p))
    d = ask_checked(text, run_id=run_id or "", task=f"reply:{person_id}", timeout_s=timeout_s, p=p,
                    note=False, extra_urls=[], min_w=20, max_w=180)
    d.body = signed(d.body, p)
    return d
