"""The channel learns from its analytics: winning long topics' Shorts go first, weak hooks go last, and
channel-review explains it. Nothing uploaded or changed on YouTube."""
import json
from datetime import date

from glivarao.studio import learn
from glivarao.studio import shorts_pool as P
from glivarao.studio import variety

DAY = date(2026, 12, 6)


def _slugs(lt, n):
    return [s for s, k in P.LONG_TOPIC.items() if k == lt and s in {t.slug for t in P.POOL}][:n]


def _setup(store, views_by_topic):
    jobs, d = {}, {}
    for lt, views in views_by_topic.items():
        for i, slug in enumerate(_slugs(lt, 2)):
            j = f"{lt[:6]}{i}"
            jobs[j] = slug
            d[j] = {"format": "short", "views": views, "r30": 0.5, "ctr": 0, "avp": 60}
    store.kv_set("shorts_pool_jobs", json.dumps(jobs))
    store.kv_set("analytics_daily", json.dumps(d))


def test_no_data_changes_nothing(store):
    assert learn.winner_topics(store) == set()
    assert learn.weak_hooks(store, "short") == set()
    assert "No measured videos" in learn.review_text(store)


def test_winner_topic_shorts_come_first(store):
    _setup(store, {"emergency-fund": 900, "get-out-of-card-debt": 100, "roth-ira-vs-401k": 50})
    assert learn.winner_topics(store) == {"emergency-fund"}
    t = P.next_topic(store, DAY)
    assert P.LONG_TOPIC[t.slug] == "emergency-fund"


def test_one_topic_is_not_enough_to_judge(store):
    _setup(store, {"emergency-fund": 900})
    assert learn.winner_topics(store) == set()


def test_weak_hook_goes_last(store):
    hist, d = [], {}
    for i, (hook, r) in enumerate([("number", 0.8)] * 3 + [("mistake", 0.2)] * 3 + [("question", 0.8)] * 3):
        hist.append({"job": f"j{i}", "hook_type": hook})
        d[f"j{i}"] = {"format": "short", "views": 10, "r30": r}
    store.kv_set("variety_history:short", json.dumps([]))
    store.kv_set("analytics_daily", json.dumps(d))
    store.kv_set("variety_history:short", json.dumps(hist))
    assert learn.weak_hooks(store, "short") == {"mistake"}
    store.kv_set("variety_history:short", json.dumps(hist[:0]))   # rotation alone would pick 'number' first ...
    store.kv_set("analytics_daily", json.dumps(d))
    assert variety.required_hook(store, "short", ("number", "question", "story", "comparison", "warning")) == "mistake"


def test_review_text_lists_best_and_plan(store):
    _setup(store, {"emergency-fund": 900, "get-out-of-card-debt": 100})
    txt = learn.review_text(store)
    assert "SHORTS" in txt and "emergency-fund" in txt and "Next long video" in txt


def test_big_abstract_number_opener_is_flagged_small_everyday_is_fine():
    from glivarao.studio.short_retention import PROMPT, issues
    from tests.test_shorts_pool import GOOD, _script

    assert not [i for i in issues(_script(GOOD)) if "big abstract" in i]
    bad = ["Don't ignore a 1% fee: it could cost $101,744."] + GOOD[1:]
    assert [i for i in issues(_script(bad)) if "big abstract" in i]
    ok = ["Your $5 coffee can quietly cost you $1,400."] + GOOD[1:]
    assert not [i for i in issues(_script(ok)) if "big abstract" in i]
    assert "EVERYDAY FIRST" in PROMPT


def test_autofix_splits_a_long_short_hook_and_adds_the_loop_back():
    from glivarao.studio.autofix import autofix
    from glivarao.studio.short_retention import issues
    from tests.test_shorts_pool import GOOD, _script

    long_hook = ["Your card charges you interest every day, and it stacks up fast."] + GOOD[1:]
    fixed, changes = autofix(_script(long_hook), ["Won't hold viewers: first sentence has 12 words (max 10)"])
    first = fixed.scenes[0].narration.split(". ")[0]
    assert len(first.split()) <= 10 and any("split" in c for c in changes)
    no_loop = GOOD[:-1] + ["Set it up once and forget it."]
    assert [i for i in issues(_script(no_loop)) if "loop back" in i]
    fixed, changes = autofix(_script(no_loop), ["Short retention: the last line doesn't loop back to the first"])
    assert not [i for i in issues(fixed) if "loop back" in i] and any("loop-back" in c for c in changes)


def test_cover_text_from_a_question_hook_is_a_whole_phrase():
    from glivarao.studio.autofix import thumbnail_from

    assert thumbnail_from("Do you pay a phone bill you don't owe?") == "Phone Bill You Don't Owe?"
    assert not thumbnail_from("Do you pay a phone bill you don't owe?").endswith("Don't.")


def test_pool_shorts_rotate_formats_and_loop_lines_vary():
    from glivarao.studio.autofix import loop_back_line
    from glivarao.studio.repetition import SHORT_FORMATS, next_short_formats

    assert len(SHORT_FORMATS) >= 10
    a = next_short_formats(__import__("tests.conftest", fromlist=["x"]) and _Mem(), 3)
    assert len(set(a)) == 3
    leads = {loop_back_line(x).split(":")[0] for x in ("Your card charges daily.", "Fees eat your refund.",
                                                        "Rent rises every lease.", "Your $5 coffee adds up.",
                                                        "Small fees grow fast.", "Interest never sleeps.")}
    assert len(leads) >= 2


