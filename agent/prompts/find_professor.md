## Task: find up to {{max}} professor(s) in {{country}} who would find {{first_name}}'s work genuinely interesting

Goal: a professor whose research overlaps {{first_name}}'s projects ({{project_names}}) closely enough that they would find the work interesting, and might offer {{professor_ask}}.

Who counts:
- Professor or independent research-group leader at a good institution in {{country}} ({{institutions}}).
- Active research (recent papers or projects in the last ~3 years) in: {{research_fields}}.
- Use official chair/lab pages plus publication evidence (Google Scholar, DBLP, OpenAlex or the lab's publication list).

For each professor, give:
- `role` = title + chair/group name; `org` = university; `location` = city.
- `extra` = the specific overlap: "<their topic> <-> <which of {{first_name}}'s projects and why>".
- `fit_score` (0-100): research overlap 30, research activity 25, group/university fit 15, evidence quality 15, specific hook 10, public contact 5.
- `hook`: one specific recent paper or project of theirs that connects to {{first_name}}'s work, with `hook_url`.
- `why`: 1-2 sentences.
- at least 2 `evidence` items.
- `channel` = "email"; the email must be published on a page you fetched (chair/staff page).

List rejected people in `rejected`.

APPLICANT PROFILE:
{{profile}}

EXCLUDE (already found, rejected or contacted):
{{exclude}}
