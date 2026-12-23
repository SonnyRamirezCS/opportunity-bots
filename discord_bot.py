"""The two jobs a webhook can't do. Both need DISCORD_BOT_TOKEN.

  tag_closed        puts the Closed tag on forum posts whose date has passed
  read_suggestions  reads the suggestions channel. Once an officer reacts with
                    a check mark, the suggestion is saved to suggestions.yml
                    and posted like any other program

No token means both stay off and the rest of the bot works as usual.
"""

import datetime as dt
import re
import time
from urllib.parse import quote

import requests
import yaml

import deadlines as dl

API = "https://discord.com/api/v10"
CHECK, SAVED, HUH = "✅", "📌", "❓"
# Administrator, Manage Server, Manage Messages, Manage Threads
OFFICER_BITS = 0x8 | 0x20 | 0x2000 | (1 << 34)

HOWTO = """**Know about a scholarship, internship, talk or program we should post? Drop it here!!**
Copy this, fill it in, and send it as one message:
```
Name: 
Link: 
Due: 
Who can apply: 
About: 
```
Name, Link and Due are required. Due can look like `March 1` or `3/1/2027`.
Officers: open the link, check the date, then react with ✅ and the bot posts it."""


class Bot:
    def __init__(self, token):
        self.headers = {"Authorization": f"Bot {token}",
                        "User-Agent": "DiscordBot (opportunity-bots, 1.0)"}

    def call(self, method, path, **kw):
        for _ in range(5):
            r = requests.request(method, API + path, headers=self.headers, timeout=30, **kw)
            if r.status_code == 429:
                time.sleep(float(r.json().get("retry_after", 2)) + 0.3)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"Discord said {r.status_code} to {method} {path}: {r.text[:200]}")
            return r.json() if r.text else None
        raise RuntimeError(f"Discord kept rate limiting {path}")

    def react(self, channel, message, emoji):
        self.call("PUT", f"/channels/{channel}/messages/{message}/reactions/{quote(emoji)}/@me")

    def say(self, channel, text, reply_to=None):
        body = {"content": text[:1900], "allowed_mentions": {"parse": []}}
        if reply_to:
            body["message_reference"] = {"message_id": reply_to, "fail_if_not_exists": False}
        return self.call("POST", f"/channels/{channel}/messages", json=body)


# ---------------------------------------------------------------- closed tags

def _over(prog, date, today):
    """Is there nothing left to do on this post?"""
    end = date
    if dl.category_of(prog) == "talk":
        end = max(date, dl._as_date(prog.get("event_date")) or date)
    return end < today


def posts_to_close(programs, threads, seen, today):
    by_name = {}
    for prog in programs:
        for name in [prog["name"], *(prog.get("previous_names") or [])]:
            by_name[name] = prog
    for key in sorted(threads.data):
        name, _, raw = key.rpartition("::")
        prog = by_name.get(name)
        if prog and _over(prog, dl._as_date(raw), today) and not seen.has("closedtag", key):
            yield key, name, threads.get(key)


def tag_closed(bot, programs, threads, seen, today, tag_ids):
    closed, deadline = str(tag_ids.get("closed") or ""), str(tag_ids.get("deadline") or "")
    done = errors = 0
    if not closed:
        return 0, 0
    for key, name, thread_id in list(posts_to_close(programs, threads, seen, today)):
        try:
            post = bot.call("GET", f"/channels/{thread_id}")
            tags = [t for t in post.get("applied_tags", []) if t not in (deadline, closed)][:4]
            archived = post.get("thread_metadata", {}).get("archived", False)
            # Discord won't edit an archived post, so open it, tag it, put it back.
            if archived:
                bot.call("PATCH", f"/channels/{thread_id}", json={"archived": False})
            bot.call("PATCH", f"/channels/{thread_id}", json={"applied_tags": tags + [closed]})
            if archived:
                bot.call("PATCH", f"/channels/{thread_id}", json={"archived": True})
            print(f"  Closed tag added: {name}")
            done += 1
        except RuntimeError as exc:
            if "said 404" not in str(exc):          # 404: someone deleted the post
                print(f"  could not tag {name}: {exc}")
                errors += 1
                continue
        seen.add("closedtag", key)
    return done, errors


# ---------------------------------------------------------------- suggestions

FIELDS = {"name": "name", "link": "url", "url": "url", "due": "due", "deadline": "due",
          "date": "due", "who can apply": "eligibility", "who": "eligibility",
          "about": "summary", "type": "category"}

GUESSES = [("scholarship", r"scholarship|grant|award"),
           ("internship", r"intern|co-?op"),
           ("talk", r"talk|lecture|colloquium|seminar|workshop"),
           ("conference", r"conference|hackathon|symposium|summit"),
           ("research", r"research|\breu\b|fellowship")]


def parse_date(text, today):
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.strip(), flags=re.I).replace(",", " ")
    text = re.sub(r"\s+", " ", text).title()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%B %d %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    for fmt in ("%m/%d %Y", "%B %d %Y", "%b %d %Y"):       # no year given
        for year in (today.year, today.year + 1):
            try:
                d = dt.datetime.strptime(f"{text} {year}", fmt).date()
            except ValueError:
                continue
            if d >= today:
                return d
    return None


