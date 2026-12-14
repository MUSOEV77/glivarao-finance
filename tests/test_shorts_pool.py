"""Shorts topic pool + retention rules: 18 US evergreen topics separate from the long batches, official facts,
category rotation (never the last 2), a topic used only on approval and not again for 60 days, retention checks
(payoff first, max 12 words a sentence, open loop, loop-back ending, banned words), a failed Short replaced by a
NEW concept (never rewritten), `make-now N --short --fresh`, and a 16000-token cap for Shorts (one 1.5x retry). Nothing uploaded."""
import json
from datetime import date, timedelta

from glivarao.models import JobStatus, Script
from glivarao.studio import shorts_pool as P
from glivarao.studio.short_retention import issues
from tests.test_e2e_dryrun import fake_claude, world  # noqa: F401  (fixture)

DAY = date(2026, 11, 29)
GOOD = ["Your card charges you interest every single day.", "But here's the part many people miss.",
        "Card rates averaged 22.36% a year.", "Your issuer splits that rate into daily pieces.",
        "Each day, a small slice lands on your balance.", "Carry the balance, and those slices keep stacking.",
        "Pay the full statement balance by the due date.", "Then new purchases usually skip interest.",
        "Miss it, and the daily math restarts.", "Check your statement for the daily periodic rate.",
        "Set an autopay for the full balance.", "Small daily slices become a big yearly bill.",
        "That is why timing matters so much.", "This is education only and isn't financial advice.",
        "Because your card charges you interest every single day."]


def _script(lines, fmt="short"):
    scenes = [{"heading": f"s{i}", "narration": " ".join(lines[i:i + 3]), "visual": "chart"}
              for i in range(0, len(lines), 3)]
    return Script.model_validate({"title": "t", "description": "d", "tags": [], "hook": lines[0], "scenes": scenes, "thumbnail_text": "Daily Interest",
                                  "format": fmt, "topic": "x"})


def test_pool_has_the_18_topics_with_categories_and_official_facts():
    assert len({t.slug for t in P.POOL}) == len(P.POOL) >= 60
    assert {t.category for t in P.POOL} <= set(P.CATEGORIES)
    for t in P.POOL:
        for f in t.facts:
            assert f.url.startswith("https://www.") and any(d in f.url for d in (".gov", "federalreserve"))
            assert f.verify
    c = P.card(P.get("payday-vs-card"))
    assert c["pool"] == "payday-vs-card" and "almost 400 percent" in json.dumps(c["launch_facts"])


def test_category_rotation_and_18_day_rule(store):
    seen = []
    for k in range(6):
        t = P.next_topic(store, DAY + timedelta(days=3 * k))
        assert t.category not in [x.category for x in seen[-2:]]
        P.note_generated(store, t, DAY + timedelta(days=3 * k))
        seen.append(t)
    assert seen[0].facts                                          # topics with official facts first
    P.mark_used(store, "fdic-limit", DAY)
    taken = tuple(t.slug for t in P.POOL if t.slug != "fdic-limit")
    assert P.next_topic(store, DAY + timedelta(days=17), taken) is None
    assert P.next_topic(store, DAY + timedelta(days=19), taken).slug == "fdic-limit"


def test_topic_marked_used_only_when_approved(store):
    job = store.create("short", "t")
    P.link_job(store, job.id, "sinking-funds")
    assert P.used(store) == {}
    assert P.on_approved(store, job.id, DAY) == "sinking-funds" and P.used(store)["sinking-funds"] == "2026-11-29"
    assert P.on_approved(store, "other", DAY) is None


def test_retention_rules():
    assert issues(_script(GOOD)) == []
    assert issues(_script(GOOD, fmt="long")) == []
    bad = issues(_script(["Did you know cards charge interest daily?"] + GOOD[1:]))
    assert any("intro" in i for i in bad)
    long_ = GOOD[:2] + ["Your issuer quietly takes the yearly rate and splits it into tiny daily pieces."] + GOOD[3:]
    assert any("over 12 words" in i for i in issues(_script(long_)))
    assert any("loop back" in i for i in issues(_script(GOOD[:-1] + ["Set it and forget it."])))
    assert any("open loop" in i for i in issues(_script([GOOD[0], "Rates averaged 22.36% a year."] + GOOD[2:])))
    worn = issues(_script(GOOD[:3] + ["Today, a $500 late fee hits.", "Say $150 grows at 7% yearly."] + GOOD[5:]))
    assert any("'today'" in i for i in worn) and any("worn-out" in i for i in worn)
    assert any("date" in i for i in issues(_script(GOOD[:2] + ["In November 2026 rates hit 22.36%."] + GOOD[3:])))


