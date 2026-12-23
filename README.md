# opportunity-bots

Posts internships, REUs, scholarships and conference deadlines into the PSJC
Discord, and pings only the major roles each one is actually relevant to.

Runs on GitHub Actions a few times a day. No server, no hosting bill,
nothing to keep alive in the homelab.

## What it posts

**Deadline reminders** from `programs.yml`, a hand-kept calendar of the
programs Pierce students can realistically get into: DOE CCI, NASA OSTEM,
NCAS, JPL, NSF REU season, Jack Kent Cooke transfer scholarship, SACNAS and
so on. Each program fires at 45, 21, 7 and 2 days out. About 2 to 3 posts a
week. This half depends on nobody else's website staying up.

**Industry internship postings** from the Simplify and Pitt CS club list are
built in but turned off. Most of those roles expect juniors and seniors at
four year schools, so at launch they would bury the programs our members can
actually get. To turn it on later, set `enabled: true` on the simplify feed in
`config.yml`. The location filter is already narrowed to LA and the South Bay.

It tracks five kinds of things: internships, research programs (REUs),
scholarships, conferences and hackathons, and talks and workshops. In-person
stuff is SoCal or online, plus farther conferences only when there is travel
money.

Each program gets **one forum post per cycle**. The first reminder makes the
post, with the deadline, eligibility, whether community college students
qualify, and the link. Every reminder after that is a **reply inside that same
post**, which bumps it back to the top of the forum instead of making a
duplicate. If someone deletes the post, the next reminder just starts a new
one.

If you fix a date in `programs.yml` after a post went out, the bot replies in that
post with the right date. It pings only if the new date is sooner.

Posts get forum tags automatically (Internship, REU, Scholarship, Conference,
Talk/Workshop, plus Deadline on anything you apply for) once the tag IDs are
in `config.yml`. The steps to find them are written right above that section.

**Closed replies.** The day after a real deadline passes, the bot replies
"this one is closed" inside that post so nobody applies to a dead link.

**Weekly digest.** Every Monday, one message in #announcements listing
everything in the next two weeks, each linked to its forum post. No pings.
Needs the `DISCORD_ANNOUNCE_WEBHOOK_URL` secret.

**Monthly officer check-up.** On the 1st, a to-do list in #task-board: dates
that still need checking, and posts that need the Closed tag. Needs the
`DISCORD_TASKBOARD_WEBHOOK_URL` secret.

**Closed tags.** Once a date passes, the bot swaps the Deadline tag for Closed.
Needs the bot token below.

**Member suggestions.** Members fill in a short template in
#suggest-opportunities. When an officer reacts with ✅, the bot adds it to
`suggestions.yml` and posts it. Needs the bot token below.

Settings for the digest and check-up are under `extras` in `config.yml`. To preview them:
`python run.py --dry-run --force-extras --only digest` (or `--only checkup`).

Talks remind 7 days and 1 day before. Everything else reminds 45, 21, 7 and 2
days before. Any program can override that with `remind_days`.

## Setup

**1. Push this to the repo**

```bash
git add .
git commit -m "opportunity bot v1"
git push
```

**2. Make the Discord webhook**

In Discord, open the channel you want, click the gear, go to Integrations,
then Webhooks, then New Webhook. Name it Opportunity Bot, then Copy Webhook
URL.

That URL is a password. Anyone who has it can post to that channel. It goes
in GitHub secrets, never in a file you commit.

**3. Add it as a repo secret**

Repo on GitHub, Settings, Secrets and variables, Actions, New repository
secret. Name it exactly `DISCORD_WEBHOOK_URL` and paste the URL.

**4. Get your role IDs**

Turn on Developer Mode first: User Settings, Advanced, Developer Mode.

Then Server Settings, Roles, click a role, three dots, Copy Role ID. Do that
for Physics, Engineering, Bio, Chem and CS, and paste each into `role_ids` in
`config.yml`. Leave one blank and it just never gets pinged.

**5. Test it before it can embarrass you**

On GitHub: Actions tab, "Post opportunities", Run workflow, leave the dry run
box checked. It prints everything it would have posted and sends nothing.
Read that output and see if it looks right.

Locally it is the same thing:

```bash
pip install -r requirements.txt
python run.py --dry-run
```

