"""My take (asked at 10:00, any language -> US English), money-story format (2 of 4 weekly longs when a documented
story is on file), phone-only YouTube sign-in, daily analytics and the Monday report. No network."""
import json
from dataclasses import replace
from datetime import date

import pytest

from glivarao.studio import mytake


@pytest.fixture
def ws(settings):
    return replace(settings, pace_mode="weekly", telegram_approver_chat_id="42")


class TG:
    def __init__(self):
        self.sent = []

    def call(self, method, **kw):
        self.sent.append((method, kw))
        return {"result": {"message_id": 77}}


def test_take_is_asked_saved_in_english_and_used(ws, store, monkeypatch):
    store.kv_set("batch_mode", "on")
    tg = TG()
    req = mytake.ask(ws, store, date(2026, 11, 29), client=tg)       # Sunday -> Monday is a long day
    assert req and "Tomorrow's long video" in tg.sent[0][1]["text"] and req["msg"] == 77
    monkeypatch.setattr("glivarao.scriptgen.backends.openrouter_chat",
                        lambda *a, **k: ("I paid my card late once and it cost me.", {}))
    eng = mytake.save(ws, store, req, "Однажды я заплатил по карте поздно, и это стоило мне денег.")
    assert eng == "I paid my card late once and it cost me."
    assert mytake.take_for(store, req["entry"]) == eng
    assert mytake.to_english(ws, "Already English.") == "Already English."     # no call for English


def test_story_format_only_with_a_documented_story(store):
    from glivarao.content.brief import Brief, Fact
    from glivarao.studio import formats, stories, week

    b = Brief("2026-11-25", "us_banks", "Bank failures", "x", "US", "banks", 1.0, "high", [], "", [], [],
              facts=[Fact("DATA", "x", "s", "u")])
    stories.add_to_brief(b)
    assert stories.has_story(b) and "money_story" in formats.eligible(b) and week.want_story(store, b)
    store.kv_set("variety_history:long", json.dumps([{"job": "20261124-long-a", "structure": "money_story"},
                                                     {"job": "20261125-long-b", "structure": "money_story"}]))
    assert not week.want_story(store, b, date(2026, 11, 26))                 # 2 this week already
    none = Brief("2026-11-25", "credit_score", "Scores", "x", "US", "x", 1.0, "high", [], "", [], [], facts=[])
    stories.add_to_brief(none)
    assert "money_story" not in formats.eligible(none)                      # never invented


def test_phone_sign_in_saves_a_read_only_token(ws, tmp_path):
    from glivarao.studio import analytics_report as A

    sec = tmp_path / "client.json"
    sec.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "sec"}}))
    s = replace(ws, youtube_client_secrets_file=sec, youtube_token_file=tmp_path / "tok.json")
    replies = iter([{"device_code": "d", "user_code": "ABC-123", "verification_url": "https://www.google.com/device",
                     "interval": 1}, {"error": "authorization_pending"}, {"access_token": "t", "refresh_token": "r"}])

    class Sess:
        def post(self, url, data, timeout):
            return type("R", (), {"json": lambda self: next(replies)})()

    said = []
    A.device_auth(s, said.append, session=Sess(), sleep=lambda x: None)
    tok = json.loads(s.youtube_token_file.read_text())
    assert "ABC-123" in said[0] and tok["refresh_token"] == "r" and tok["scopes"] == A.READ_SCOPES


def test_daily_pull_and_monday_report(ws, store):
    from glivarao.models import JobStatus
    from glivarao.studio import analytics_report as A
    from glivarao.studio import series as S

    job = store.create("long", "t")
    job.duration_sec = 300
    store.save(job)
    for st in (JobStatus.SCRIPTED, JobStatus.RENDERED, JobStatus.PENDING_APPROVAL, JobStatus.APPROVED):
        store.transition(store.get(job.id), st, "")
    S.set_link(store, job.id, "https://youtu.be/OifqlJEAhKg")
    store.kv_set("variety_history:long", json.dumps([{"job": job.id, "hook_type": "number",
                                                      "thumb_layout": "cream/max_right", "structure": "money_story"}]))

    class Api:
        def reports(self):
            return self

        def query(self, metrics, dimensions=None, **k):
            if dimensions:
                rows = [{"elapsedVideoTimeRatio": r, "audienceWatchRatio": 1 - r / 2} for r in (0.05, 0.1, 0.5)]
            else:
                rows = [{"views": 1000, "averageViewPercentage": 41.0, "videoThumbnailImpressions": 9000,
                         "videoThumbnailImpressionsClickRate": 6.2}]
            self.r = {"columnHeaders": [{"name": n} for n in rows[0]], "rows": [list(x.values()) for x in rows]}
            return self

        def execute(self):
            return self.r

    data = A.pull(ws, store, api=Api(), day=date(2026, 11, 30))
    m = data[job.id]
    assert m["views"] == 1000 and m["ctr"] == 6.2 and m["avp"] == 41.0 and m["r30"] == pytest.approx(0.95)
    text = A.weekly_text(store, data)
    assert "Best hooks" in text and "number" in text and "cream/max_right" in text and "story" in text