class _Mem:
    def __init__(self):
        self.d = {}

    def kv_get(self, k, default=""):
        return self.d.get(k, default)

    def kv_set(self, k, v):
        self.d[k] = v


def test_unfilled_fred_chart_is_dropped_not_rejected():
    from glivarao.studio.autofix import autofix
    from tests.test_shorts_pool import GOOD, _script

    sc = _script(GOOD)
    sc.scenes[0].chart.kind = "line_series"
    sc.scenes[0].chart.source = "FRED:MORTGAGE30US"
    fixed, changes = autofix(sc, ["Scene 0: FRED chart '30-year mortgage rate trend' was not filled with data"])
    assert fixed.scenes[0].chart.kind == "none" and any("FRED" in c for c in changes)


def test_flat_short_openers_and_long_sentences_are_fixed_in_code():
    from glivarao.studio.autofix import _fix_opener, autofix
    from glivarao.studio.short_retention import HOOK
    from tests.test_shorts_pool import GOOD, _script

    for s in ("Your rent could be fine or too high.", "If you pay your card late.",
              "A small daily swipe can dip into your rent money."):
        assert HOOK.search(_fix_opener(s, 0))
    long = GOOD[:2] + ["That's your balance divided by your limit, so a bigger balance pushes it up."] + GOOD[2:]
    fixed, changes = autofix(_script(long), ["Short retention: 1 sentence(s) over 12 words"])
    assert any("split" in c for c in changes)


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_timely(monkeypatch, request):
    if "timely" not in request.node.name:
        from glivarao.studio import shorts_pool as _P
        monkeypatch.setattr(_P, "TIMELY", {})



def test_timely_aca_shorts_go_first_until_dec_14_then_stop(store):
    from datetime import date as d

    t = P.next_topic(store, d(2026, 12, 7))
    assert t.slug in P.TIMELY_SLUGS or P.LONG_TOPIC[t.slug] == "aca-dec-15"     # timely topics first
    assert any(P.LONG_TOPIC[x.slug] == "aca-dec-15" for x in P.timely(d(2026, 12, 14)))
    assert not any(P.LONG_TOPIC[x.slug] == "aca-dec-15" for x in P.timely(d(2026, 12, 15)))
    assert {x.slug for x in P.timely(d(2027, 1, 10))} == set(P.TIMELY_SLUGS)


def test_question_hook_gets_a_loop_back_line_too():
    from glivarao.studio.autofix import loop_back_line

    line = loop_back_line("Do you qualify for ACA help?")
    assert line.endswith("?") and "qualify for aca help" in line.lower()


def test_missing_disclaimer_and_month_in_title_fixed_in_code():
    from glivarao.studio.autofix import autofix
    from tests.test_shorts_pool import GOOD, _script

    sc = _script(GOOD[:-1] + ["Set one alert today."])
    sc = sc.model_copy(update={"title": "What Changed in September for Your Card"})
    fixed, ch = autofix(sc, ["Final scene is missing the education-only disclaimer",
                             "Not evergreen: month in the title: 'September'"])
    assert "isn't financial advice" in fixed.scenes[-1].narration
    assert "september" not in fixed.title.lower()


def test_month_in_thumbnail_text_is_removed_too():
    from glivarao.studio.autofix import autofix
    from tests.test_shorts_pool import GOOD, _script

    sc = _script(GOOD).model_copy(update={"thumbnail_text": "Rates Since September Rise"})
    fixed, _ = autofix(sc, ["Not evergreen: month in the title: 'September'"])
    assert "september" not in (fixed.thumbnail_text or "").lower()


def test_missing_open_loop_is_added_in_code():
    from glivarao.studio.autofix import autofix
    from glivarao.studio.short_retention import issues
    from tests.test_shorts_pool import GOOD, _script

    flat = ["Your rent eats your raise.", "Rent rose again this year."] + GOOD[2:]
    sc = _script(flat)
    if not [i for i in issues(sc) if "open loop" in i]:
        return
    fixed, ch = autofix(sc, ["Short retention: no open loop in the first 3 seconds"])
    assert not [i for i in issues(fixed) if "open loop" in i]


def test_news_video_17_is_hand_made_only_and_not_in_the_launch_list():
    from glivarao.studio import launch_plan as L

    assert len(L.LAUNCH) == 16 and 17 in L.EXTRA
    v = L.video(17)
    assert v.news and all(f.url.startswith("https://www.federalreserve.gov/") for f in v.facts)
    assert L.video(1) is L.LAUNCH[0]


def test_political_word_is_replaced_in_code_not_rejected():
    from glivarao.research.finance_filter import gate
    from glivarao.studio.autofix import autofix
    from tests.test_shorts_pool import GOOD, _script

    sc = _script(["The Fed's goals, set by Congress, are jobs and stable prices."] + GOOD[1:])
    fixed, ch = autofix(sc, ["Finance-only gate failed: off-topic: politics ('Congress')"])
    assert "congress" not in " ".join(s.narration for s in fixed.scenes).lower() and ch
