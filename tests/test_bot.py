"""Runs the whole bot against a fake Discord. python -m pytest -q"""
import datetime as dt
import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import discord_bot  # noqa: E402
import run  # noqa: E402

GOOD = "Name: Cool Robotics Internship\nLink: https://example.org/apply\nDue: March 1\nWho can apply: anyone\nAbout: build robots"


class Resp:
    def __init__(self, body=None, status=200):
        self.status_code, self.body = status, body
        self.text = "" if body is None else json.dumps(body)

    def json(self):
        return self.body


class Fake:
    def __init__(self):
        self.webhook, self.said, self.reacted, self.messages, self.n = [], [], [], [], 0
        self.threads = {}
        self.fail = False

    def post(self, url, json=None, params=None, timeout=None):
        if self.fail:
            return Resp({"message": "no"}, 500)
        self.n += 1
        self.webhook.append((params.get("thread_id"), json))
        return Resp({"channel_id": f"9{self.n}"})

    def request(self, method, url, headers=None, timeout=None, json=None):
        p = url.replace(discord_bot.API, "")
        if p.endswith("/channels") and method == "GET":
            return Resp([{"id": "5", "name": "suggest-opportunities", "type": 0}])
        if p.endswith("/roles"):
            return Resp([{"id": "1", "name": "Officer", "permissions": str(1 << 34)},
                         {"id": "2", "name": "Member", "permissions": "0"}])
        if "/members/" in p:
            return Resp({"roles": ["1"] if p.endswith("/officer") else ["2"]})
        if "/reactions/" in p and method == "GET":
            mid = p.split("/messages/")[1].split("/")[0]
            return Resp([{"id": u} for m in self.messages if m["id"] == mid for u in m["_by"]])
        if "/reactions/" in p:
            self.reacted.append(p)
            return Resp()
        if p.startswith("/channels/5/messages"):
            if method == "POST":
                self.said.append(json["content"])
                return Resp({"id": "x"})
            return Resp(self.messages[::-1])
        if p.startswith("/guilds/"):
            return Resp({"owner_id": "boss"})
        t = self.threads.setdefault(p, {"applied_tags": ["1550215732330110996", "7"],
                                        "thread_metadata": {"archived": True}})
        if method == "PATCH":
            if "applied_tags" in json:
                if t["thread_metadata"]["archived"]:
                    return Resp({"message": "Thread is archived"}, 400)
                t["applied_tags"] = json["applied_tags"]
            if "archived" in json:
                t["thread_metadata"]["archived"] = json["archived"]
        return Resp(t)

    def member_says(self, mid, text, checked_by=()):
        self.messages.append({"id": mid, "content": text, "author": {"id": "kid"}, "_by": list(checked_by),
                              "reactions": [{"emoji": {"name": "✅"}}] if checked_by else []})


@pytest.fixture
def world(tmp_path, monkeypatch):
    for f in ("config.yml", "programs.yml", "seen.json", "threads.json"):
        shutil.copy(os.path.join(ROOT, "tests", "fixtures", f), tmp_path)
    monkeypatch.chdir(tmp_path)
    fake = Fake()
    monkeypatch.setattr("requests.post", fake.post)
    monkeypatch.setattr("requests.request", fake.request)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "x")
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "t")

    def go(day, *extra):
        monkeypatch.setattr(sys, "argv", ["run.py", "--any-time", "--today", day, *extra])
        run.main()
    fake.go = go
    return fake


def titles(fake):
    return [j["embeds"][0]["title"] for _, j in fake.webhook]


def test_closed_tags_added_once(world):
    world.go("2026-12-23")
    tagged = [t for t in world.threads.values() if "1550215852111171664" in t["applied_tags"]]
    assert len(tagged) > 10
    assert all("1550215732330110996" not in t["applied_tags"] and "7" in t["applied_tags"] for t in tagged)
    assert all(t["thread_metadata"]["archived"] for t in tagged)
    # Spilker's lecture is Jan 27, so its post stays open even though sign-ups opened
    assert "/channels/1580028154171490377" not in world.threads
    before = json.dumps(world.threads)
    world.go("2026-12-23")
    assert json.dumps(world.threads) == before


def test_only_officers_can_approve(world):
    world.member_says("a", GOOD, checked_by=["kid"])
    world.go("2026-12-23")
    assert "Cool Robotics Internship" not in titles(world)
    world.messages[0]["_by"].append("officer")
    world.go("2026-12-23", "--limit", "50")
    world.go("2026-12-23", "--limit", "50")
    assert titles(world).count("Cool Robotics Internship") == 1
    assert "2027-03-01" in open("suggestions.yml").read()
    assert len(world.reacted) == 1


def test_bad_suggestion_gets_one_hint(world):
    world.member_says("b", "Name: Thing\nLink: example.org\nDue: soon", checked_by=["officer"])
    world.member_says("c", "hey is this thing on")
    world.go("2026-12-23")
    world.go("2026-12-23")
    hints = [s for s in world.said if "Almost" in s]
    assert len(hints) == 1 and "https://" in hints[0] and "due date" in hints[0]
    assert "Thing" not in titles(world)


def test_broken_bot_token_does_not_block_deadlines(world, monkeypatch):
    monkeypatch.setattr("requests.request", lambda *a, **k: Resp({"message": "401"}, 401))
    with pytest.raises(SystemExit):
        world.go("2026-12-30")
    assert any("CCI" in t for t in titles(world))


def test_failed_posts_are_retried_and_fail_the_run(world):
    world.fail = True
    with pytest.raises(SystemExit):
        world.go("2026-12-30", "--only", "deadlines")
    world.fail = False
    world.go("2026-12-30", "--only", "deadlines")
    assert any("CCI" in t for t in titles(world))


def test_daily_cap_covers_all_runs(world):
    for _ in range(4):
        world.go("2027-01-29", "--only", "deadlines", "--limit", "3")
    assert len(world.webhook) == 3


def test_talk_day_reply(world):
    world.go("2027-01-25", "--limit", "50")
    hits = [(t, j) for t, j in world.webhook if t == "1580028154171490377"]
    assert len(hits) == 1 and "in 2 days" in hits[0][1]["content"]


@pytest.mark.parametrize("text,want", [
    ("March 1", "2027-03-01"), ("Mar 1st, 2027", "2027-03-01"), ("3/1", "2027-03-01"),
    ("3/1/27", "2027-03-01"), ("2027-03-01", "2027-03-01"), ("Dec 30", "2026-12-30"), ("soon", "None")])
def test_dates(text, want):
    assert str(discord_bot.parse_date(text, dt.date(2026, 12, 23))) == want
