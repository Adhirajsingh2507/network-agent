## Task: find up to {{max}} industry professionals for {{first_name}} to contact

Who counts:
- A working professional at a meaningful level: senior/staff/principal engineer, research engineer, tech lead, engineering manager, CTO or technical founder (or the equivalent senior roles in {{first_name}}'s field).
- At a company (startup or large company) with a genuinely strong product or technology. Judge the product and the work, not brand fame.
- Their work clearly relates to {{first_name}}'s: {{industry_fields}}.
- Based in: {{industry_regions}}.

Contact channel:
- PREFER people whose email is published on a page you can fetch (personal website, blog, GitHub profile page, talk page). Set `channel` = "email".
- Only if no good emailable match exists today, you may return one strong person with `channel` = "linkedin_note": then `email` and `email_source_url` must be null and `linkedin_url` must come from a search result.

Good places to look: engineering/research blogs, personal sites, speaker pages of relevant conferences and meetups, GitHub profiles of maintainers of relevant open-source projects, company team pages.

For each person, give:
- `fit_score` (0-100): relevance to {{first_name}}'s work 30, role/seniority 20, product/company quality 15, evidence quality/recency 15, specific hook 10, contactability 10.
- `why`: 1-2 sentences on why they match {{first_name}}'s work.
- `hook`: one specific, real piece of their work (post, talk, project, paper) that {{first_name}} can genuinely reference, plus `hook_url`.
- `extra`: one line about the company and product.
- at least 2 `evidence` items.

Also list people you looked at but rejected (`rejected`, with a short reason), so they are not re-checked tomorrow.

APPLICANT PROFILE:
{{profile}}

EXCLUDE (already found, rejected or contacted):
{{exclude}}