**6. Turn it on**

Once the dry run looks right, it runs itself a few times a day and only
posts between 8 AM and 8 PM Pacific (`posting_hours` in `config.yml`).
To post immediately, run the workflow again with the dry run box unchecked.

## Bot token (for Closed tags and suggestions)

1. Go to discord.com/developers/applications, New Application, name it
   Opportunity Bot.
2. Bot page: turn on **Message Content Intent** and save. Then Reset Token and copy it.
3. In this repo: Settings, Secrets and variables, Actions, New repository secret.
   Name it `DISCORD_BOT_TOKEN` and paste the token. Never put it anywhere else.
4. General Information page: copy the Application ID. Put it in this link in place
   of APP_ID, open it, and add the bot to the server:
   `https://discord.com/oauth2/authorize?client_id=APP_ID&scope=bot&permissions=17179937856`
5. Make a text channel called `suggest-opportunities`. If it or #opportunities is
   private, add the bot to it. The bot posts the template itself, then you can pin it.

An officer is anyone who can manage messages, threads or the server. Add other role
names under `suggestions` in `config.yml`.

## Running it on the home server instead

GitHub Actions is the easy start, but nothing here depends on it. The script
is plain Python with three libraries and it writes its own state to a file, so
moving it to the mini PC is a copy and a cron line.

```bash
git clone <your repo url> ~/opportunity-bots
cd ~/opportunity-bots
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo 'DISCORD_WEBHOOK_URL=paste_it_here' > .env
chmod 600 .env
```

Then `crontab -e` and add one line for 8 AM daily:

```
0 8 * * * cd ~/opportunity-bots && set -a && . ./.env && set +a && .venv/bin/python run.py >> bot.log 2>&1
```

Two things change when you move it. The Action commits `seen.json` back to
GitHub after each run, so pick one home or the other and do not run both at
once or they will fight over that file. And the machine has to be awake at
8 AM, which Actions never has to worry about.

Worth doing if you want to add sources that need scraping, a local database,
or anything that would leak a secret into a public repo. Not worth doing just
to run this as it stands.

## Tuning it

Almost everything lives in `config.yml`.

- Channel is a plain text channel, not a forum? Set `channel_type: text`.
- Too many posts? Lower `max_posts_per_run`, or trim `title_keywords`.
- Too few? Empty out `locations` to go nationwide, or add categories.
- Want only things tied to a major? Set `require_role_match: true`.

Anything held back by the cap is not lost, it goes out the next day.

## The part that needs a human

Some dates in `programs.yml` are checked for this cycle (`date_confirmed:
true`) and some are guesses from last year (`false`). The bot adds a "confirm
this on the site" line to the guesses. When a yearly program rolls over to
next year, it counts as unconfirmed again automatically.

Talks and one-time events have `recurs_annually: false`, so they just stop
after they happen. Add new ones as you hear about them.

Once a semester, sit down for twenty minutes, open each program's page, fix
the dates, and flip `date_confirmed: true` on the ones you checked. That is
the whole maintenance burden. Put it in the officer handoff doc so the next
president knows it is their job.

## Files

| File | What it does |
|---|---|
| `run.py` | entry point, ties everything together |
| `config.yml` | roles, filters, feeds, caps |
| `programs.yml` | the deadline calendar you maintain |
| `sources.py` | fetchers for the Simplify list and any RSS feed |
| `deadlines.py` | works out which reminders are due |
| `extras.py` | closed replies, weekly digest, monthly check-up |
| `discord_client.py` | builds and sends the webhook post |
| `discord_bot.py` | Closed tags and member suggestions (needs the bot token) |
| `suggestions.yml` | approved member suggestions, written by the bot |
| `tests/` | run with `python -m pytest -q` |
| `state.py` | `seen.json` and `threads.json` |
| `seen.json` | every reminder already sent, so nothing posts twice |
| `threads.json` | which forum post belongs to which program, so reminders reply there |

## Notes

The Action commits `seen.json` and `threads.json` back to the repo after each
run. That is how it
remembers what it already posted. If you ever want it to re-post everything,
empty that file back to `{}`.

If a reminder gets missed because the workflow failed, it still goes out on the
next successful run. Marks trigger on "the deadline is now inside this window",
not on one exact day.
