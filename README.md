# network-agent

**A personal outreach assistant for students.** Every morning it finds a few people worth contacting about your next step (university advisors, industry professionals and, if you freelance, small businesses that could become clients), researches them from public sources, and writes a personal email with a CV tailored to each one. You approve every message from your phone. Nothing is ever sent without your tap.

It runs on your own laptop, uses your own Claude subscription, and costs nothing beyond that.

---

## Why it exists

Applying abroad (for a Bachelor's, a Master's, a PhD or a first job) depends a lot on **talking to the right people**: the advisor who knows whether you're eligible, the engineer who can refer you. Doing that well is slow:

| The problem | What usually happens |
|---|---|
| Finding the right person takes hours of searching | You give up, or you email a generic inbox |
| Every email needs real research about the person | You send a template, and it gets ignored |
| Your CV should change for each person | You attach the same CV to everyone |
| It needs to happen every day, for months | It happens in bursts, then stops |
| Follow-ups and replies get lost | Good leads go cold |

## How it solves it

| Step | What the agent does | How it stays honest |
|---|---|---|
| **1. Find** | Searches for up to 3 small businesses, 2 industry people and 1 university advisor that match *your* goal and fields | Scores each candidate out of 100 and keeps only those at 75 or more |
| **2. Verify** | Opens their pages and checks the email address, the role and the work it plans to mention | An email is used only if it appears on a page it actually opened. No guessed addresses. LinkedIn is never scraped |
| **3. Write** | Writes a short email (90–220 words) that mentions one real piece of their work and links it to one of your projects | It may state only facts from your `profile.yaml`. Links are checked against an allow-list |
| **4. Tailor** | Builds a one-page CV for each person, choosing your most relevant projects (clients get links to your past work instead) | The CV can reuse only lines you wrote yourself |
| **5. Approve** | Sends a notification to your phone. You read, edit, approve or skip each draft | **Nothing is sent without your tap** |
| **6. Follow up** | Checks Gmail for replies every 30 minutes and drafts a suggested answer. After 7 days without a reply it drafts **one** polite follow-up | Never contacts anyone twice, or anyone on your do-not-contact list |

```mermaid
flowchart LR
  T[09:00 timer] --> R[run on your laptop]
  R -->|search / fetch| W[(public web)]
  R -->|claude -p| C[Claude, your subscription]
  R --> D[(local database + info.md)]
  D --> A[API on your laptop]
  A <-->|Tailscale, private| P[Android app]
  P -->|you approve| G[Gmail sends it]
```

## What it costs

| Service | Used for | Cost |
|---|---|---|
| Claude Pro (or higher) | the research and writing (Haiku, roughly 6–9 calls per run) | your existing subscription; runs share your usage limit |
| Tavily | web search, about 1,000 searches a month (capped at 32 a day) | free plan, no card |
| Gmail API (Google Cloud) | sending and reading replies | free |
| Tailscale | a private link between your phone and laptop | free personal plan |
| Expo (EAS) + Firebase | building the Android app, and notifications | free plans |
| Vercel | the one-page privacy policy Google requires | free |

**Total: $0 a month on top of Claude.** You don't need a card anywhere, so a bug can't run up a bill.

---

## Setup

You'll need a **Linux** laptop with systemd (the daily schedule uses it), Python 3.10+, [uv](https://docs.astral.sh/uv/), Google Chrome, Node.js 20+, an **Android** phone, and [Claude Code](https://claude.com/claude-code) logged in with your Claude subscription. Setup takes about 1–2 hours, and you only do it once.

### Phase 1: First run on your laptop

**1. Install**
```bash
git clone https://github.com/Adhirajsingh2507/network-agent && cd network-agent
uv venv .venv --python 3.10 && uv pip install --python .venv/bin/python -e .
cp .env.example .env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # paste as NA_API_TOKEN in .env
.venv/bin/python tests/test_offline.py && .venv/bin/python tests/test_api.py   # both print "ok"
```

