## Task: find up to {{max}} small businesses that could become web-development clients of {{first_name}}

{{first_name}} builds websites, product catalogues and online stores for small businesses.
Today's region: {{region}}. Stay inside it.

Who counts:
- A small independent business (roughly 1-30 people) that is clearly active now. Not a chain, franchise, marketplace, directory, web agency or IT company.
- Typical types: {{business_types}}. Vary the type and the city; do not pick several of one kind or from one place.
- It would visibly gain from what {{first_name}} builds, e.g. it sells through a PDF, Instagram, phone or email orders; its site says "call to order"; or its catalogue is hard to browse.
- Not based in: {{avoid_countries}}.

How to search: combine a business type with a specific town and a sign of need ("order by phone", "email us to order", "catalogue pdf"). Open the business's own site, then its contact page.

Contact: the email must be published by the business on a page you fetched. Prefer the owner's address; a general shop address is fine. Skip any business whose site says it does not want sales or marketing email. `channel` is always "email".

For each business, give:
- `name` = the owner or manager if a page names them, otherwise the business name. `role` = "Owner", "Manager", or "Shop contact" if unnamed. `org` = business name.
- `location` = "City, Country". Always include the country.
- `extra` = "<business type> | <how customers buy from them now> | <the one thing from {{first_name}}'s offer that fits best>".
- `fit_score` (0-100): visible need for a better site 30, likely to welcome an overseas freelancer 20, small and independent 15, active now 15, direct contact 10, specific hook 10.
- `why`: 1-2 sentences.
- `hook`: one concrete, neutral or positive thing you saw on their own page (a product line, how ordering works), with `hook_url`. State only what the page shows; never claim the site is slow, broken or insecure.
- at least 2 `evidence` items with different URLs (e.g. home page and contact page).

List businesses you looked at but rejected in `rejected`.

WHAT {{first_name}} OFFERS:
{{profile}}

EXCLUDE (already found, rejected or contacted):
{{exclude}}
