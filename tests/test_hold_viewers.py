"""Grab and keep viewers: the 0-30 s opening structure, the first line matching title + thumbnail, a visual change
every 2-3 s in the first 30 s and every 4-6 s after (numbers count up, no logo during the hook, motion and big
text from frame 1), and no repeats of the previous video (7-video rotation). Fact rules are unchanged."""
import numpy as np
import pytest
from PIL import Image

from glivarao.compliance import opening_issues, retention_issues
from glivarao.models import ChartSpec, Scene, Script
from glivarao.render import doodle as R
from glivarao.studio import variety
from tests.test_e2e_dryrun import world  # noqa: F401  (fixture)

DISC = "This video is for education only and isn't financial advice."

BEFORE_LONG = ("Welcome back to the channel. Today we're going to talk about credit cards and how interest works. "
               "Credit cards are a common way to pay for things. Many banks offer them with different features. "
               "They have been around for decades, and the first ones were made of cardboard. Over time, plastic "
               "cards became the norm, and then chips were added for safety. There are many types, such as rewards "
               "cards, travel cards and store cards, and each one works a little differently from the others.")
AFTER_LONG = ("As of November 2026, your card balance probably costs you 22.36% a year. That costs you real money "
              "in interest, every single month, for years. It's easy to miss the one statement line that "
              "shows it, so it keeps growing quietly. By the end, you'll know the one move that stops it, and "
              "here's the part that's easy to miss.")


def _script(first: str, fmt="long", title="Credit Card Interest: What 22.36% Costs You", thumb="Your Card Rate",
            ending="Today, open your statement and find your rate.", style="explainer", slot=None):
    filler = " ".join(["You can check this today, and it matters for your budget."] * 30)
    scenes = [Scene(heading="Hook", narration=first + " " + (filler if fmt == "long" else "")),
              Scene(heading="What to do", narration=f"{ending} {DISC}")]
    return Script(format=fmt, topic="credit card interest", title=title, description="d", thumbnail_text=thumb,
                  scenes=scenes, style=style, variety_slot=slot)


def test_before_opening_fails_after_opening_passes():
    bad = opening_issues(_script(BEFORE_LONG))
    assert any("0-5 s" in i for i in bad) and any("5-15 s" in i for i in bad) and any("promise" in i for i in bad)
    assert any("intro" in i for i in retention_issues(_script(BEFORE_LONG)))
    assert opening_issues(_script(AFTER_LONG)) == []


def test_first_line_must_match_title_and_thumbnail():
    s = _script(AFTER_LONG, title="Five Budget Apps Compared", thumb="Budget Apps")
    got = opening_issues(s)
    assert any("title" in i for i in got) and any("thumbnail" in i for i in got)


def test_short_hook_lands_in_1_5_seconds():
    assert opening_issues(_script("Your card charges you 22.36% a year.", "short", thumb="Your Card Rate")) == []
    late = opening_issues(_script("Here is something about cards and banks today.", "short"))
    assert any("1.5 s" in i for i in late)
    # any ONE of a real number, a costly mistake or "you" is enough
    for ok in ("7.28% mortgage rates can matter more than price.", "The minimum payment trap is real.",
               "Your card statement hides this."):
        assert not any("1.5 s" in i for i in opening_issues(_script(ok, "short", title="Mortgage rates", thumb=""))), ok


def _video(durations, sentence_len=3.0):
    starts, scenes, sents = [0.0], [], []
    for d in durations:
        n = max(1, int(d / sentence_len))
        sents.append([(k * d / n, (k + 1) * d / n, "You pay $1,800 in interest." if k % 3 == 0 else "Words here.")
                      for k in range(n)])
        starts.append(starts[-1] + d)
        scenes.append(Scene(heading="H", narration="x", key_points=["one point"]))
    return starts, scenes, sents