**2. Write your profile.** This is the most important step. Everything the agent knows about you comes from here.
```bash
cp -r examples/profile profile        # profile/ is git-ignored: your data never leaves your laptop
```
Edit `profile/profile.yaml`:
- `identity`, `links`, `signature`: who you are. `identity.email` must be the Gmail account you'll send from.
- `goal`: **what you want and where**: country, study level, intake, kinds of institutions, industry fields and regions. Every search and every email is built from this.
- `experience`, `education`, `projects`, `awards`: your facts. The agent may choose among them and reorder them, but never invent new ones. Give each bullet an `id`.
- `clients` (optional): what you build for businesses, which regions and business types to search, and the postal address US law requires in sales emails. Emails show the past work listed under `work` and ask for feedback: an item with a `url` is linked, one without attaches its `video` (a file under `profile/`, at most about 15 MB). If the video file is missing, that person isn't drafted until it's there. Delete the section to turn it off.
- `advisor_context`: your eligibility details, test progress, and the questions to ask advisors.
- `attachments` (optional): extra files attached to every first email, such as recommendation letters. Put them in `profile/`.
- `do_not_contact`: people the agent must never email.

Check that your CV fits on one page: `.venv/bin/python -m agent.cv` (it writes `data/outbox/master_cv.pdf`).

