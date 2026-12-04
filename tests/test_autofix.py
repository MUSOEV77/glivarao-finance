"""Small mechanical check failures are fixed in code (studio/autofix.py), not rejected."""
from glivarao.compliance import absolute_claim_issues, evergreen_issues
from glivarao.models import Scene, Script
from glivarao.studio import short_retention
from glivarao.studio.autofix import autofix


def short(first: str, rest: str = "But here's the catch. Check your stub on payday.", thumb: str = "Check Pay") -> Script:
    return Script(format="short", topic="Pay stub", title="Pay stub check #Shorts", description="d",
                  thumbnail_text=thumb, scenes=[Scene(heading="h", narration=f"{first} {rest}"),
                                                Scene(heading="h2", narration="Here is why it matters.")])


def first_of(s: Script) -> str:
    return short_retention.spoken(s)[0]


def test_you_may_opener_becomes_a_question_and_passes_the_hook_rule():
    for opener, want in [("You may be letting yearly bills surprise you.", "Are you letting yearly bills surprise you?"),
                         ("You may leave idle cash earning almost nothing.",
                          "Do you leave idle cash earning almost nothing?"),
                         ("You treat a big refund like a bonus.", "Do you treat a big refund like a bonus?")]:
        s = short(opener).model_copy(update={"variety_slot": 0})
        errs = [f"Short retention: {i}" for i in short_retention.issues(s)]
        assert any("first sentence" in e for e in errs)
        fixed, changes = autofix(s, errs)
        assert first_of(fixed) == want and changes
        assert not any("first sentence" in i for i in short_retention.issues(fixed))


def test_absolute_words_are_hedged():
    s = short("Do you check your pay stub?", "Waiting isn't right for everyone. Returns aren't guaranteed.")
    errs = [f"Overstated: {i}" for i in absolute_claim_issues(s)]
    assert errs
    fixed, _ = autofix(s, errs)
    assert not absolute_claim_issues(fixed)
    assert "may not fit every situation" in fixed.full_narration


def test_time_words_become_evergreen():
    s = short("Do you check your pay stub?", "Open enrollment ends this month, so act this week.")
    errs = ["Not evergreen: " + i for i in evergreen_issues(s)] or ["Not evergreen: time-bound wording: 'this month'"]
    fixed, _ = autofix(s, errs)
    assert "this month" not in fixed.full_narration and "this week" not in fixed.full_narration


def test_unsourced_example_sentence_is_removed_but_facts_stay():
    s = short("Do you check your pay stub?", "For example, say you put $4,000 in and it doubles. The IRS limit is $7,500.")
    fixed, changes = autofix(s, ["1 claim(s) without a source URL: x"], ["For example, say you put $4,000 in"])
    assert "$4,000" not in fixed.full_narration and "$7,500" in fixed.full_narration and changes


def test_nothing_matches_nothing_changes():
    s = short("Do you check your pay stub?")
    fixed, changes = autofix(s, ["Too similar to earlier videos"])
    assert changes == [] and fixed == s


def test_opener_form_rotates_so_shorts_dont_all_open_with_a_question():
    firsts = set()
    for slot in range(3):
        s = short("You keep every dollar at one bank.").model_copy(update={"variety_slot": slot})
        errs = [f"Short retention: {i}" for i in short_retention.issues(s)]
        fixed, changes = autofix(s, errs)
        assert changes and not any("first sentence" in i for i in short_retention.issues(fixed))
        firsts.add(first_of(fixed))
    assert firsts == {"Do you keep every dollar at one bank?", "Careful if you keep every dollar at one bank.",
                      "Big mistake: you keep every dollar at one bank."}