@pytest.mark.parametrize("durations", [[12, 9, 31, 22, 40, 18], [4, 4, 45, 60, 7], [61, 30, 2, 33]])
def test_never_static(durations):
    starts, scenes, sents = _video(durations)
    shots = [R.shots_for(sc, sents[i], starts[i + 1] - starts[i], i == 0, starts[i]) for i, sc in enumerate(scenes)]
    times = R.change_times(shots, starts[:-1])
    assert R.pacing_issues(times, starts[-1]) == []
    assert shots[0][0].kind == "hook"                                   # big text from frame 1
    assert any(s.kind == "number" for sl in shots for s in sl)          # key numbers on screen
    # the old planner (one change every 6-10 s) fails this check
    assert R.pacing_issues([float(t) for t in range(0, int(starts[-1]), 8)], starts[-1])


def _pic(tmp_path, portrait):
    rng = np.random.default_rng(3)
    size = (1080, 1920) if portrait else (1920, 1080)
    arr = rng.integers(40, 220, (size[1] // 8, size[0] // 8, 3), dtype=np.uint8)
    p = tmp_path / f"bg_{portrait}.png"
    Image.fromarray(arr).resize(size, Image.NEAREST).save(p)
    return str(p)


@pytest.mark.parametrize("portrait", [True, False])
def test_frame_1_has_motion_big_text_and_no_logo(tmp_path, portrait):
    sc = Scene(heading="Your card rate", narration="Your card charges you 22.36% a year.", bg_path=_pic(tmp_path, portrait))
    script = Script(format="short" if portrait else "long", topic="t", title="t", description="", thumbnail_text="",
                    scenes=[sc, sc])
    fr = R.DoodleFrames(script, 0, [(0.0, 2.4, "Your card charges you 22.36% a year.")], 24 * 6)
    f0, f1 = (np.asarray(fr.frame(k, portrait), dtype=np.int16) for k in (0, 1))
    assert np.abs(f0 - f1).mean() > 0.3                                  # moving from the first frame
    assert fr.shots[0].kind == "hook" and fr.overlay(0, portrait).text_boxes   # big text on frame 1
    big = max(b[3] - b[1] for b in fr.overlay(0, portrait).text_boxes)
    assert big >= (1920 if portrait else 1080) * 0.06
    # no logo during the hook: the brand mark corner is identical with and without the mark until 5 s
    late = R.DoodleFrames(script, 1, [(0.0, 6.0, "words")], 24 * 6, offset=10.0)
    assert fr.offset + 0 < R.NO_LOGO_UNTIL <= late.offset


def test_numbers_count_up_on_screen():
    assert R.count_text("$1,368.5 billion", 0.5) == "$684.2 billion"
    assert R.count_text("22.36%", 0.5) == "11.18%" and R.count_text("22.36%", 1.0) == "22.36%"
    sc = Scene(heading="Interest", narration="x", chart=ChartSpec())
    script = Script(format="long", topic="t", title="t", description="", thumbnail_text="", scenes=[sc, sc])
    fr = R.DoodleFrames(script, 1, [(0.0, 3.0, "Words."), (3.0, 7.0, "You pay $1,800 in interest.")], 24 * 7,
                        offset=40.0)
    k = next(i for i, s in enumerate(fr.shots) if s.kind == "number")
    early = np.asarray(fr.overlay(k, False, 1).img)
    final = np.asarray(fr.overlay(k, False, 6).img)
    assert np.abs(early.astype(int) - final.astype(int)).sum() > 0      # the number grows on screen


def test_rotation_never_repeats_the_previous_video():
    rot = variety.ROTATION + variety.ROTATION[:1]
    for a, b in zip(rot, rot[1:]):
        assert all(a[k] != b[k] for k in ("hook", "music", "layout", "pose")), (a, b)
    music = variety.MUSIC + variety.MUSIC[:1]
    assert all(a[0] != b[0] and a[1] != b[1] for a, b in zip(music, music[1:]))
    assert {r["hook"] for r in variety.ROTATION} == {"number", "mistake", "myth", "story", "comparison", "warning"}


def test_script_repeats_are_errors_claude_must_fix(store):
    prev = variety.script_fingerprint(_script(AFTER_LONG, ending="Today, open your statement and find your rate."))
    same = _script(AFTER_LONG, ending="Today, open your statement and find your rate.", slot=1)
    got = variety.script_issues(same, prev)
    assert any("structure" in i for i in got) and any("opening line" in i for i in got)
    assert any("ending line" in i for i in got) and any("hook type" in i for i in got)
    other = _script("Is your card balance really costing you 22.36% a year? That costs you real money in interest, "
                    "every single month, for years. It's easy to miss the one statement line that shows it, so "
                    "it keeps growing. By the end, you'll know the one move that stops it, and here's the part that's "
                    "easy to miss.", ending="Tonight, write down every balance and its rate.", style="myth_vs_fact",
                    slot=2)
    assert variety.script_issues(other, prev) == []
    assert not any("same" in i for i in retention_issues(same, prev))        # variety never blocks or rewrites
    from glivarao.compliance import check_script

    rep = check_script(same, retention=True, previous_video=prev)
    assert any(w.startswith("⚠ VARIETY") for w in rep.warnings) and not any("VARIETY" in e for e in rep.errors)


def test_seven_videos_in_a_row_never_repeat(store):
    from glivarao.art import scene_library

    used_prev: set = set()
    for n in range(14):
        sl = variety.slot(variety.next_slot(store, "long"))
        places = [scene_library.place_for("credit card bills at home", avoid_set=frozenset(used_prev)),
                  scene_library.place_for("bank savings", avoid_set=frozenset(used_prev))]
        fp = {"structure": ["explainer", "myth_vs_fact", "case_study"][n % 3], "hook_type": sl["hook"],
              "opening": f"line {n}", "ending": f"end {n}", "backgrounds": places, "opening_pose": sl["pose"],
              "thumb_layout": sl["layout"], "music": sl["music"]}
        assert variety.record(store, "long", fp) == [], n
        used_prev = set(places)
    hist = variety.history(store, "long")
    assert [h["hook_type"] for h in hist[:7]] == [r["hook"] for r in variety.ROTATION]


def test_place_for_avoids_the_previous_videos_places():
    from glivarao.art import scene_library

    first = scene_library.place_for("hospital insurance")
    assert scene_library.place_for("hospital insurance", avoid_set=frozenset({first})) != first


def test_thumbnail_layouts_stay_readable():
    from glivarao.art import doodle as D

    for layout in ("max_right", "max_left", "panel_top"):
        info = {}
        D.thumbnail("Stuck On The Minimum", "worried", None, value="22.36% APR", layout=layout, info=info)
        assert D.phone_readability(info) == [], layout
        for b in info["statement"] + [info["value"]]:
            assert 0 <= b[0] and b[2] <= 1280 and 0 <= b[1] and b[3] <= 720, (layout, b)


def test_rotation_table_lists_seven_slots():
    t = variety.rotation_table()
    assert len(t.splitlines()) == 8 and "number" in t and "warning" in t


# ---------------------------------------------------------------- literally true for the viewer it addresses
from glivarao.compliance import absolute_claim_issues  # noqa: E402

ACA_FACTS = ["Enroll by December 15 for Marketplace coverage that starts January 1; Open Enrollment for 2027 runs "
             "November 1, 2026 to January 15, 2027."]


@pytest.mark.parametrize("line", [
    "Miss December 15 and you start January uninsured.",          # the reported overstatement
    "Most people never check their card rate.",
    "Everyone pays this fee.",
    "You will lose your coverage.",
    "You'll pay $1,800 in interest.",
    "This plan is guaranteed to save you money.",
    "You never get that money back.",
])
def test_absolute_claims_are_flagged(line):
    s = _script(line, "short", thumb="")
    assert absolute_claim_issues(s, ACA_FACTS), line


@pytest.mark.parametrize("line", [
    "If you're new to the Marketplace, miss December 15 and your plan may not start January 1.",
    "Miss December 15 and you could start January without a new plan.",
    "Many people never check their card rate.",
    "By the end, you'll know the one move that stops it.",
    "Your card could be charging you 22.36% a year.",
])
def test_true_or_hedged_claims_pass(line):
    s = _script(line, "short", thumb="")
    assert absolute_claim_issues(s, ACA_FACTS) == [], line


def test_a_claim_the_fact_sheet_states_is_allowed():
    s = _script("Most cardholders pay interest every month.", "short", thumb="")
    assert absolute_claim_issues(s, [])
    assert absolute_claim_issues(s, ["Most cardholders carry a balance and pay interest every month (survey)."]) == []


def test_writer_rule_is_in_the_prompt():
    from glivarao.scriptgen.prompts import SYSTEM_PROMPT

    assert "literally true" in SYSTEM_PROMPT and "most people" in SYSTEM_PROMPT


def test_held_video_without_a_topic_card_is_retried_from_its_saved_brief(settings, store, monkeypatch):
    """Bug: videos from make-now / retry-rejected are saved with card=None; the hourly held-video retry called
    build_brief(None) -> TypeError. It now uses the saved brief.json (the exact fact sheet it was checked with)."""
    import json as _json

    from glivarao import daily_v2
    from glivarao.content.brief import Brief, Fact
    from glivarao.models import JobStatus

    job = store.create("short", "ACA deadline")
    out = settings.output_dir / job.id
    out.mkdir(parents=True)
    script = _script("Your card could be charging you 22.36% a year.", "short")
    job.script_path = str(out / "script.json")
    (out / "script.json").write_text(script.model_dump_json())
    b = Brief("2026-11-23", "aca_marketplace", "ACA deadline", "insurance", "US", "aca", 1.0, "high", [], "", [], [],
              facts=[Fact("DATA", ACA_FACTS[0], "HealthCare.gov", "https://www.healthcare.gov/")])
    (out / "brief.json").write_text(b.to_json())
    (out / "held_render.json").write_text(_json.dumps({"writer": "claude", "creator": "", "item_id": None,
                                                      "card": None, "date": "2026-11-23", "compliance": "ok",
                                                      "sim": {"summary": "", "phrase_overlap": 0.0,
                                                              "structure_ratio": 0.0}}))
    store.transition(job, JobStatus.SCRIPTED, "held")
    daily_v2._hold(store, job.id, "voice down")
    seen = []
    monkeypatch.setattr(daily_v2, "render_and_review",
                        lambda j, sc, br, *a, **k: seen.append(br.topic) or (j.id, "short", "pending_approval", "v", ""))
    monkeypatch.setattr(daily_v2, "_notify", lambda *a: None)
    got = daily_v2.retry_held_videos(settings, store, send=False)
    assert got and got[0][2] == "pending_approval" and seen == ["ACA deadline"]


# ---------------------------------------------------------------- hook type: assigned before writing, per format
def test_writer_gets_the_assigned_hook_type_first_and_no_question(monkeypatch):
    from glivarao.content import writer
    from glivarao.content.brief import Brief, Fact

    seen = {}

    def fake(topic, fmt, settings, angle=""):
        seen["angle"] = angle
        return _script("Your card charges you 22.36% a year.", "short")

    monkeypatch.setattr("glivarao.scriptgen.claude.generate_with_claude", fake)
    b = Brief("2026-11-23", "credit_card", "Card interest", "debt", "US", "cards", 1.0, "high", [], "", [], [],
              facts=[Fact("DATA", "As of November 2026, the average card rate was 22.36%.", "Fed", "https://x")])
    for n in range(7):
        writer.write_with_claude(b, "short", None, variety_slot=n, previous={"hook_type": "question"})
        hk = variety.slot(n)["hook"]
        assert seen["angle"].startswith(f"ASSIGNED HOOK TYPE (rotation, checked by code): {hk.upper()}")
        assert "must NOT be a question" in seen["angle"] and hk != "question"


def test_hook_type_is_compared_only_with_the_same_format(store):
    long_q = {"structure": "explainer", "hook_type": "question", "opening": "Is it?", "ending": "e",
              "backgrounds": [], "opening_pose": "shocked", "thumb_layout": "max_right", "music": 0}
    variety.record(store, "long", long_q)
    assert variety.previous(store, "short") is None
    short = _script("Is your card really charging you 22.36%?", "short", slot=0)
    assert variety.script_issues(short, variety.previous(store, "short")) == []      # a long video doesn't count
    variety.record(store, "short", {**long_q, "structure": "short_0"})
    assert any("hook type" in i for i in variety.script_issues(short, variety.previous(store, "short")))


def test_variety_repeats_are_a_warning_never_a_rejection(world, monkeypatch):  # noqa: F811
    """Claude keeps writing a question hook: the first draft is rejected for variety, the automatic fix still
    repeats it -> the Short is sent for review with a VARIETY warning instead of being rejected."""
    import json as _json

    from glivarao import daily_v2
    from glivarao.scriptgen import claude as C
    from tests.test_e2e_dryrun import fake_claude

    s, store, calls = world
    variety.record(store, "short", {"structure": "short_0", "hook_type": "question", "opening": "x?",
                                    "ending": "y", "backgrounds": [], "opening_pose": None, "thumb_layout": None,
                                    "music": None})

    def stubborn(settings_, prompt, fmt, client=None, ledger=None):
        calls.append((fmt, prompt[:60]))
        d = fake_claude(prompt, fmt, len(calls))
        if fmt == "short":   # always a question hook, whatever it was told
            d["scenes"][0]["narration"] = ("Is your card really charging you 22.36% a year? "
                                           "Here's what that means for your budget.")
        return d

    monkeypatch.setattr(C, "_ask", stubborn)
    r = daily_v2.make_now(s, store, 1, short=True, send=False)
    assert [j[2] for j in r.jobs] == ["rendered"], r.jobs                  # never rejected, no paid rewrite
    comp = (s.output_dir / r.jobs[-1][0] / "compliance.txt").read_text()
    assert "WARN: ⚠ VARIETY" in comp and "hook type" in comp


def test_other_failures_are_still_rejected_on_the_final_attempt():
    from glivarao.daily_v2 import VARIETY_ERR

    assert VARIETY_ERR.search("Won't hold viewers: same hook type as the previous video (question): ...")
    assert not VARIETY_ERR.search("2 claim(s) without a source URL")


def test_shorts_are_short_for_retention():
    from glivarao.compliance import LENGTH_RULES
    from glivarao.studio import short_retention

    assert LENGTH_RULES["short"] == (38, 95) and short_retention.WORDS == (40, 55)


def test_recheck_rejected_before_and_after(settings, store):
    """Drafts rejected under the old, stricter rules are re-checked for free with the current rules."""
    import json as _json

    from glivarao import daily_v2
    from glivarao.content.brief import Brief, Fact
    from glivarao.models import JobStatus
    from glivarao.studio import week

    fact = Fact("DATA", "As of November 19, 2026, the 30-year fixed mortgage rate averaged 7.28%.", "Freddie Mac",
                "https://www.freddiemac.com/pmms")
    b = Brief("2026-11-23", "mortgage", "Mortgage rates", "housing", "US", "mortgage", 1.0, "high", [], "", [], [],
              facts=[fact])
    words = " ".join(["Rates move in steps and the payment follows them over time."] * 6)
    passing = _script("7.28% mortgage rates can matter more than price. " + words, "short",
                      title="Mortgage Rates: 7.28% Explained", thumb="Mortgage Rates")
    broken = _script("Here is something about homes.", "short", title="Homes", thumb="")
    ids = []
    for sc in (passing, broken):
        job = store.create("short", "Mortgage rates")
        out = settings.output_dir / job.id
        out.mkdir(parents=True)
        (out / "script.json").write_text(sc.model_dump_json())
        (out / "brief.json").write_text(b.to_json())
        (out / "compliance.txt").write_text("errors=1\nERROR: Won't hold viewers: first line must be a real number "
                                            "or costly mistake said to 'you'")
        store.transition(job, JobStatus.SCRIPTED, "")
        store.transition(job, JobStatus.REJECTED_COMPLIANCE, "old rules")
        ids.append(job.id)
    r = daily_v2.recheck_rejected(settings, store, week.today_tk())
    rows = {row["job"]: row for row in r["rows"]}
    assert r["before"] == 2
    assert not any("hook" in e or "1.5 s" in e or "Word count" in e for e in rows[ids[0]]["after"]), rows[ids[0]]
    assert any("1.5 s" in e or "hook" in e for e in rows[ids[1]]["after"])


def test_timely_short_may_open_with_the_big_news_number():
    from types import SimpleNamespace as NS

    from glivarao.studio.short_retention import issues

    sc = NS(format="short", title="ACA help ends soon",
            scenes=[NS(narration="You could lose $1,350 in help. But here's why. Check HealthCare.gov now. "
                                 "Don't lose that $1,350.")])
    assert any("big abstract number" in i for i in issues(sc))
    assert not any("big abstract number" in i for i in issues(sc, timely=True))