**3. Search key.** Sign up at [app.tavily.com](https://app.tavily.com) (free, no card). Copy the `tvly-…` key into `.env` as `TAVILY_API_KEY=`.

**4. Gmail.** This gives the agent permission to create drafts, send mail you've approved, and read your inbox to spot replies.
1. In [Google Cloud](https://console.cloud.google.com), create a project and enable the **Gmail API** (*APIs & Services → Library*).
2. Go to **Google Auth Platform → Branding**. Click *Get started*, enter an app name and your email, and choose audience **External**.
3. Google won't let you publish the app without a home page and privacy policy. Deploy the ready-made page in `deploy/site/` for free (`cd deploy/site && npx vercel deploy --prod`). Then, on the Branding page, set the home page to that URL, the privacy policy to `<URL>/#privacy`, and the terms to `<URL>/#terms`, and add the domain under *Authorized domains*. Leave the logo empty, because a logo forces Google's review.
4. Go to **Audience → Publish app**. If you leave the app in *Testing*, Google logs you out every 7 days.
5. Go to **Clients → Create client → Desktop app → Download JSON**, and save it as `data/gmail_client.json`.
6. Run `.venv/bin/network-agent gmail-login` and sign in. Google will warn that the app is unverified, which is expected for your own app: click *Advanced → Go to … (unsafe)* and allow both permissions.

**5. First run**
```bash
.venv/bin/network-agent run      # 10–40 min; prints every step; sends nothing
```
Then read `info.md`, the log of everyone found, rejected and contacted. It stays on your laptop.

### Phase 2: Run it every day

```bash
deploy/install.sh
```
This installs a 09:00 daily run (if the laptop was asleep, it runs as soon as it wakes) and the small API the phone app talks to. If it says it couldn't enable linger, run `sudo loginctl enable-linger $USER` so both keep running after you log out.

### Phase 3: Link your phone

The API listens only on your laptop. [Tailscale](https://tailscale.com) makes it reachable from your phone and nowhere else.
```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up && sudo tailscale set --operator=$USER
```
1. In the Tailscale admin console, go to **DNS** and enable **MagicDNS** and **HTTPS Certificates**.
2. Install Tailscale on your phone and sign in with the same account.
3. Run `deploy/install.sh` again. It prints your private address, `https://<laptop>.<tailnet>.ts.net`.

### Phase 4: The Android app

1. Create a free account at [expo.dev](https://expo.dev). Then:
   ```bash
   cd app && npm install
   cp app.local.example.json app.local.json     # set "owner" (your Expo username) and a unique "package"
   npx eas-cli@latest login
   npx eas-cli@latest init                       # copy the project ID it prints into app.local.json → "projectId"
   ```
   *Optional:* to use your own icon, put the images in `app/local/` (git-ignored) and add `"icon"` and `"adaptiveIcon"` (`foregroundImage`, `backgroundImage`) entries to `app.local.json`. Then rebuild.
2. **Notifications (Firebase, free).** In [Firebase](https://console.firebase.google.com):
   - Create a project.
   - Add an **Android app** with exactly the `package` from `app.local.json`.
   - Download `google-services.json` into `app/`.
   - Go to *Project settings → Service accounts → Generate new private key*. Keep that file out of the repo, e.g. in `data/`.
3. Upload the signing and push keys to Expo:
   ```bash
   npx eas-cli@latest credentials -p android
   ```
   - Pick the `preview` profile.
   - Choose **Keystore → Set up a new keystore**, then **Google Service Account → … FCM V1 → Upload**, and give it the **full path** to the private key file.
4. Build the app (about 15 min in Expo's cloud, free):
   ```bash
   npx eas-cli@latest build -p android --profile preview
   ```
   Only the `app/` folder is uploaded (see `.easignore`), never your profile or tokens.
5. Open the APK link on your phone and install it.
6. In the app, go to **Run → Connection**. Enter your `.ts.net` address and the `NA_API_TOKEN` from `.env`, then tap **Save & connect** and allow notifications.

Setup is done.

---

## Daily use

- **09:00:** the run starts, and your phone gets a notification for each step.
- **Approve tab:** read each draft, edit it, check the tailored CV, then **Approve & send** or **Skip**. For LinkedIn notes (only for people with no public email): copy the note, send it yourself on LinkedIn, then tap *I've sent it*.
- **Replies:** you get a notification and a suggested answer to approve.
- **Run tab:** run it now, pause the schedule, or change limits (people per day, minimum fit score, searches per month).
- **Logs:** `journalctl --user -u network-agent-run -u network-agent-api -f`

## Built-in safety rules

- No guessed emails: an address is used only if it appears on a page the agent opened during that run.
- Every source it cites must have been opened that run. No LinkedIn scraping.
- Only facts from your `profile.yaml`; links in emails are checked against an allow-list; no marks or grades in an email's opening.
- One-page CV built only from lines you wrote.
- Never contacts anyone twice, and at most one follow-up per person.
- Client emails always carry an opt-out line, and can't be sent until your postal address is filled in. Countries in `avoid_countries` are rejected.
- Nothing is sent without your approval.
- Good candidates rejected only for a fixable reason (for example, no public email found yet) are checked again after 30 days. Poor fits are never suggested again.
- Hard daily search cap, so it can't exceed Tavily's free plan.
- Your profile, letters, Gmail token, database and `info.md` are git-ignored and stay on your laptop.

Please use it responsibly: it's built for a handful of thoughtful, personal emails a day, not for bulk outreach.

## Project layout

```
agent/            Python: daily run, Claude wrapper, search/fetch tools, CV, Gmail, API
agent/prompts/    the instructions Claude follows (filled from your profile)
agent/templates/  the CV design (HTML + fonts)
examples/profile/ example profile to copy into profile/
app/              Android app (Expo / React Native)
deploy/           install.sh (systemd timer + API) and the privacy-policy page
tests/            offline checks (they use the example profile, never yours)
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| Google won't publish: "complete branding first" | Add the home page, privacy policy and authorized domain (Phase 1, step 4.3) and save |
| `gmail-login` says the client file is missing | Your browser may have saved the JSON somewhere else. Find `client_secret_*.json` and move it to `data/gmail_client.json` |
| `eas credentials` says "File does not exist" | Type the full path; the grey text is only a placeholder |
| Few or no people found | Widen `goal.industry_fields` / `industry_regions` or `clients.regions` / `business_types`, or lower *Minimum fit* in the Run tab |
| "usage limit" in the log | Claude's limit was reached. The run saves its progress and retries once after the reset |

## License

MIT. See [LICENSE](LICENSE).
