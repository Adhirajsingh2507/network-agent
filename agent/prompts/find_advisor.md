## Task: find up to {{max}} student advisor contact(s) for {{first_name}}'s application in {{country}}

{{first_name}} wants to start {{study}}, intake {{intake}}.
Institutions: {{institutions}}
Programme language: {{programme_language}}
Tuition: {{tuition}}

Steps:
1. Pick ONE suitable programme at a good institution in {{country}} that matches this goal and has a strong department in {{first_name}}'s field (research in their interests is a plus). Good sources: {{programme_sources}}.
2. Find the official contact responsible for international applicants to that programme: {{advisor_offices}}. A named person is better; an official office address is acceptable (then `name` = office name, `role` = "Student advisory office").
3. The email must be published on an official university page you fetched.

For each contact, give:
- `org` = university name; `location` = city.
- `extra` = "<programme name> | <language> | <tuition for international students or 'no tuition'> | <application route and deadline, if found>".
- `fit_score` (0-100): strength of the department in the target field 30, programme fit 25, realistic eligibility given `advisor_context.eligibility` 20, cost 10, contact quality (a named, programme-specific advisor scores higher) 15.
- `why`: why this programme fits.
- `hook`: one concrete detail about the programme (a specialisation, lab, track) with `hook_url`.
- at least 2 `evidence` items.
- `channel` = "email".

List rejected options in `rejected`.

APPLICANT PROFILE:
{{profile}}

EXCLUDE (already found, rejected or contacted):
{{exclude}}