def parse(text, today):
    """Returns (suggestion, problems). (None, []) means it isn't a suggestion."""
    got, current = {}, None
    for line in text.replace("`", "").splitlines():
        m = re.match(r"\s*\**([A-Za-z ]{2,14}?)\**\s*:\**\s*(.*)$", line)
        key = FIELDS.get(m.group(1).strip().lower()) if m else None
        if key:
            current, got[key] = key, m.group(2).strip()
        elif current and line.strip():
            got[current] = (got[current] + " " + line.strip()).strip()
    if len({"name", "url", "due"} & set(got)) < 2:
        return None, []

    problems = []
    url = got.get("url", "").strip("<> ")
    if not re.match(r"https?://[^\s<>]+\.[^\s<>]+$", url):
        problems.append("a full link starting with https://")
    if not got.get("name"):
        problems.append("a name")
    due = parse_date(got.get("due", ""), today)
    if not due:
        problems.append("a due date like March 1 or 3/1/2027")
    elif due < today:
        problems.append("a due date that hasn't passed yet")
    if problems:
        return got, problems

    blob = f"{got['name']} {got.get('category', '')} {got.get('summary', '')}".lower()
    kind = next((k for k, pat in GUESSES if re.search(pat, blob)), "deadline")
    out = {"name": got["name"][:80], "category": kind, "org": None, "url": url,
           "deadline": due, "date_confirmed": True, "recurs_annually": False,
           "eligibility": got.get("eligibility", "")[:900] or None,
           "summary": got.get("summary", "")[:1500] or None}
    # A big first mark makes it post right away, then the usual reminders.
    out["remind_days"] = [400, 7, 1] if kind == "talk" else [400, 21, 7, 2]
    return {k: v for k, v in out.items() if v is not None}, []


def guess_roles(prog, role_keywords):
    blob = " ".join(str(prog.get(k, "")) for k in ("name", "summary", "eligibility"))
    return [role for role, words in role_keywords.items()
            if any(re.search(rf"\b{re.escape(w)}", blob, re.I) for w in words)]


class Officers:
    def __init__(self, bot, guild_id, extra_names):
        self.bot, self.guild_id, self.cache = bot, guild_id, {}
        self.owner = bot.call("GET", f"/guilds/{guild_id}")["owner_id"]
        names = {n.lower() for n in extra_names or []}
        self.roles = {r["id"] for r in bot.call("GET", f"/guilds/{guild_id}/roles")
                      if r["id"] != str(guild_id)
                      and (int(r["permissions"]) & OFFICER_BITS or r["name"].lower() in names)}

    def __contains__(self, user_id):
        if user_id not in self.cache:
            try:
                member = self.bot.call("GET", f"/guilds/{self.guild_id}/members/{user_id}")
                self.cache[user_id] = user_id == self.owner or bool(self.roles & set(member["roles"]))
            except RuntimeError:
                self.cache[user_id] = False          # left the server
        return self.cache[user_id]


def read_suggestions(bot, cfg, guild_id, programs, seen, today, role_keywords):
    """Handles new messages, and returns the suggestions officers just approved."""
    wanted = cfg.get("channel_name", "suggest-opportunities")
    channel = next((c["id"] for c in bot.call("GET", f"/guilds/{guild_id}/channels")
                    if c["name"] == wanted and c["type"] == 0), None)
    if not channel:
        print(f"  no #{wanted} channel yet (or the bot can't see it)")
        return []

    if not seen.has("suggest", f"howto::{channel}"):
        bot.say(channel, HOWTO)
        seen.add("suggest", f"howto::{channel}")

    messages = bot.call("GET", f"/channels/{channel}/messages?limit=100")
    people = [m for m in messages if not m["author"].get("bot")]
    if people and not any(m.get("content") for m in people):
        print("  messages look empty. Turn on Message Content Intent for the bot.")

    officers, approved = None, []
    names = {p["name"].lower() for p in programs}
    for m in reversed(people):
        mid = m["id"]
        if seen.has("suggest", f"done::{mid}"):
            continue
        item, problems = parse(m.get("content", ""), today)
        if item is None:
            continue
        if problems:
            if not seen.has("suggest", f"help::{mid}"):
                bot.say(channel, f"{HUH} Almost! I still need {' and '.join(problems)}. "
                                 "Edit your message and I'll check it again.", reply_to=mid)
                seen.add("suggest", f"help::{mid}")
            continue
        if not any(r["emoji"]["name"] == CHECK for r in m.get("reactions", [])):
            continue
        voters = bot.call("GET", f"/channels/{channel}/messages/{mid}/reactions/{quote(CHECK)}?limit=100")
        officers = officers or Officers(bot, guild_id, cfg.get("officer_roles"))
        if not any(u["id"] in officers for u in voters):
            continue
        if item["name"].lower() in names:
            bot.say(channel, "That one is already on the list!!", reply_to=mid)
        else:
            item["roles"] = guess_roles(item, role_keywords)
            names.add(item["name"].lower())
            approved.append(item)
            bot.react(channel, mid, SAVED)
            print(f"  approved: {item['name']}")
        seen.add("suggest", f"done::{mid}")
    return approved


def save_suggestions(path, items):
    with open(path, "w") as fh:
        fh.write("# Written by the bot. Officer-approved suggestions from Discord.\n"
                 "# Safe to edit or delete entries by hand, same fields as programs.yml.\n")
        yaml.safe_dump({"programs": items}, fh, sort_keys=False, allow_unicode=True)
