## Task: write {{first_name}}'s first message to this person and choose what their CV shows

No tools are needed; use only the information below.

PERSON:
{{person}}

PURPOSE:
{{purpose}}

{{first_name}}'S FACTS (the only facts you may state about them; project bullets have ids):
{{profile}}

Write `subject` and `body` in English:
- Open with the greeting ("Dear Prof. <Lastname>," / "Dear Dr. <Lastname>," / "Dear <Firstname>," for industry / "Dear Sir or Madam," for an office).
- 110-180 words. Plain text, short paragraphs, no markdown, no emojis.
- In the first two sentences, show you know their specific work: reference the hook ({{hook}}) concretely and honestly. No generic flattery.
- Then connect it to ONE or TWO of {{first_name}}'s most relevant projects, with the repo link exactly as given in the facts.
- Never mention marks, grades or CGPA in the opening. Mention them only if the PURPOSE says so.
- Make one clear, modest ask, as described in PURPOSE.
- {{attachments_line}}
- End with a low-pressure line. Do NOT write a sign-off or signature (it is added automatically).
- Never claim a prior relationship. Never invent facts about {{first_name}} or about the person.
- Allowed links: {{first_name}}'s own links, their project repos/demos, and the hook URL. Nothing else.

Choose `cv`:
- `summary`: 2-3 sentences (max 480 characters) re-angling the profile paragraph toward this person, using only {{first_name}}'s facts.
- `projects`: exactly 2 project ids, most relevant first, each with exactly 1 bullet id (the most relevant bullet).
{{note_rule}}
