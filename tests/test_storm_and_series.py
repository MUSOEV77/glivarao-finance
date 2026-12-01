"""Retry-storm cap, series parts are not duplicates, analytics without a YouTube token."""
from datetime import timedelta
from types import SimpleNamespace

from glivarao.content.format_writer import write_long_format
from glivarao.studio import originality
from tests.test_authenticity import DAY, TAKE, brief


def test_series_part_is_not_a_same_topic_duplicate(store):
    b = brief()
    part1 = write_long_format(b, "explainer", TAKE)
    originality.record(store, part1, b.topic_key, DAY - timedelta(days=3))
    hist = originality.load_history(store)
    part2 = write_long_format(b, "explainer", "A different take for part two.", used_lines=[part1.hook])
    normal = originality.check(part2, b.topic_key, hist, DAY)
    series = originality.check(part2, b.topic_key, hist, DAY, allow_topic=b.topic_key)
    assert any("same topic" in r for r in normal.reasons)
    assert not any("same topic" in r for r in series.reasons)


def test_replacement_rounds_are_capped(monkeypatch, store, tmp_path):
    from glivarao import daily_v2

    calls = []
    monkeypatch.setattr(daily_v2, "_still_needed_today", lambda s, st, d: 3)
    monkeypatch.setattr(daily_v2, "run_daily_v2", lambda *a, **k: calls.append(1) or SimpleNamespace(jobs=[], note=""))
    import glivarao.studio.delivery as delivery
    import glivarao.studio.pause as pause
    monkeypatch.setattr(delivery, "due", lambda s, st: (False, {"start": DAY, "why": "test"}))
    monkeypatch.setattr(pause, "guard", lambda *a, **k: None)
    store.kv_set(f"daily_done:{DAY.isoformat()}", "1")
    settings = SimpleNamespace(db_path=str(tmp_path / "db.sqlite3"), output_dir=str(tmp_path), pace_mode="weekly")
    lock = tmp_path / "daily.lock"
    for _ in range(4):
        try:
            daily_v2.supervised_daily(settings, store, today=DAY, send=False, lock_path=lock, scheduled=True,
                                      notifier=lambda *a: None)
        except Exception:
            pass
    rounds = int(store.kv_get(f"daily_replacements:{DAY.isoformat()}", "0"))
    assert rounds == daily_v2.MAX_REPLACEMENT_ROUNDS


def test_queued_batch_part_already_made_is_set_aside(store, monkeypatch):
    from datetime import date

    from glivarao.studio import batch, planner
    from glivarao.studio.queue import TopicQueue

    store.kv_set("batch_mode", "on")
    e = batch.plan(batch.topics(store))[0]
    q = TopicQueue(store)
    [item] = q.add_proposals([batch.card_for(store, e)], date(2026, 11, 26))
    q.update(item.id, status="ready")
    assert planner.active_item(store).id == item.id
    batch.mark_done(store, e["topic"], str(e["part"]), _long_job(store))
    import glivarao.studio.pause as pause
    monkeypatch.setattr(pause, "guard", lambda *a, **k: None)
    try:
        planner.plan_next(SimpleNamespace(creator_input_wait_hours=0), store, send=False)
    except Exception:
        pass                                   # planning the NEXT topic needs more settings; we check the old one
    by_entry = {(i.card or {}).get("batch", {}).get("entry"): i.status for i in TopicQueue(store).items()}
    assert by_entry[e["id"]] == "skipped"


def _long_job(store):
    return store.create("long", "t").id