def test_new_timers_respect_systemd_limits():
    from tests.test_systemd_limits import UNITS, _ini, max_starts_in, seconds

    for name in ("glivarao-take", "glivarao-analytics"):
        t, s = _ini(UNITS / f"{name}.timer"), _ini(UNITS / f"{name}.service")
        assert max_starts_in(seconds(s["StartLimitIntervalSec"][0]), t) <= int(s["StartLimitBurst"][0])


def test_paste_auth_saves_a_read_only_token(ws, tmp_path):
    import json
    from dataclasses import replace

    from glivarao.studio import analytics_report as A

    sec = tmp_path / "client.json"
    sec.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "sec"}}))
    s = replace(ws, youtube_client_secrets_file=sec, youtube_token_file=tmp_path / "tok.json")
    sent = {}

    class Sess:
        def post(self, url, data, timeout):
            sent.update(data)
            return type("R", (), {"json": lambda self: {"access_token": "t", "refresh_token": "r"}})()

    said = []
    A.paste_auth(s, said.append, read_line=lambda p: "http://localhost/?code=4%2F0Abc&scope=x", session=Sess())
    tok = json.loads(s.youtube_token_file.read_text())
    assert "yt-analytics.readonly" in said[0] and sent["code"] == "4/0Abc" and tok["refresh_token"] == "r"


def test_auto_link_matches_uploads_by_length_and_title(ws, store):
    from glivarao.models import JobStatus
    from glivarao.studio import analytics_report as A
    from glivarao.studio import series as S

    def made(fmt, topic, dur):
        j = store.create(fmt, topic)
        j.duration_sec = dur
        store.save(j)
        for st in (JobStatus.SCRIPTED, JobStatus.RENDERED, JobStatus.PENDING_APPROVAL, JobStatus.APPROVED):
            store.transition(store.get(j.id), st, "")
        return j.id

    long_id = made("long", "Why houses got so expensive", 1186.4)
    s1 = made("short", "FDIC insurance: what is covered", 52.6)
    s2 = made("short", "Index funds in plain words", 52.9)
    vids = [("AAA", "PT19M46S", "Why Are Mortgage Rates So High?"),
            ("BBB", "PT53S", "Is All Your Money Really Safe at One Bank? FDIC insurance"),
            ("CCC", "PT53S", "Index Funds Explained in 45 Seconds #shorts")]

    class Call:
        def __init__(self, v):
            self.v = v

        def execute(self):
            return self.v

    class YT:
        def channels(self):
            return self

        def playlistItems(self):
            return self

        def videos(self):
            return self

        def list(self, **kw):
            if "mine" in kw:
                return Call({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]})
            if "playlistId" in kw:
                return Call({"items": [{"contentDetails": {"videoId": v[0]}} for v in vids]})
            return Call({"items": [{"id": v[0], "contentDetails": {"duration": v[1]},
                                    "snippet": {"title": v[2], "publishedAt": "2099-01-01T00:00:00Z"}}
                                   for v in vids]})

    got = A.auto_link(ws, store, YT())
    urls = {e["job"]: e["url"] for e in S.episodes(store)}
    assert set(got) == {long_id, s1, s2}
    assert urls[long_id].endswith("AAA") and urls[s1].endswith("/shorts/BBB") and urls[s2].endswith("/shorts/CCC")


def test_paste_auth_asks_for_client_id_when_no_file(ws, tmp_path):
    import json
    from dataclasses import replace

    from glivarao.studio import analytics_report as A

    s = replace(ws, youtube_client_secrets_file=tmp_path / "secrets" / "c.json", youtube_token_file=tmp_path / "t.json")
    answers = iter(["cid.apps.googleusercontent.com", "GOCSPX-x", "4/0Abc"])

    class Sess:
        def post(self, url, data, timeout):
            return type("R", (), {"json": lambda self: {"access_token": "t", "refresh_token": "r"}})()

    A.paste_auth(s, lambda t: None, read_line=lambda p: next(answers), session=Sess())
    assert json.loads(s.youtube_client_secrets_file.read_text())["installed"]["client_secret"] == "GOCSPX-x"