def test_shorts_max_tokens_16000_and_one_retry_at_1_5x_when_truncated(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from glivarao.scriptgen import claude as C

    assert C.MAX_TOKENS_SHORT == 16000
    seen, finish = [], {"r": ["length", "stop"]}

    def chat(settings, system, prompt, max_tokens, **k):
        seen.append(max_tokens)
        return "{}", {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0, "finish_reason": finish["r"].pop(0)}

    monkeypatch.setattr("glivarao.scriptgen.backends.openrouter_chat", chat)
    s = SimpleNamespace(openrouter_price_in=1, openrouter_price_out=1, openrouter_effort="", claude_monthly_budget_usd=9)
    monkeypatch.setattr(C, "_check_budget", lambda *a, **k: None)
    led = SimpleNamespace(add=lambda *a: None, spent=lambda: 0)
    assert C._request_openrouter(s, led, "p", "short") == {}
    assert seen == [16000, 24000]                                  # truncated once -> retried once with 1.5x
    seen.clear()
    finish["r"] = ["length", "length"]
    with pytest.raises(C.ScriptTruncated):
        C._request_openrouter(s, led, "p", "short")
    assert seen == [16000, 24000]                                  # only one retry
    seen.clear()
    finish["r"] = ["stop"]
    C._request_openrouter(s, led, "p", "long")
    assert seen == [C.MAX_TOKENS]


def _pool_world(world, monkeypatch, good_after=0):  # noqa: F811
    from glivarao.scriptgen import claude as C

    s, store, calls = world
    prompts = []

    def ask(settings_, prompt, fmt, client=None, ledger=None):
        prompts.append(prompt)
        d = fake_claude(prompt, fmt, len(prompts))
        if fmt == "short":
            lines = GOOD if len(prompts) > good_after else ["Hey, welcome back to the channel."] + GOOD[1:]
            d["scenes"] = [dict(d["scenes"][min(i // 3, len(d["scenes"]) - 1)],
                                narration=" ".join(lines[i:i + 3])) for i in range(0, len(lines), 3)]
            d["hook"] = lines[0]
        return d

    monkeypatch.setattr(C, "_ask", ask)
    return s, store, prompts


def test_make_now_fresh_uses_only_the_pool_and_rules_are_in_the_prompt(world, monkeypatch):  # noqa: F811
    from glivarao import daily_v2

    s, store, prompts = _pool_world(world, monkeypatch)
    r = daily_v2.make_now(s, store, 1, short=True, fresh=True, send=False)
    ok = [j for j in r.jobs if j[2] == "rendered"]
    assert len(ok) == 1, r.jobs
    assert "SHORTS RETENTION RULES" in prompts[0] and "max 12 words" in prompts[0]
    assert "Finance-psychology category" in prompts[0]
    slug = json.loads(store.kv_get("shorts_pool_jobs"))[ok[0][0]]
    assert P.get(slug).facts and P.used(store) == {}          # not used until you approve


def test_failed_short_is_replaced_by_a_new_concept_not_rewritten(world, monkeypatch):  # noqa: F811
    from glivarao import daily_v2

    s, store, prompts = _pool_world(world, monkeypatch, good_after=1)
    r = daily_v2.make_now(s, store, 1, short=True, fresh=True, send=False)
    assert r.jobs[0][2] == "rejected_compliance" and len(r.jobs) == 2
    topics = list(json.loads(store.kv_get("shorts_pool_generated")))
    assert len(topics) == 2 and topics[0] != topics[1]           # a different topic, not a rewrite
    assert not any(p.startswith("Rewrite") for p in prompts)


def test_daily_shorts_use_the_pool_and_approval_marks_it(world, monkeypatch):  # noqa: F811
    from glivarao import daily_v2

    s, store, _ = _pool_world(world, monkeypatch)
    store.kv_set("shorts_pool", "on")
    r = daily_v2.make_pool_shorts(s, store, 1, DAY, send=False)
    jid = r.jobs[-1][0]
    job = store.get(jid)
    store.transition(job, JobStatus.PENDING_APPROVAL, "")
    store.transition(store.get(jid), JobStatus.APPROVED, "")
    assert P.on_approved(store, jid, DAY) and len(P.used(store)) == 1


def test_duplicate_topic_is_skipped_before_paying_the_writer(world, monkeypatch):  # noqa: F811
    from glivarao import daily_v2
    from glivarao.studio import originality

    s, store, prompts = _pool_world(world, monkeypatch)
    first = P.next_topic(store, date.today())
    store.kv_set("script_history", json.dumps([{"date": date.today().isoformat(), "topic_key": first.key,
                                                "format": "short", "style": "short_0", "text": ""}]))
    assert originality.topic_repeat(originality.load_history(store), first.key, "short", "short_0", date.today())
    r = daily_v2.make_now(s, store, 1, short=True, fresh=True, send=False)
    assert first.slug not in json.loads(store.kv_get("shorts_pool_generated"))      # never written
    assert first.topic not in r.topic and len(prompts) >= 1


def test_title_is_fixed_from_the_hook_never_rejected():
    from glivarao.compliance import align_title, opening_issues

    sh = _script(GOOD).model_copy(update={"title": "Budget Basics #Shorts"})
    fixed = align_title(sh)
    assert fixed.title == "Your card charges you interest every single day #Shorts"
    assert not any("match the title" in i for i in opening_issues(fixed))
    ok = sh.model_copy(update={"title": "Card Interest Every Day"})
    assert align_title(ok).title == "Card Interest Every Day"                        # already matches: kept
    lg = _script(GOOD, fmt="long").model_copy(update={"title": "Budget Basics"})
    assert align_title(lg).title.endswith(": Budget Basics")
    assert not any("match the title" in i for i in opening_issues(align_title(lg)))


def test_make_now_short_and_long_days_use_only_the_pool(world, monkeypatch):  # noqa: F811
    from glivarao import daily_v2

    s, store, prompts = _pool_world(world, monkeypatch)
    store.kv_set("shorts_pool", "on")
    r = daily_v2.make_now(s, store, 3, short=True, send=False)          # not --fresh: still the pool
    assert "make-now 3 --short" in r.note and store.kv_get("shorts_pool_generated")
    assert all("SHORTS RETENTION RULES" in p for p in prompts)


def test_only_approval_uses_a_topic_failures_and_rejections_never_block(store):
    for _ in range(40):                                   # many failed / truncated attempts on every topic
        for t in P.POOL:
            P.note_generated(store, t, DAY)
    assert P.free_count(store, DAY) == len(P.POOL) and P.next_topic(store, DAY) is not None
    job = store.create("short", "t")
    P.link_job(store, job.id, "sinking-funds")
    store.transition(job, JobStatus.SCRIPTED, "")
    assert "sinking-funds" in P.in_review(store)          # waiting for your decision: not offered twice
    store.transition(store.get(job.id), JobStatus.RENDERED, "")
    store.transition(store.get(job.id), JobStatus.PENDING_APPROVAL, "")
    store.transition(store.get(job.id), JobStatus.REJECTED, "")
    assert P.release(store, job.id) == "sinking-funds"
    assert "sinking-funds" not in P.in_review(store) and P.used(store) == {} and P.free_count(store, DAY) == len(P.POOL)
    job2 = store.create("short", "t")
    P.link_job(store, job2.id, "sinking-funds")
    P.on_approved(store, job2.id, DAY)
    assert P.free_count(store, DAY) == len(P.POOL) - 1


def test_every_pool_short_has_a_pillar():
    from glivarao.studio.pillars import PILLARS

    assert all(P.PILLAR.get(t.slug) in PILLARS for t in P.POOL)
    assert P.pillar_key("pool_late_payment_cost") == "debt"
    assert "term-vs-whole-life" not in {t.slug for t in P.POOL}          # insurance: outside the pillars
    assert {P.LONG_TOPIC[t.slug] for t in P.POOL} == {"get-out-of-card-debt", "emergency-fund",
                                                       "roth-ira-vs-401k", "why-houses-expensive"}  # ACA off
    assert "keeping-up" not in {t.slug for t in P.POOL}                  # not one of the 5 long-video topics


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_timely(monkeypatch, request):
    if "timely" not in request.node.name:
        from glivarao.studio import shorts_pool as _P
        monkeypatch.setattr(_P, "TIMELY", {})



def test_timely_only_mode_never_picks_an_evergreen_topic(store, monkeypatch):
    from datetime import date

    from glivarao.studio import shorts_pool

    monkeypatch.setenv("SHORTS_TIMELY_ONLY", "1")
    hot = {t.slug for t in shorts_pool.timely(date(2026, 12, 14))}
    t = shorts_pool.next_topic(store, date(2026, 12, 14))
    assert t is not None and t.slug in hot
    assert shorts_pool.next_topic(store, date(2027, 6, 1)) is None or \
        shorts_pool.next_topic(store, date(2027, 6, 1)).slug in {x.slug for x in shorts_pool.timely(date(2027, 6, 1))}
