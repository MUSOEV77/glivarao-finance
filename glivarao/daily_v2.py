"""Daily production v2: autonomous research -> topic selection -> brief + fact sheet -> scripts
(1 long + 2 Shorts) -> finance-only and compliance checks -> narration, music, SFX, animation, captions ->
thumbnails + metadata -> Telegram review package.

NEVER uploads, publishes or schedules anything on YouTube. Paid APIs are used only when ALLOW_PAID_APIS=true.
"""
from __future__ import annotations

import json
import os
import re
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .compliance import check_script
from .config import Settings
from .content.brief import build_brief
from .content.packaging import finalize_description
from .content.writer import paid_writer_allowed, write_with_claude
from .models import JobStatus, Script
from .research.finance_filter import gate
from .storage import ALLOWED, JobStore

log = logging.getLogger(__name__)
REPEAT_WINDOW_DAYS = 90


@dataclass
class DailyResult:
    topic: str
    writer: str
    jobs: list = field(default_factory=list)  # (job_id, format, status, video_path, note)
    style: str = ""
    note: str = ""            # why nothing was produced (pace, waiting for your input)




def _mark_used(store: JobStore, today: date, topic_key: str, category: str = "", family: str = "", angle: str = "",
               key: str = "used_topics", news: bool = False) -> None:
    hist = json.loads(store.kv_get(key, "[]"))
    if any(h[1] == topic_key and h[0] == today.isoformat() for h in hist):
        return
    hist.append([today.isoformat(), topic_key, category, family, angle, bool(news)])
    store.kv_set(key, json.dumps(hist[-500:]))


def finance_only_check(script: Script) -> tuple[bool, str]:
    """Gate 2: the finished script must itself pass the finance-only filter (no politics/news/etc.)."""
    text = " ".join([script.title] + [s.narration for s in script.scenes])
    return gate(text)


def pace_check(store: JobStore, today: date, settings: Settings) -> tuple[bool, str]:
    """LONG_VIDEOS_PER_MONTH long videos, spread evenly through the month and produced PRODUCTION_LEAD_DAYS ahead
    (never more than the month's share so far), at least MIN_DAYS_BETWEEN_LONG days apart. When the buffer of
    approved long videos is low, the next one may be made early (still within the monthly total)."""
    from .studio import buffer

    if getattr(settings, "pace_mode", "monthly") == "weekly":   # Mon-Sun: exactly 4 long + 21 Shorts a week
        from .studio import week

        n_long, _, why = week.today_quota(store, settings, today)
        return (True, "") if n_long else (False, f"weekly pace: no long video due today ({why})")
    dates = [date.fromisoformat(d) for d in json.loads(store.kv_get("long_dates", "[]"))]
    made, due = buffer.long_due(store, today, settings)
    target = settings.long_videos_per_month
    low = buffer.status(store, settings)
    behind = low["low_long"] and low["ready_long"] + low["review_long"] < settings.buffer_long
    if made >= target:
        return False, f"monthly pace reached ({made}/{target} long videos this month)"
    if made >= due and not behind:
        return False, f"on pace: {made} of {target} long videos so far this month (next one is due later)"
    if dates and (today - max(dates)).days < settings.min_days_between_long:
        return False, f"last long video was {(today - max(dates)).days} day(s) ago (minimum gap " \
                      f"{settings.min_days_between_long})"
    return True, ""


def _remind(settings: Settings, store: JobStore, send: bool) -> str:
    from .studio.queue import TopicQueue

    q = TopicQueue(store)
    waiting, proposed = q.awaiting_input(), [i for i in q.items() if i.status == "proposed"]
    if waiting:
        note = "Waiting for your take on: " + "; ".join(f"\"{i.topic}\"" for i in waiting[:5]) + \
               ". Reply to my question in Telegram (text or voice note) and I'll make it on the next run."
    elif proposed:
        note = f"{len(proposed)} topic ideas are waiting for you to pick. Tap ✅ on the ones you want."
    else:
        note = "Your topic queue is empty. New ideas arrive on Sunday (or run: python -m glivarao propose-topics)."
    if send:
        _notify(settings, "GLIVARAO: nothing to produce today. " + note)
    return note


def _write_long(brief, style, creator, used, paid, settings, variant=0, store=None):
    from .content.format_writer import write_long_format
    from .studio import variety

    vs = variety.next_slot(store, "long") if store is not None else None
    if paid:
        from .studio import costs

        t = costs.new_draft("long")
        with costs.tag(t):
            s = write_with_claude(brief, "long", settings, style=style, creator_text=creator, avoid_lines=used,
                                  variety_slot=vs, previous=variety.previous(store, "long") if store else None,
                                  avoid_numbers=_avoid_numbers(store),
                                  hook=variety.required_hook(store, "long") if store else None,
                                  avoid_hooks=variety.recent_hooks(store, "long") if store else None)
        return s.model_copy(update={"cost_tag": t, "variety_slot": vs})
    return write_long_format(brief, style, creator, used, variant=variant).model_copy(update={"variety_slot": vs})


def _write_shorts(brief, style, n, used, paid, settings, store=None, angles=None):
    from .content.format_writer import write_shorts_format
    from .studio import variety

    def vs(i):
        return variety.next_slot(store, "short", i) if store is not None else None

    if not paid:
        return [x.model_copy(update={"variety_slot": vs(i)})
                for i, x in enumerate(write_shorts_format(brief, style, n=n, used_lines=used))]
    if not angles:                 # Short formats rotate: consecutive Shorts never share a format
        from .studio.repetition import SHORT_FORMATS, next_short_formats

        angles = next_short_formats(store, n) if store is not None else list(SHORT_FORMATS[:n])
    from .studio import costs

    out, taken = [], []
    for i, a in enumerate(angles[:n]):
        hk = variety.required_hook(store, "short", tuple(taken)) if store is not None else None
        taken.append(hk)
        t = costs.new_draft("short")
        prev = (variety.previous(store, "short") if i == 0 else
                variety.script_fingerprint(out[-1])) if store is not None else None
        with costs.tag(t):
            s = write_with_claude(brief, "short", settings,
                                  angle=a if "Not a cut-down" in a else a + ". Not a cut-down of the long video.",
                                  avoid_lines=used, variety_slot=vs(i), previous=prev,
                                  avoid_numbers=_avoid_numbers(store), hook=hk,
                                  avoid_hooks=(variety.recent_hooks(store, "short") + taken[:-1])[-3:]
                                  if store is not None else None)
        out.append(s.model_copy(update={"style": f"short_{i}", "cost_tag": t, "variety_slot": vs(i)}))
    return out


MAX_REPLACEMENT_ROUNDS = 1   # extra paid rounds per day when videos were rejected (no retry storms)


def _avoid_numbers(store) -> set[str]:
    if store is None:
        return set()
    from .studio.repetition import recent_examples
    from .studio.week import today_tk

    return recent_examples(store, today_tk())


def _originality_gate(script, brief, today, history, settings, paid, used, regen, series: bool = False):
    """Check against earlier scripts; rewrite up to twice; returns (script, Similarity).
    series=True: a batch part (Part 2 after Part 1) - the same topic is intended, so the 'same topic in the same
    format' rule is skipped for long videos; phrase, structure and opening-line checks still apply."""
    from .studio import originality

    allow = brief.topic_key if series and script.format == "long" else None
    sim = originality.check(script, brief.topic_key, history, today, settings.similarity_max_phrase,
                            settings.similarity_max_structure, allow_topic=allow)
    for attempt in range(2):
        if sim.ok:
            break
        log.info("originality: %s; rewriting (attempt %d)", "; ".join(sim.reasons), attempt + 1)
        if paid:
            from .scriptgen.claude import rewrite_for_originality

            from .studio import costs

            from .scriptgen.claude import RewriteBudgetReached

            t, vs_ = script.cost_tag, script.variety_slot
            try:
                with costs.tag(t):
                    script = rewrite_for_originality(script, sim.reasons, sim.repeated_phrases, settings)
            except RewriteBudgetReached as exc:      # this video already had its one rewrite
                log.info("originality: %s", exc)
                break
            script = script.model_copy(update={"cost_tag": t, "variety_slot": vs_})
        else:
            script = regen(attempt + 1)
        sim = originality.check(script, brief.topic_key, history, today, settings.similarity_max_phrase,
                                settings.similarity_max_structure, allow_topic=allow)
    return script, sim


def run_daily_v2(settings: Settings, store: JobStore, today: date | None = None, research_dir: Path | None = None,
                 send: bool = True, workers: int | None = None, shorts: int | None = None,
                 ignore_input_wait: bool = False, deliver_day: date | None = None,
                 only_shorts: bool = False) -> DailyResult:
    from .research.run import run_research
    from .studio import originality
    from .studio.bot import format_history, push_format
    from .studio.formats import FORMATS, choose_format
    from .studio.queue import TopicQueue

    from .studio.pause import guard

    guard(settings, "daily production")
    import time as _time

    _t0 = _time.monotonic()
    today = today or date.today()
    if held_videos(store):  # videos held for the voice go first (they are already scripted and approved by checks)
        try:                # a broken held video never stops today's production (each job is also isolated)
            retry_held_videos(settings, store, send=send, workers=workers)
        except Exception:   # noqa: BLE001
            log.exception("retry of held videos failed; continuing with today's production")
    from .studio import buffer as _buffer

    if shorts is None:
        shorts = _buffer.shorts_quota(store, today, settings, _buffer.status(store, settings))
    research_dir = research_dir or Path("reports/research")
    cached = research_dir / f"{today.isoformat()}.json"
    paid = paid_writer_allowed(settings)
    if settings.writer != "free" and not paid and not settings.dry_run:
        # Claude only: never the template writer in production (Shorts included)
        return _hold_for_writer(settings, store, today, "today's videos",
                                "paid APIs are switched off (ALLOW_PAID_APIS=false)", send)
    item, creator, style = None, "", None
    shorts_only, pace_note, short_why = False, "", []
    if settings.topic_mode == "queue":  # manual mode: only topics YOU picked from the weekly ideas
        ok, why = pace_check(store, today, settings)
        if not ok:
            return DailyResult("", "skipped", note=why)
        ready = [i for i in TopicQueue(store).ready()
                 if i.creator_input.strip() or not settings.require_creator_input]
        if not ready:
            return DailyResult("", "waiting", note=_remind(settings, store, send))
        item = ready[0]
    else:  # automatic (default): research picks the topic; your take is optional within a time window
        from .studio.planner import input_window_over, plan_next

        ok, why = (False, "the batch topic's Shorts are done; filling the other Short slots") if only_shorts else \
            pace_check(store, today, settings)
        if ok:
            item = plan_next(settings, store, today, research_dir, send)
            if item is None:
                ok, why = False, "no long-video topic passed today's checks (no repeats, rotation)"
            elif item.status == "awaiting_input" and not input_window_over(item, settings) and not ignore_input_wait:
                ok, why = False, (f"waiting up to {settings.creator_input_wait_hours:g} h for your take on "
                                  f"\"{item.topic}\" (announced in Telegram)")
        if not ok:  # no long video today: today's Shorts get their own topic
            item = None
            if settings.shorts_per_day <= 0:
                return DailyResult("", "skipped", note=why)
            shorts_only = True
            pace_note = why
    batch_angles: list[str] = []
    from .studio import shorts_pool as _pool

    pool_on, pool_quota = paid and _pool.active(store), 0     # ALL Shorts come from the Shorts topic pool
    if not shorts_only:
        card, creator, style = item.card, item.creator_input, item.format
        report = json.loads(cached.read_text()) if cached.exists() else {"ranked": []}
        if card.get("batch"):        # batch test: this part's Shorts = the topic's single ideas for it
            from .studio import batch as _batch

            batch_angles = _batch.short_angles(store, card)[:1]    # one Short from today's long topic
            quota, shorts = shorts, min(shorts, len(batch_angles))
        if pool_on:              # no Short written from the long topic: today's Shorts are pool topics
            pool_quota, shorts, batch_angles = shorts if not card.get("batch") else quota, 0, []
    else:
        from .studio import batch as _batch

        if pool_on:          # Shorts: their own topic pool only (no batch / research fallback)
            return make_pool_shorts(settings, store, shorts, today, send=send, workers=workers,
                                    deliver_day=deliver_day, note=pace_note)
        bt = _batch.next_short_topic(store, today) if _batch.active(store) else None
    if shorts_only and bt is not None:          # batch topics first (round-robin, one pillar once a day)
        card = _batch.short_card(store, bt)
        report = {"ranked": []}
        style = "explainer"
        quota, shorts = shorts, 1               # one Short per topic; the next one gets another topic
        b = card["batch_short"]
        if b["idea"]:
            batch_angles = [f"ONE single idea only: {b['idea']}. Build it on this fact: {b['fact']} Its own hook "
                            "in the first two seconds."]
    elif shorts_only:
        from .studio.autopick import pick_topic

        report = json.loads(cached.read_text()) if cached.exists() else run_research(today, research_dir, store)
        from .studio.planner import active_item

        planned = active_item(store)  # never collide with the long video that is waiting for your take
        recent_long = {h[1] for h in json.loads(store.kv_get("used_topics", "[]"))[-3:]}
        from .studio.repetition import recent_topics

        card, short_why, _ = pick_topic(report, store, free_writer=not paid, history_key="used_short_topics",
                                        recent_videos=10, family_gap=0,
                                        exclude=recent_long | ({planned.key} if planned else set()) |
                                        recent_topics(store, today), today=today)
        if card is None:
            return DailyResult("", "skipped", note=f"{pace_note}; no Shorts topic passed today's checks")
        from .studio.pillars import pillar_of

        if getattr(pillar_of(card["key"]), "key", card["key"]) in _batch.pillars_today(store, today):
            return DailyResult("", "skipped", note=f"{pace_note}; research topic's pillar already used today")
        style = "explainer"
        quota = shorts
    brief = build_brief(card, today)
    if not settings.dry_run:   # the topic's library facts (e.g. HHS poverty guidelines) re-checked on official pages
        from .studio.fact_library import verify_brief

        for note in verify_brief(brief):
            log.warning("fact: %s", note)
    if not style:
        style = choose_format(brief, format_history(store))
        push_format(store, style)
    used = originality.used_lines(store)
    writer = "claude" if paid else "free (format templates + research data + exact math)"
    history = originality.load_history(store)
    from .scriptgen.claude import ClaudeUnavailable

    try:
        if shorts_only:
            long_script, drafts = None, []
        else:
            long_script, long_sim = _originality_gate(
                _write_long(brief, style, creator, used, paid, settings, store=store), brief, today, history, settings, paid, used,
                lambda k: _write_long(brief, style if k < 2 else choose_format(brief, [style]), creator, used, paid,
                                      settings, variant=k, store=store), series=bool(card.get("batch")))
            drafts = [(long_script, long_sim)]
            if paid:  # which backend actually wrote it (Claude on Vertex / Anthropic API, or the Gemini fallback)
                from .scriptgen.claude import LAST_WRITER

                if LAST_WRITER.get("name"):
                    writer = LAST_WRITER["name"] + (f" — Claude failed: {LAST_WRITER['note'][:120]}"
                                                    if LAST_WRITER.get("note") else "")
        lead_style = long_script.style if long_script is not None else style
        lead_hook = long_script.hook if long_script is not None else ""
        # Shorts are checked against past videos and each other. Sharing a line with their own companion long video
        # is normal (they point to it); their own hook and point are enforced below and by the writer.
        session = list(history)
        for sh in _write_shorts(brief, lead_style, shorts, used + [lead_hook], paid, settings, store=store,
                                angles=batch_angles or None):
            alternates: list = []

            def regen(k, sh=sh, alternates=alternates):  # free writer only (paid drafts are rewritten by Claude)
                if not alternates:
                    taken = {d[0].style for d in drafts}
                    alternates += [x for x in _write_shorts(brief, lead_style, 5, used + [sh.hook],
                                                            False, settings) if x.style not in taken]
                return alternates.pop(0) if alternates else sh

            sh, sim = _originality_gate(sh, brief, today, session, settings, paid, used, regen)
            if sh.hook and lead_hook and sh.hook.strip().lower() == lead_hook.strip().lower():
                sim.ok = False
                sim.reasons.append("the Short reuses the long video's opening line")
            drafts.append((sh, sim))
            session.append(originality.entry(sh, brief.topic_key, today))
    except ClaudeUnavailable as exc:  # Claude only: hold today's production, alert once, retry hourly
        return _hold_for_writer(settings, store, today, brief.topic, str(exc), send)
    _release_writer_hold(settings, store, send)
    from .studio.delivery import record_duration

    record_duration(store, "script", _time.monotonic() - _t0)
    result = DailyResult(brief.topic, writer, style=("Shorts only" if shorts_only else
                                                     FORMATS.get(lead_style or "", FORMATS["explainer"]).label),
                         note=pace_note)
    from .studio.autopick import angle_text

    if shorts_only:
        _mark_used(store, today, brief.topic_key, brief.category, brief.family, angle_text(card),
                   key="used_short_topics")
    else:
        from .studio.pillars import is_news

        _mark_used(store, today, brief.topic_key, brief.category, brief.family, angle_text(card), news=is_news(card))

    _produce_drafts(drafts, brief, creator, writer, paid, card, item, report, today, settings, store, send, workers,
                    result, deliver_day=deliver_day)

    produced = [j for j in result.jobs if j[2] in ("rendered", "pending_approval", "held")]  # held = made later
    made_shorts = sum(j[1] == "short" for j in produced)
    if made_shorts:
        _buffer.record_shorts(store, today, made_shorts)
    if any(j[1] == "long" for j in produced):
        dates = json.loads(store.kv_get("long_dates", "[]")) + [today.isoformat()]
        store.kv_set("long_dates", json.dumps(dates[-200:]))
    if item is not None and produced:
        TopicQueue(store).update(item.id, status="produced", produced_on=today.isoformat(),
                                 jobs=[j[0] for j in result.jobs])
    from .studio import batch as _bt

    if made_shorts:
        _bt.note_pillar(store, today, card["key"])
    if shorts_only and card.get("batch_short") and quota > 1:   # next Short: another topic/pillar (one try each;
        more = run_daily_v2(settings, store, today=today, research_dir=research_dir, send=send, workers=workers,
                            shorts=quota - 1, deliver_day=deliver_day, only_shorts=True)   # failures: next run)
        result.jobs += more.jobs
    if card.get("batch"):
        from .studio import batch as _batch

        _batch.record_jobs(store, card, result.jobs, settings.output_dir)
        rest = quota - made_shorts
        if rest > 0 and not only_shorts and not pool_on:   # keep 3 Shorts a day: the other slots are other topics/pillars
            more = run_daily_v2(settings, store, today=today, research_dir=research_dir, send=send, workers=workers,
                                shorts=rest, deliver_day=deliver_day, only_shorts=True)
            result.jobs += more.jobs
            if more.note:
                result.note = (result.note + "; " if result.note else "") + more.note
    if pool_on and not shorts_only and pool_quota > 0:
        more = make_pool_shorts(settings, store, pool_quota, today, send=send, workers=workers,
                                deliver_day=deliver_day)
        result.jobs += more.jobs
        if more.note:
            result.note = (result.note + "; " if result.note else "") + more.note
    return result


def _produce_drafts(drafts, brief, creator, writer, paid, card, item, report, today, settings, store, send, workers,
                    result, retry: bool = True, deliver_day: date | None = None) -> None:
    """Fact-check, sponsor/evergreen rewrite, compliance, then render + Telegram review for every draft (shared by the
    daily run, make-now and retry-rejected). Charts that aren't built from fact-sheet data are removed. A draft
    rejected by compliance is fixed ONCE by Claude with the exact reasons and the fact sheet, and checked again."""
    import time as _time

    from .studio import delivery

    def _done(r, t0):
        if r[2] in ("rendered", "pending_approval"):
            spent = _time.monotonic() - t0
            delivery.record_duration(store, r[1], spent)
            if deliver_day is not None and send:
                delivery.delivered(settings, store, deliver_day, r, spent, _notify)

    for script, sim in drafts:
        t0 = _time.monotonic()
        r = _produce_one(script, sim, brief, creator, writer, paid, card, item, report, today, settings, store, send,
                         workers)
        result.jobs.append(r)
        _done(r, t0)
        if r[2] == "rejected_compliance" and retry and paid:
            fixed = _fix_rejected(r[0], brief, settings, store)
            if fixed is not None:
                result.note = (result.note + "; " if result.note else "") + f"{r[0]} fixed by Claude, checked again"
                r2 = _produce_one(fixed, sim, brief, creator, writer, paid, card, item, report, today, settings, store,
                                  send, workers, final=True)
                result.jobs.append(r2)
                _done(r2, t0)
                chain = json.loads(store.kv_get("fixed_from", "{}"))
                chain[r2[0]] = r[0]
                store.kv_set("fixed_from", json.dumps(chain))


def _fix_rejected(job_id: str, brief, settings: Settings, store: JobStore):
    """Claude rewrites a rejected script with the exact rejection reasons + the fact sheet (None if unavailable)."""
    from .models import Script as _Script
    from .scriptgen.claude import ClaudeUnavailable, rewrite_for_compliance

    cfile = settings.output_dir / job_id / "compliance.txt"
    errs = [ln[7:] for ln in (cfile.read_text().splitlines() if cfile.exists() else []) if ln.startswith("ERROR: ")]
    facts = [f"{f.text} [{f.source or f.kind}{' ' + f.url if f.url else ''}]" for f in brief.facts]
    log.warning("%s rejected (%s); asking Claude to fix it once", job_id, "; ".join(errs)[:200])
    try:
        from .studio import costs

        old = _Script.model_validate_json(Path(store.get(job_id).script_path).read_text())
        errs = errs or ["failed the automatic checks"]
        from .studio import variety

        if old.variety_slot is None:       # made before the rotation existed: give it the next slot
            old = old.model_copy(update={"variety_slot": variety.next_slot(store, old.format)})
        hk = variety.slot(old.variety_slot)["hook"]     # keep the rotation; never repeat the last video
        prev = variety.previous(store, old.format) or {}
        errs = errs + [f"HOOK TYPE for this video: {hk}: {variety.HOOK_HOW[hk]}" +
                       (f" (the previous video used '{prev.get('hook_type')}' and opened with "
                        f"\"{prev.get('opening', '')[:120]}\")" if prev else "")]
        with costs.tag(job_id):   # the fix's cost belongs to the video that replaces this one
            fixed = rewrite_for_compliance(old, errs, facts, settings)
        return fixed.model_copy(update={"cost_tag": job_id, "variety_slot": old.variety_slot})
    except ClaudeUnavailable as exc:
        log.warning("fix of %s skipped: Claude unavailable (%s)", job_id, exc)
        return None


VARIETY_ERR = re.compile(r"same (?:structure|hook type|opening line|ending line) as the previous video")


def _fix_hook(script, warning: str, settings: Settings, job_id: str):
    """Rewrite ONLY scene 0 (the hook) with the VARIETY warning's own suggestion; every other scene, fact,
    number and source stays exactly as it was. Returns the new script, or None (keep the WARN)."""
    from .scriptgen.claude import ClaudeUnavailable, rewrite_hook
    from .studio import costs

    try:
        with costs.tag(job_id):
            new = rewrite_hook(script, warning.split(": ", 2)[-1], settings)
    except (ClaudeUnavailable, Exception) as exc:  # noqa: BLE001  e.g. the one-rewrite budget: keep the WARN
        log.info("%s: hook not rewritten (%s)", job_id, exc)
        return None
    if not new.scenes or not new.scenes[0].narration.strip():
        return None
    s0 = script.scenes[0].model_copy(update={"narration": new.scenes[0].narration})
    first = re.split(r"(?<=[.!?])\s+", s0.narration.strip())[0]
    return script.model_copy(update={"scenes": [s0] + list(script.scenes[1:]), "hook": first[:200]})


def _produce_one(script, sim, brief, creator, writer, paid, card, item, report, today, settings, store, send,
                 workers, final: bool = False) -> tuple:
    from .studio import factcheck

    script, dropped = factcheck.sanitize_charts(script, brief)   # charts only from fact-sheet data
    if dropped:
        log.warning("charts removed (values not on the fact sheet): %s", "; ".join(dropped))
    job = store.create(script.format, brief.topic)
    from .studio import costs

    costs.link(script.cost_tag, job.id, cost_dir(settings))   # the draft's writing cost belongs to this video
    with costs.tag(job.id):
        return _produce_job(job, script, sim, brief, creator, writer, paid, card, item, report, today, settings,
                            store, send, workers, final)


def _produce_job(job, script, sim, brief, creator, writer, paid, card, item, report, today, settings, store, send,
                 workers, final: bool = False) -> tuple:
    from .studio import factcheck

    out = settings.output_dir / job.id
    out.mkdir(parents=True, exist_ok=True)
    vslot = script.variety_slot
    (out / "brief.json").write_text(brief.to_json())
    (out / "fact_sheet.md").write_text(brief.fact_sheet_md())
    claims = factcheck.check_claims(script, brief, creator)
    missing = factcheck.needs_source(claims)
    if missing and paid:  # every claim needs a source URL: ask Claude to source or remove the rest
        from .scriptgen.claude import ClaudeUnavailable, rewrite_for_sources

        try:
            script = rewrite_for_sources(script, [c.text for c in missing], settings)
            claims = factcheck.check_claims(script, brief, creator)
            missing = factcheck.needs_source(claims)
        except ClaudeUnavailable as exc:  # keep the draft; it is rejected below for the unsourced claims
            log.warning("source rewrite skipped for %s: Claude unavailable (%s)", job.id, exc)
    from .compliance import absolute_claim_issues, evergreen_issues, has_what_to_do, retention_issues, sponsor_issues

    issues = sponsor_issues(script)
    ever = [] if brief.timely else evergreen_issues(script)
    from .studio import variety

    prev_video = variety.previous(store, script.format)
    sheet = [f.text for f in brief.facts]
    from .studio.repetition import example_issues as _ex, topic_issues as _top

    from .compliance import is_hook_issue

    ret = [i for i in retention_issues(script, prev_video)
           if script.format != "long" or is_hook_issue(i)]        # long: warnings don't cost a rewrite
    hold = ret + absolute_claim_issues(script, sheet) + _ex(script, store, today, sheet) + _top(script, brief)
    pool = bool(card and card.get("pool"))     # pool Shorts are never rewritten: a failure -> a new concept
    if (issues or ever or hold or not has_what_to_do(script)) and paid and not pool:  # sponsor, evergreen, retention, "What to do"
        from .scriptgen.claude import ClaudeUnavailable, rewrite_for_sponsor

        try:
            script = rewrite_for_sponsor(script, issues, not has_what_to_do(script), settings,
                                         evergreen_issues=ever, retention_issues=hold)
            claims = factcheck.check_claims(script, brief, creator)
            missing = factcheck.needs_source(claims)
        except ClaudeUnavailable as exc:  # keep the draft; the compliance check below rejects it
            log.warning("sponsor rewrite skipped for %s: Claude unavailable (%s)", job.id, exc)
    from .compliance import align_title

    script = align_title(script.model_copy(update={"variety_slot": vslot}))   # title reuses the hook's key word
    try:                               # FRED charts get real yearly data; if FRED can't answer, the chart is dropped
        from .pipeline import _fill_real_data

        for note in _fill_real_data(script, settings):
            log.info("FRED: %s", note)
    except Exception as exc:  # noqa: BLE001  never invent numbers: no data = no chart
        log.warning("FRED data unavailable (%s): chart dropped", exc)
        for sc in script.scenes:
            if sc.chart.source.upper().startswith("FRED:"):
                sc.chart.kind = "none"
    (out / "fact_check.md").write_text("# " + factcheck.report(claims, limit=500).replace("\n", "\n\n") + "\n")
    job.script_path = str(out / "script.json")
    Path(job.script_path).write_text(script.model_dump_json(indent=2))
    store.transition(job, JobStatus.SCRIPTED, f"{writer}; {script.style}; {script.word_count} words")

    from .studio.repetition import example_issues, topic_issues

    def checks(script, missing):
        ok, why = finance_only_check(script)
        report_c = check_script(script, enforce_length=paid, evergreen=not brief.timely, retention=True,
                                previous_video=prev_video)
        for issue in example_issues(script, store, today, sheet) + topic_issues(script, brief):   # block
            (report_c.errors if paid else report_c.warnings).append(f"Repeat/topic: {issue}")
        for issue in absolute_claim_issues(script, sheet):     # literally true for the viewer, or on the sheet
            (report_c.errors if paid else report_c.warnings).append(f"Overstated: {issue}")
        if pool:
            from .studio.short_retention import issues as _short_ret

            report_c.errors += [f"Short retention: {i}" for i in _short_ret(script, timely=brief.timely)]
        if not ok:
            report_c.errors.append(f"Finance-only gate failed: {why}")
        if not sim.ok:
            report_c.errors.append("Too similar to earlier videos even after rewriting: " + "; ".join(sim.reasons))
        if missing:
            report_c.errors.append(f"{len(missing)} claim(s) without a source URL: "
                                   + " | ".join(c.text[:80] for c in missing[:3]))
        return report_c

    report_c = checks(script, missing)
    hook_warn = [w for w in report_c.warnings if "VARIETY" in w and "hook type" in w]
    if paid and report_c.ok and hook_warn:     # ONE retry: rewrite only the hook (scene 0), then check again
        fixed = _fix_hook(script, hook_warn[0], settings, job.id)
        if fixed is not None:
            claims2 = factcheck.check_claims(fixed, brief, creator)
            fixed = align_title(fixed)
            rep2 = checks(fixed, factcheck.needs_source(claims2))
            if rep2.ok and not [w for w in rep2.warnings if "VARIETY" in w and "hook type" in w]:
                script, claims, report_c = fixed, claims2, rep2
                job.script_path = str(out / "script.json")
                Path(job.script_path).write_text(script.model_dump_json(indent=2))
                (out / "fact_check.md").write_text("# " + factcheck.report(claims, limit=500).replace("\n", "\n\n")
                                                   + "\n")
                log.info("%s: hook rewritten for variety (scene 0 only)", job.id)
    if report_c.errors and paid:          # small mechanical failures are fixed in code, not rejected (no LLM call)
        from .studio.autofix import autofix

        fixed, fixes = autofix(script, report_c.errors, [c.text for c in missing])
        if fixes:
            fixed = align_title(fixed)
            claims2 = factcheck.check_claims(fixed, brief, creator)
            rep2 = checks(fixed, factcheck.needs_source(claims2))
            if len(rep2.errors) < len(report_c.errors):
                script, claims, report_c = fixed, claims2, rep2
                missing = factcheck.needs_source(claims2)
                Path(job.script_path).write_text(script.model_dump_json(indent=2))
                (out / "fact_check.md").write_text("# " + factcheck.report(claims, limit=500).replace("\n", "\n\n")
                                                   + "\n")
                report_c.warnings += [f"auto-fixed: {f}" for f in fixes]
                log.info("%s: auto-fixed in code: %s", job.id, "; ".join(fixes))
    if final and report_c.errors and all(VARIETY_ERR.search(e) for e in report_c.errors):
        # after 2 rewrites only the variety check still fails: send it, with a warning in the review
        report_c.warnings += [f"⚠ VARIETY (sent anyway after 2 rewrites): {e}" for e in report_c.errors]
        report_c.errors = []
        log.warning("%s: only the variety check failed after 2 rewrites; sent with a warning", job.id)
    (out / "compliance.txt").write_text(report_c.summary() + "\n\n" + sim.summary())
    if report_c.ok:                       # claim its example numbers now: later drafts today can't reuse them
        from .studio.repetition import record_examples
        from .studio.week import today_tk

        record_examples(store, script, today_tk(), sheet)
    if not report_c.ok:
        store.transition(job, JobStatus.REJECTED_COMPLIANCE, report_c.summary()[:500])
        return (job.id, script.format, "rejected_compliance", None, report_c.errors[0])
    ctx = {"writer": writer, "creator": creator, "item_id": item.id if item is not None else None, "card": card,
           "date": today.isoformat(), "compliance": report_c.summary(),
           "sim": {"summary": sim.summary(), "phrase_overlap": sim.phrase_overlap,
                   "structure_ratio": sim.structure_ratio}}
    return render_and_review(job, script, brief, claims, ctx, settings, store, send, workers, report=report,
                             item=item)


class Busy(RuntimeError):
    pass


def make_pool_shorts(settings: Settings, store: JobStore, n: int, today: date, send: bool = True,
                     workers: int | None = None, deliver_day: date | None = None, note: str = "") -> DailyResult:
    """n Shorts from the Shorts topic pool (studio/shorts_pool.py): one idea each, a different topic and category
    each time, the retention rules in the prompt and the checks. A Short that fails any check (originality,
    retention, words, evergreen, ...) is NOT rewritten: the next pool topic is written as a completely new
    concept instead (at most 2 tries per Short). The topic is marked used only when you approve the Short."""
    from .content.short_fit import trim_to_words
    from .scriptgen.claude import LAST_WRITER, ClaudeUnavailable
    from .studio import buffer as _buffer
    from .studio import originality, shorts_pool
    from .studio.short_retention import PROMPT, WORDS

    result = DailyResult("Shorts pool", "claude", style="Shorts only", note=note)
    made, tries, taken, written = 0, 0, [], []
    fails = 0                                   # 2 paid Shorts rejected in a row: stop (no money burned in a loop)
    while made < n and tries < 2 * n:
        if fails >= 2:
            msg = (f"⛔ GLIVARAO: 2 Shorts in a row failed the checks, so I stopped making Shorts for now "
                   f"({made} of {n} made). Nothing more is spent until the next run. "
                   f"Free fix: python -m glivarao fix-rejected --render")
            log.warning(msg)
            if send:
                from .publish.telegram import notify

                notify(settings, msg)
            break
        t = shorts_pool.next_topic(store, today, tuple(taken))
        if t is None:
            free = shorts_pool.free_count(store, today)
            why = ("Shorts pool: no news-of-the-week topic free today (evergreen Shorts are off; nothing spent)"
                   if os.environ.get("SHORTS_TIMELY_ONLY", "1") != "0" else
                   "Shorts pool: no topic free (all approved in the last 60 days or waiting in review)" if not free
                   else f"Shorts pool: {free} free topic(s) already tried in this run")
            result.note = (result.note + "; " if result.note else "") + why
            break
        taken.append(t.slug)
        dup = originality.topic_repeat(originality.load_history(store), t.key, "short", "short_0", today,
                                       days=14)   # pool Shorts: a written topic rests 2 weeks
        if dup:                         # would be rejected as a duplicate: skip it before paying the writer
            log.info("pool Short %s skipped before writing: %s", t.slug, dup)
            continue
        tries += 1
        written.append(t.topic)
        card = shorts_pool.card(t)
        brief = build_brief(card, today)
        if t.slug in shorts_pool.TIMELY_SLUGS:      # "new numbers for 2027": the year belongs in the title
            brief.timely = True
        if not settings.dry_run:
            from .studio.fact_library import verify_brief

            for fnote in verify_brief(brief):
                log.warning("fact: %s", fnote)
        used, history = originality.used_lines(store), originality.load_history(store)
        from .studio.repetition import next_short_formats

        fmt = next_short_formats(store, 1)[0]        # the Short's FORMAT rotates too: not every Short is alike
        angle = (f"ONE idea only: {t.idea}. Finance-psychology category: {t.category}. FORMAT for this Short: {fmt}. "
                 f"A new topic, angle, hook, story and example: nothing GLIVARAO used in the last 30 days.\n{PROMPT}")
        take = shorts_pool.HOST_TAKES.get(shorts_pool.LONG_TOPIC.get(t.slug, ""))
        if take:                        # the channel owner's own view (his words, translated): one line near the end
            angle += (f"\nHOST'S OWN VIEW: put this sentence word for word as the second-to-last sentence, then the "
                      f"last line: \"{take}\" Keep the whole Short inside the word limit.")
        try:
            sh = _write_shorts(brief, "explainer", 1, used, True, settings, store=store, angles=[angle])[0]
        except ClaudeUnavailable as exc:
            return _hold_for_writer(settings, store, today, brief.topic, str(exc), send)
        _release_writer_hold(settings, store, send)
        result.writer = LAST_WRITER.get("name") or "claude"
        sh = trim_to_words(sh, WORDS[1])
        shorts_pool.note_generated(store, t, today)
        sim = originality.check(sh, brief.topic_key, history, today, settings.similarity_max_phrase,
                                settings.similarity_max_structure)
        if not sim.ok:                         # too close to an earlier video: a new concept, not a rewrite
            log.info("pool Short %s: %s; next topic", t.slug, "; ".join(sim.reasons))
            fails += 1
            continue
        _produce_drafts([(sh, sim)], brief, "", result.writer, True, card, None, {"ranked": []}, today, settings,
                        store, send, workers, result, retry=False, deliver_day=deliver_day)
        r = result.jobs[-1]
        if r[2] in ("rendered", "pending_approval", "held"):
            made, fails = made + 1, 0
            shorts_pool.link_job(store, r[0], t.slug)
            _buffer.record_shorts(store, today, 1)
            _mark_used(store, today, brief.topic_key, brief.category, brief.family, key="used_short_topics")
        else:
            shorts_pool.release(store, r[0])
            fails += 1
            log.info("pool Short %s rejected (%s); a new concept from the next topic", t.slug, r[4])
    result.topic = ", ".join(written) or "Shorts pool"
    return result


def make_now(settings: Settings, store: JobStore, n: int, short: bool = False, send: bool = True,
             workers: int | None = None, fresh: bool = False) -> DailyResult:
    """Make launch-list video #n NOW (long, or one Short with --short), outside the schedule: official facts
    re-checked, Claude writes it (OpenRouter), same checks as every video, rendered and sent for review in
    Telegram. Respects the pause and never runs at the same time as the daily run. Never publishes."""
    import fcntl
    from dataclasses import replace as _replace

    from .studio import launch_plan, originality
    from .studio.formats import choose_format
    from .studio.bot import format_history
    from .studio.pause import guard

    guard(settings, f"make-now {n}")
    if fresh and not short:
        raise ValueError("--fresh is for Shorts only: make-now N --short --fresh")
    if not fresh and not (1 <= n <= len(launch_plan.LAUNCH) or n in launch_plan.EXTRA):
        raise ValueError(f"launch list has videos 1-{len(launch_plan.LAUNCH)}")
    if not paid_writer_allowed(settings):
        raise ValueError("Claude can't be used (ALLOW_PAID_APIS=false or WRITER=free): Claude only, so nothing is made")
    lock = open(Path(settings.db_path).with_name("daily.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Busy("the daily run (or another make-now) is running right now; try again when it finishes") from None
    try:
        from .studio import shorts_pool as _pool

        if fresh or (short and _pool.active(store)):   # Shorts: from the Shorts topic pool only
            return make_pool_shorts(settings, store, n if fresh else 1, date.today(), send=send, workers=workers,
                                    note=f"make-now {n} --short" + (" --fresh" if fresh else ""))
        v = launch_plan.video(n)
        kept, notes = launch_plan.verify_facts(v)
        for f, note in notes:
            log.warning("launch #%d fact: %s (%s)", n, f.text[:80], note)
        card = _replace(v, facts=kept).card()
        today = date.today()
        brief = build_brief(card, today)
        if not settings.dry_run:
            from .studio.fact_library import verify_brief

            for note in verify_brief(brief):
                log.warning("fact: %s", note)
        style = v.format or choose_format(brief, format_history(store))
        used, history = originality.used_lines(store), originality.load_history(store)
        from .scriptgen.claude import LAST_WRITER, ClaudeUnavailable

        try:
            if short:
                sh = _write_shorts(brief, style, 1, used, True, settings, store=store)[0]
                drafts = [_originality_gate(sh, brief, today, history, settings, True, used, lambda k: sh)]
            else:
                drafts = [_originality_gate(_write_long(brief, style, "", used, True, settings, store=store), brief, today, history,
                                            settings, True, used,
                                            lambda k: _write_long(brief, style, "", used, True, settings, variant=k,
                                                                  store=store))]
        except ClaudeUnavailable as exc:
            return _hold_for_writer(settings, store, today, brief.topic, str(exc), send)
        _release_writer_hold(settings, store, send)
        writer = LAST_WRITER.get("name") or "claude"
        result = DailyResult(brief.topic, writer, style=style, note=f"make-now launch #{n}" +
                             (f"; {len(notes)} fact(s) dropped or unconfirmed" if notes else ""))
        _produce_drafts(drafts, brief, "", writer, True, card, None, {"ranked": []}, today, settings, store, send,
                        workers, result)
        made = [j for j in result.jobs if j[2] in ("rendered", "pending_approval", "held")]
        if made and short:
            from .studio import buffer as _buffer

            _buffer.record_shorts(store, today, len(made))
            _mark_used(store, today, brief.topic_key, brief.category, brief.family, key="used_short_topics")
        elif made:
            launch_plan.mark_done(store, n)
            dates = json.loads(store.kv_get("long_dates", "[]")) + [today.isoformat()]
            store.kv_set("long_dates", json.dumps(dates[-200:]))
            from .studio.pillars import is_news

            _mark_used(store, today, brief.topic_key, brief.category, brief.family, news=is_news(card))
        return result
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def recheck(settings: Settings, store: JobStore, job_id: str) -> list[str]:
    """The errors a saved draft would get TODAY with the current rules (no Claude call, nothing rendered). The
    originality result stays as it was (it compares with the history at the time it was written)."""
    from .compliance import absolute_claim_issues
    from .content.brief import load_brief
    from .models import Script
    from .studio import factcheck, variety

    out = settings.output_dir / job_id
    script = Script.model_validate_json((out / "script.json").read_text())
    brief = load_brief(out / "brief.json")
    claims = factcheck.check_claims(script, brief, "")
    missing = factcheck.needs_source(claims)
    report_c = check_script(script, enforce_length=True, evergreen=not brief.timely, retention=True,
                            previous_video=variety.previous(store, script.format))
    errs = list(report_c.errors)
    errs += [f"Overstated: {i}" for i in absolute_claim_issues(script, [f.text for f in brief.facts])]
    ok, why = finance_only_check(script)
    if not ok:
        errs.append(f"Finance-only gate failed: {why}")
    if missing:
        errs.append(f"{len(missing)} claim(s) without a source URL")
    old = (out / "compliance.txt").read_text() if (out / "compliance.txt").exists() else ""
    errs += [ln[7:] for ln in old.splitlines() if ln.startswith("ERROR: Too similar")]
    return errs


def edit_draft(settings: Settings, store: JobStore, job_id: str, replace: list | None = None,
               delete: list | None = None, drop_unsourced: bool = False) -> dict:
    """Edit a saved draft's script (output/<job>/script.json) without any writer/LLM call. `replace`:
    [(old, new)] exact text in the narration; `delete`: sentences containing this exact text; `drop_unsourced`:
    remove sentences whose claim has no source URL. A backup is kept (script.json.bak-<time>). Returns
    {'changes', 'unsourced', 'errors'} (errors = what the current checks still say)."""
    import shutil
    import time as _t

    from .content.brief import load_brief
    from .models import Script
    from .studio import factcheck

    out = settings.output_dir / job_id
    path = out / "script.json"
    script = Script.model_validate_json(path.read_text())
    brief = load_brief(out / "brief.json")
    changes = []
    scenes = [sc.model_copy() for sc in script.scenes]

    def sents(t):
        return [x for x in re.split(r"(?<=[.!?])\s+", t.strip()) if x]

    for old, new in replace or []:
        hit = [k for k, sc in enumerate(scenes) if old in sc.narration]
        if not hit:
            raise ValueError(f"not found in the script: {old!r}")
        for k in hit:
            scenes[k] = scenes[k].model_copy(update={"narration": scenes[k].narration.replace(old, new)})
        changes.append(f"replaced {old!r} -> {new!r} (scene {', '.join(str(k) for k in hit)})")
    targets = list(delete or [])
    if drop_unsourced:
        claims = factcheck.needs_source(factcheck.check_claims(script.model_copy(update={"scenes": scenes}),
                                                               brief, ""))
        targets += [c.text for c in claims]
    for text in targets:
        found = False
        for k, sc in enumerate(scenes):
            keep = [x for x in sents(sc.narration) if text not in x]
            if len(keep) != len(sents(sc.narration)):
                scenes[k] = sc.model_copy(update={"narration": " ".join(keep)})
                found = True
        if not found:
            raise ValueError(f"no sentence contains: {text!r}")
        changes.append(f"deleted the sentence containing {text!r}")
    if changes:
        shutil.copy(path, out / f"script.json.bak-{int(_t.time())}")
        new_script = script.model_copy(update={"scenes": scenes})
        path.write_text(new_script.model_dump_json(indent=2))
    final = Script.model_validate_json(path.read_text())
    unsourced = [c.text for c in factcheck.needs_source(factcheck.check_claims(final, brief, ""))]
    errors = recheck(settings, store, job_id)
    return {"changes": changes, "unsourced": unsourced, "errors": errors}


def render_draft(settings: Settings, store: JobStore, job_id: str, send: bool = True, workers: int | None = None,
                 force: bool = False) -> tuple:
    """Render a REJECTED draft from its saved script and facts, with no new writing (no Claude cost): re-checked
    with the current rules first (refused if it still fails, unless force), then voiced, rendered and sent for
    review like any video. Never publishes."""
    from .content.brief import load_brief
    from .models import Script
    from .studio import factcheck

    job = store.get(job_id)
    if job.status not in (JobStatus.REJECTED_COMPLIANCE, JobStatus.PENDING_APPROVAL):
        raise ValueError(f"{job_id} is {job.status.value}, not rejected_compliance or pending_approval")
    errs = recheck(settings, store, job_id)
    if errs and not force:
        raise ValueError("still fails the current checks: " + " | ".join(e[:120] for e in errs[:3]))
    out = settings.output_dir / job_id
    script = Script.model_validate_json((out / "script.json").read_text())
    brief = load_brief(out / "brief.json")
    claims = factcheck.check_claims(script, brief, "")
    store.transition(job, JobStatus.SCRIPTED, "rendered from the saved script (render-draft, no new writing)")
    ctx = {"writer": "claude (saved draft, re-checked)", "creator": "", "item_id": None, "card": None,
           "date": date.today().isoformat(),
           "compliance": "Re-checked with the current rules: " + ("OK" if not errs else "FORCED: " + "; ".join(errs)),
           "sim": {"summary": "Originality: checked when this draft was written", "phrase_overlap": 0.0,
                   "structure_ratio": 0.0}}
    return render_and_review(store.get(job_id), script, brief, claims, ctx, settings, store, send, workers)


def autofix_draft(settings: Settings, store: JobStore, job_id: str) -> dict:
    """Apply studio/autofix.py to a saved rejected draft (no writer/LLM call). A backup of script.json is kept.
    Returns {'changes', 'before', 'errors'}: errors = what the current checks still say."""
    import shutil
    import time as _t

    from .compliance import align_title
    from .content.brief import load_brief
    from .models import Script
    from .studio import factcheck
    from .studio.autofix import autofix

    out = settings.output_dir / job_id
    path = out / "script.json"
    script = Script.model_validate_json(path.read_text())
    brief = load_brief(out / "brief.json")
    before = recheck(settings, store, job_id)
    if not before:
        return {"changes": [], "before": [], "errors": []}
    missing = [c.text for c in factcheck.needs_source(factcheck.check_claims(script, brief, ""))]
    new, changes = autofix(script, before, missing)
    if not changes:
        return {"changes": [], "before": before, "errors": before}
    shutil.copy(path, out / f"script.json.bak-{int(_t.time())}")
    path.write_text(align_title(new).model_dump_json(indent=2))
    after = recheck(settings, store, job_id)
    if len(after) >= len(before):          # no better: put the original back
        shutil.copy(sorted(out.glob("script.json.bak-*"))[-1], path)
        return {"changes": [], "before": before, "errors": before}
    return {"changes": changes, "before": before, "errors": after}


def recheck_rejected(settings: Settings, store: JobStore, day: date | None = None) -> dict:
    """Today's rejected drafts: how many were rejected (before) and how many the CURRENT rules would still reject
    (after), with the reasons. Free: nothing is written, voiced or rendered."""
    from .studio import week

    day = day or week.today_tk()
    rows = []
    for job in store.list(JobStatus.REJECTED_COMPLIANCE, limit=500):
        if week._made_on(job) != day:
            continue
        out = settings.output_dir / job.id
        if not (out / "script.json").exists() or not (out / "brief.json").exists():
            continue
        old = (out / "compliance.txt").read_text() if (out / "compliance.txt").exists() else ""
        before = [ln[7:] for ln in old.splitlines() if ln.startswith("ERROR: ")]
        try:
            after = recheck(settings, store, job.id)
        except Exception as exc:  # noqa: BLE001  a broken draft stays rejected
            after = [f"could not re-check: {type(exc).__name__}: {exc}"[:200]]
        rows.append({"job": job.id, "format": getattr(job.format, "value", str(job.format)), "before": before,
                     "after": after})
    return {"date": day.isoformat(), "rows": rows, "before": len(rows),
            "after": sum(1 for r in rows if r["after"])}


def batch_make(settings: Settings, store: JobStore, slug: str, part: int, send: bool = True,
               workers: int | None = None, with_shorts: bool = False, force: bool = False) -> DailyResult:
    """Make one batch part NOW, exactly as the batch plan defines it (its lead fact first = hook and thumbnail
    number, the part's angle, the hook-type rotation, earlier parts' openings avoided), and count it in the batch
    automatically (never made again). with_shorts: also that part's single-idea Shorts. Same checks as every
    video; review in Telegram; never publishes. Respects the pause and the daily run's lock."""
    import fcntl

    from .studio import batch, originality
    from .studio.bot import format_history
    from .studio.formats import choose_format, eligible
    from .studio.launch_plan import LaunchFact, verify_fact_list
    from .studio.pause import guard

    guard(settings, f"batch-make {slug} {part}")
    if slug not in [t.slug for t in batch.topics(store)]:
        raise ValueError(f"{slug} is not in the current batch ({', '.join(t.slug for t in batch.topics(store))})")
    if part not in (1, 2, 3):
        raise ValueError("part must be 1, 2 or 3")
    entry = next((e for e in batch.plan(batch.topics(store)) if e["id"] == f"{slug}:p{part}"), None)
    if entry is None:
        raise ValueError(f"{slug} Part {part} is already made (it is not in the plan any more)")
    planned = json.loads(store.kv_get("batch_state", "{}") or "{}").get("planned", {})
    if entry["id"] in planned and not force:
        raise ValueError(f"{slug} Part {part} was already planned on {planned[entry['id']]} (use --force to make it "
                         "anyway)")
    if not paid_writer_allowed(settings):
        raise ValueError("Claude can't be used (ALLOW_PAID_APIS=false or WRITER=free): Claude only, so nothing is made")
    lock = open(Path(settings.db_path).with_name("daily.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Busy("the daily run (or another make-now) is running right now; try again when it finishes") from None
    try:
        from dataclasses import asdict

        card = batch.card_for(store, entry)
        kept, notes = verify_fact_list([LaunchFact(**f) for f in card["launch_facts"]])
        for f, note in notes:
            log.warning("batch %s fact: %s (%s)", entry["id"], f.text[:80], note)
        card["launch_facts"] = [asdict(f) for f in kept]
        today = date.today()
        brief = build_brief(card, today)
        if not settings.dry_run:
            from .studio.fact_library import verify_brief

            for note in verify_brief(brief):
                log.warning("fact: %s", note)
        hist = format_history(store)
        want = card["batch"]["format"]
        from .studio.mytake import take_for
        from .studio.week import want_story

        if want_story(store, brief, today):
            want = "money_story"
            card["story"] = True
            brief = build_brief(card, today)
        creator = take_for(store, entry["id"])
        style = want if want in eligible(brief) and (not hist or hist[-1] != want) else choose_format(brief, hist)
        if style != "money_story" and card.pop("story", None):   # not a story after all: no story facts
            brief = build_brief(card, today)
        used, history = originality.used_lines(store), originality.load_history(store)
        from .scriptgen.claude import LAST_WRITER, ClaudeUnavailable

        try:
            long_ = _originality_gate(_write_long(brief, style, creator, used, True, settings, store=store), brief,
                                      today, history, settings, True, used,
                                      lambda k: _write_long(brief, style, creator, used, True, settings, variant=k,
                                                            store=store), series=True)
            drafts = [long_]
            if with_shorts:
                angles = batch.short_angles(store, card)
                session = list(history)
                for sh in _write_shorts(brief, style, len(angles), used + [long_[0].hook], True, settings,
                                        store=store, angles=angles):
                    sh, sim = _originality_gate(sh, brief, today, session, settings, True, used, lambda k, sh=sh: sh)
                    drafts.append((sh, sim))
                    session.append(originality.entry(sh, brief.topic_key, today))
        except ClaudeUnavailable as exc:
            return _hold_for_writer(settings, store, today, brief.topic, str(exc), send)
        _release_writer_hold(settings, store, send)
        writer = LAST_WRITER.get("name") or "claude"
        result = DailyResult(brief.topic, writer, style=style, note=f"batch-make {slug} Part {part}" +
                             (f"; {len(notes)} fact(s) dropped or unconfirmed" if notes else ""))
        _produce_drafts(drafts, brief, creator, writer, True, card, None, {"ranked": []}, today, settings, store,
                        send, workers, result)
        made = [j for j in result.jobs if j[2] in ("rendered", "pending_approval", "held")]
        if any(j[1] == "long" for j in made):
            batch.mark_planned(store, entry["id"])          # counted: never made again
            dates = json.loads(store.kv_get("long_dates", "[]")) + [today.isoformat()]
            store.kv_set("long_dates", json.dumps(dates[-200:]))
            from .studio.pillars import is_news

            _mark_used(store, today, brief.topic_key, brief.category, brief.family, news=is_news(card))
        shorts_made = sum(j[1] == "short" for j in made)
        if shorts_made:
            from .studio import buffer as _buffer

            _buffer.record_shorts(store, today, shorts_made)
        batch.record_jobs(store, card, result.jobs, settings.output_dir)
        return result
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def retry_rejected(settings: Settings, store: JobStore, day: date | None = None, send: bool = True,
                   workers: int | None = None) -> list:
    """Make the videos rejected by compliance on `day` again: the fact sheet gets the topic's reviewed library facts
    (re-checked on their official pages), charts not built from fact-sheet data are removed, Claude fixes the script
    with the exact rejection reasons, then every check runs again and it is rendered and sent for review. Each
    rejected video is retried only once. Returns the new job tuples."""
    import fcntl

    from .content.brief import load_brief
    from .studio import buffer as _buffer
    from .studio import fact_library
    from .studio.pause import guard

    guard(settings, "retry of rejected videos")
    if not paid_writer_allowed(settings):
        raise ValueError("Claude can't be used (ALLOW_PAID_APIS=false or WRITER=free)")
    from datetime import timedelta

    days = [day] if day else [date.today(), date.today() - timedelta(days=1)]   # default: today and yesterday
    stamps = tuple(d.strftime("%Y%m%d") for d in days)
    day = days[0]
    done = set(json.loads(store.kv_get("rejected_retried", "[]")))
    fixed_from = json.loads(store.kv_get("fixed_from", "{}"))
    superseded = set(fixed_from.values())        # first drafts that already had an automatic fix attempt
    todo = [j for j in store.list(limit=500) if j.status == JobStatus.REJECTED_COMPLIANCE
            and j.id.startswith(stamps) and j.id not in done and j.id not in superseded]
    lock = open(Path(settings.db_path).with_name("daily.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Busy("the daily run (or make-now) is running right now; try again when it finishes") from None
    out_jobs = []
    try:
        for job in todo:
            src = settings.output_dir / job.id
            if not (src / "brief.json").exists() or not job.script_path:
                continue
            brief = load_brief(src / "brief.json")
            fact_library.add_to_brief(brief)
            if not settings.dry_run:
                for note in fact_library.verify_brief(brief):
                    log.warning("%s fact: %s", job.id, note)
            fixed = _fix_rejected(job.id, brief, settings, store)
            done.add(job.id)
            store.kv_set("rejected_retried", json.dumps(sorted(done)[-500:]))
            if fixed is None:
                out_jobs.append((job.id, job.format, "rejected_compliance", None, "Claude unavailable: not retried"))
                continue
            # originality was checked when this video was first written; comparing it with its own earlier
            # attempts would only find itself
            sim = _Sim({"summary": f"Originality: checked when {job.id} was first written (same video, fixed)",
                        "phrase_overlap": 0.0, "structure_ratio": 0.0})
            r = _produce_one(fixed, sim, brief, "", "claude (fixed after a compliance rejection)", True, None, None,
                             {"ranked": []}, day, settings, store, send, workers, final=True)
            out_jobs.append(r)
            if r[2] in ("rendered", "pending_approval", "held"):
                if r[1] == "short":
                    _buffer.record_shorts(store, day, 1)
                else:
                    dates = json.loads(store.kv_get("long_dates", "[]")) + [day.isoformat()]
                    store.kv_set("long_dates", json.dumps(dates[-200:]))
        return out_jobs
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def clear_writer_hold(store: JobStore) -> dict:
    """Clear a stale 'Claude unavailable' hold (e.g. from the old Vertex writer). Returns what was cleared."""
    held = writer_held(store)
    store.kv_set("writer_held", "{}")
    return held


class _Sim:  # originality summary as saved for a held (voice-delayed) video
    def __init__(self, d: dict):
        self._s, self.phrase_overlap, self.structure_ratio = d["summary"], d["phrase_overlap"], d["structure_ratio"]
        self.ok, self.reasons = True, []

    def summary(self) -> str:
        return self._s


def render_and_review(job, script, brief, claims, ctx: dict, settings: Settings, store: JobStore, send: bool,
                      workers: int | None, report: dict | None = None, item=None) -> tuple:
    """Render + review package + Telegram; voice and image spend is logged against this video (cost-report)."""
    from .studio import costs

    from .art import outfit

    outfit.use(job.id)                 # Max's sweater color for this video (thumbnail, cover, scenes)
    with costs.tag(job.id):
        return _render_and_review(job, script, brief, claims, ctx, settings, store, send, workers, report, item)


def _render_and_review(job, script, brief, claims, ctx: dict, settings: Settings, store: JobStore, send: bool,
                       workers: int | None, report: dict | None = None, item=None) -> tuple:
    """Render one scripted video and send it for review. If the locked voice is unavailable (Gemini error after
    retries, budget cap, paid voice off), the video is HELD: it stays scripted, is re-rendered later by
    retry_held_videos(), and you get a Telegram alert. Never falls back to another voice."""
    from .render.animated import render_animated
    from .studio import disclosure, factcheck, originality
    from .tts.voice_lock import VoiceUnavailable

    out = settings.output_dir / job.id
    today = date.fromisoformat(ctx["date"])
    creator, writer, sim = ctx["creator"], ctx["writer"], _Sim(ctx["sim"])
    try:
        art_stats, rs = {}, settings          # rs: the settings this video is rendered with
        from .content.short_fit import ShortTooLong

        tempo = 1.0
        from .content.short_fit import merge_tiny_scenes

        script = merge_tiny_scenes(script)   # no clip is voiced alone with only a few words
        if script.format == "short":  # voice + measure BEFORE rendering; held (not rendered) if it can't fit
            script, tempo, voiced = fit_short_voice(script, settings, out, job.id)
        if getattr(settings, "theme", "") == "doodle":  # full pictures: key scenes + library places + Max
            from dataclasses import replace as _replace

            from .art.doodle_prep import DoodleUnavailable, prepare

            from .studio import variety as _var

            prev_v = _var.previous(store, script.format) or {}
            sl = _var.slot(script.variety_slot) if script.variety_slot is not None else {}
            recent = _var.history(store, script.format)[-10:] if script.format == "short" else [prev_v]
            avoid = frozenset(p for h in recent for p in h.get("backgrounds", []) if not p.startswith("ai:"))
            cov = None
            if script.format == "short":   # frame-1 cover: complete 2-4 word hook, rotating colors and layouts
                from .art.ai_visuals import bold_words

                n = int(store.kv_get("variety_count:short", "0"))
                pal, lay = _var.cover_style(n)
                from .art.doodle import pose_for
                from .render.doodle import NUM as _NUM

                hk = _var.hook_type(_var.opening_line(script))
                first = " ".join(script.scenes[0].narration.split()[:40]) if script.scenes else ""
                m = _NUM.search(first)
                cov = {"text": bold_words(script, 1)[0], "palette": pal, "layout": lay,
                       "pose": pose_for(hk, n), "number": m.group(0) if m else ""}
            try:
                script, art_stats = prepare(script, out, settings, store, avoid_places=avoid,
                                            opening_pose=sl.get("pose"), cover=cov)
            except DoodleUnavailable as exc:   # never a half-empty doodle video: this one uses the editorial style
                log.warning("doodle style unavailable for %s: %s", job.id, exc)
                rs = _replace(settings, theme="editorial")
                art_stats = {"note": f"doodle style unavailable ({exc}); made in the editorial style"}
        if script.format == "long" and getattr(rs, "theme", "") != "doodle":  # AI illustrations (editorial)
            from .art.ai_visuals import illustrate_scenes

            script, more = illustrate_scenes(script, out, rs, store)
            art_stats = {**more, **({"note": art_stats["note"]} if art_stats.get("note") else {})}
        res = _render_with_retry(render_animated, script, out, rs, workers, tempo)
        if script.format == "short":  # the FINISHED file is measured too; never sent over the limit
            res.duration = max(res.duration, _video_seconds(res.video))
            if res.duration > settings.short_max_seconds:
                raise ShortTooLong(f"the finished Short is {_mss(res.duration)} (limit {_mss(settings.short_max_seconds)}"
                                   f", voice measured {_mss(voiced)}, tempo x{tempo:.2f}); rendered but NOT sent",
                                   seconds=res.duration, rendered=True)
        if script.format == "short":
            claims = factcheck.check_claims(script, brief, creator)  # the fact check matches the final words
        disc = disclosure.disclosure_for(res.voice)
        desc = factcheck.add_sources_to_description(script.description, claims)
        desc = disclosure.add_note(desc, disc)
        from .content.packaging import add_affiliate_disclosure, title_options
        from .studio.pillars import pillar_of

        from .studio.affiliates import add_placeholder, category_for

        aff_cat = category_for(brief.topic_key, ctx.get("card"))
        from .content.packaging import clean_description

        del add_placeholder, add_affiliate_disclosure      # no placeholders/disclosure until real links exist
        desc = clean_description(desc, has_take=bool(creator.strip()), disclosure=settings.affiliate_disclosure)
        script = script.model_copy(update={"description": finalize_description(
            desc, [s.heading for s in script.scenes], res.scene_starts or [], script.format == "long")})
        Path(job.script_path).write_text(script.model_dump_json(indent=2))
        theme = getattr(rs, "theme", "editorial")
        thumb, thumb_how = make_thumbnails(script, brief, out, rs, store, today, theme)
        from .research.competitors import load_latest, too_similar

        comp = load_latest()
        opts = title_options(brief, script)
        own = [t for t in opts if not too_similar(t, comp)] or opts  # never close to a competitor's title
        (out / "metadata.json").write_text(json.dumps(
            {"title": own[0], "title_options": own,
             "titles_dropped_as_too_close_to_competitors": [t for t in opts if t not in own],
             "description": script.description, "tags": script.tags,
             "topic_key": brief.topic_key, "category": brief.category, "market": brief.market,
             "pillar": getattr(pillar_of(brief.topic_key), "key", None),
             "series": _series_name(store, ctx, brief, today),
             "format": script.style, "creator_input": creator, "affiliate_category": aff_cat, "picked_by_you": item is not None,
             "research_score": brief.score, "confidence": brief.confidence, "writer": writer,
             "voice": res.voice, "render_seconds": round(res.render_seconds, 1),
             "youtube_altered_content": disc.youtube_altered_content, "disclosure": disc.reasons,
             "fact_check": {s: sum(c.status == s for c in claims)
                            for s in ("source", "calculation", "reference", "creator", "UNSOURCED")},
             "originality": {"phrase_overlap": round(sim.phrase_overlap, 3),
                             "structure_similarity": round(sim.structure_ratio, 3)},
             "pronunciation_misses": res.unknown_words,
             "thumbnail_options": thumb_how, "scene_art": art_stats, "tts": _tts_record(settings)}, indent=2))
        job.video_path, job.subtitles_path = str(res.video), str(res.srt)
        job.thumbnail_path, job.duration_sec = str(thumb), round(res.duration, 2)
        store.transition(job, JobStatus.RENDERED, f"{res.duration:.1f}s in {res.render_seconds:.0f}s")
        originality.record(store, script, brief.topic_key, today)
        _record_variety(script, store, art_stats, out, [f.text for f in brief.facts])
        _release_held(store, job.id)
    except VoiceUnavailable as exc:  # hold the video; no other voice is ever used
        log.warning("voice unavailable for %s: %s", job.id, exc)
        (out / "held_render.json").write_text(json.dumps(ctx, indent=2))
        first = _hold(store, job.id, str(exc))
        if first and send:
            _notify(settings, f"⏸ GLIVARAO: video {job.id} ({script.format}, \"{brief.topic}\") is ON HOLD: "
                              f"{exc}\nNo other voice is used. I'll retry every hour and send the review as soon "
                              "as the Charon voice works again. Your buffer of approved videos covers the schedule.")
        return (job.id, script.format, "held", None, str(exc)[:200])
    except ShortTooLong as exc:  # HELD: stays scripted, never sent; you get one alert
        log.warning("%s: %s", job.id, exc)
        held = json.loads(store.kv_get("length_held", "{}"))
        held[job.id] = {"since": date.today().isoformat(), "seconds": round(exc.seconds, 1),
                        "rendered": exc.rendered, "reason": str(exc)[:300]}
        store.kv_set("length_held", json.dumps(held))
        if send:
            _notify(settings, f"✂️ GLIVARAO: Short {job.id} (\"{brief.topic}\") is ON HOLD, NOT sent: {exc}. "
                              f"Limit {_mss(settings.short_max_seconds)}. Nothing else was done. To make it again "
                              f"(shorter script, re-voiced): python -m glivarao remake {job.id}")
        return (job.id, script.format, "held", None, str(exc)[:200])
    except Exception as exc:  # one failed render must not stop the other videos
        log.exception("render failed for %s", job.id)
        job = store.get(job.id)
        if JobStatus.FAILED in ALLOWED[job.status]:
            store.transition(job, JobStatus.FAILED, f"{type(exc).__name__}: {exc}"[:500])
        return (job.id, script.format, "failed", None, str(exc)[:200])
    finally:
        _budget_alert(settings, store, send)

    note = ""
    if send and settings.telegram_bot_token and settings.telegram_approver_chat_id:
        from .publish.telegram import request_approval

        why_md = out / "why_this_topic.md"
        why_md.write_text(_why_card(brief, report or {"ranked": []}, item))
        preview = None
        if script.format == "long":
            from .render.video import preview_clip

            preview = preview_clip(res.video, out / "preview.mp4")
        checks = "\n\n".join([_topic_block(brief, item, script, store, today, writer, res.duration),
                               ctx["compliance"], sim.summary(),
                               factcheck.report(claims), disc.review_text()])
        attachments = [(why_md, "Why this topic (research evidence)"),
                       (out / "fact_check.md", "Fact check: every number and its source"),
                       (out / "fact_sheet.md", "Fact sheet (sources and calculations)")]
        from .studio import quiet

        if quiet.is_quiet(settings):  # no messages at night: the review is delivered when quiet hours end
            (out / "review_checks.txt").write_text(checks)
            quiet.queue_review(store, job.id, {"checks": str(out / "review_checks.txt"),
                                               "preview": str(preview) if preview else "",
                                               "attachments": [[str(p), cap] for p, cap in attachments]})
            note = f"review queued until {settings.quiet_end} ({settings.local_tz})"
        else:
            try:
                request_approval(job, store, settings, script, checks, preview=preview, attachments=attachments)
                note = "sent to Telegram"
            except Exception as exc:  # noqa: BLE001  never re-produce a finished video because Telegram hiccuped
                log.warning("review for %s not sent (%s); queued for the next poll", job.id, exc)
                (out / "review_checks.txt").write_text(checks)
                quiet.queue_review(store, job.id, {"checks": str(out / "review_checks.txt"),
                                                   "preview": str(preview) if preview else "",
                                                   "attachments": [[str(p), cap] for p, cap in attachments]})
                note = "review queued (Telegram error); the 5-minute poll will deliver it"
    elif send:
        note = "Telegram not configured: review files in the output folder"
    job = store.get(job.id)
    return (job.id, script.format, job.status.value, job.video_path, note)


# ------------------------------------------------------------------------------------- held videos (voice)
def held_videos(store: JobStore) -> dict:
    return json.loads(store.kv_get("voice_held", "{}"))


def _hold(store: JobStore, job_id: str, reason: str) -> bool:
    """Returns True the first time a video is held (so you get one alert, not one per retry)."""
    held = held_videos(store)
    first = job_id not in held
    held[job_id] = {"since": held.get(job_id, {}).get("since") or date.today().isoformat(), "reason": reason[:300]}
    store.kv_set("voice_held", json.dumps(held))
    return first


def _release_held(store: JobStore, job_id: str) -> None:
    held = held_videos(store)
    if held.pop(job_id, None) is not None:
        store.kv_set("voice_held", json.dumps(held))


def remake_video(settings: Settings, store: JobStore, job_id: str, send: bool = True,
                 workers: int | None = None) -> tuple:
    """Make a finished video again from its saved script and facts, with the CURRENT voice and length rules
    (e.g. a Short that came out too long). The old job is retired (rejected/failed) so it can't be uploaded."""
    import shutil

    from .studio.pause import guard

    guard(settings, f"remake of {job_id}")
    from .content.brief import load_brief
    from .models import Script
    from .studio import factcheck

    old = store.get(job_id)
    if old.status == JobStatus.SCRIPTED and job_id in held_videos(store):
        raise ValueError(f"{job_id} is on hold: it is re-made by the hourly retry (python -m glivarao retry-held)")
    if old.status in (JobStatus.APPROVED, JobStatus.PUBLISHED):
        raise ValueError(f"{job_id} is already {old.status.value}; nothing to remake")
    src = settings.output_dir / old.id
    script = Script.model_validate_json((src / "script.json").read_text())
    brief = load_brief(src / "brief.json")
    meta = json.loads((src / "metadata.json").read_text()) if (src / "metadata.json").exists() else {}
    ctx_file = src / "held_render.json"
    ctx = json.loads(ctx_file.read_text()) if ctx_file.exists() else {
        "writer": meta.get("writer", "remake"), "creator": meta.get("creator_input", ""), "item_id": None,
        "date": date.today().isoformat(), "compliance": f"Remade from {old.id} (same script, current voice).",
        "sim": {"summary": f"Originality: same script as {old.id} (already checked).",
                "phrase_overlap": 0.0, "structure_ratio": 0.0}}
    ctx["date"] = date.today().isoformat()
    lh = json.loads(store.kv_get("length_held", "{}"))
    if script.format == "short" and old.id in lh:  # held for length: start from a proportionally shorter script
        from .content.short_fit import trim_to_words, words_for

        script = trim_to_words(script, words_for(lh[old.id]["seconds"], script.word_count,
                                                 settings.short_target_seconds))
        lh.pop(old.id)
        store.kv_set("length_held", json.dumps(lh))
    new = store.create(script.format, old.topic)
    from .studio import costs

    costs.link(old.id, new.id, cost_dir(settings))   # what the first version cost counts toward the remake
    out = settings.output_dir / new.id
    out.mkdir(parents=True, exist_ok=True)
    for name in ("brief.json", "fact_sheet.md", "fact_check.md"):
        if (src / name).exists():
            shutil.copy(src / name, out / name)
    new.script_path = str(out / "script.json")
    Path(new.script_path).write_text(script.model_dump_json(indent=2))
    store.transition(new, JobStatus.SCRIPTED, f"remake of {old.id}")
    retire = JobStatus.REJECTED if old.status == JobStatus.PENDING_APPROVAL else JobStatus.FAILED
    if retire in ALLOWED[old.status]:
        store.transition(old, retire, f"remade as {new.id}")
    claims = factcheck.check_claims(script, brief, ctx.get("creator", ""))
    return render_and_review(store.get(new.id), script, brief, claims, ctx, settings, store, send, workers)


def retry_held_videos(settings: Settings, store: JobStore, send: bool = True, workers: int | None = None) -> list:
    """Re-render videos held because the voice was unavailable (systemd: hourly, and before every daily run)."""
    from .studio.pause import guard

    guard(settings, "retry of held videos")
    from .content.brief import build_brief, load_brief
    from .models import Script
    from .studio import factcheck
    from .studio.queue import TopicQueue

    done = []
    for job_id in list(held_videos(store)):
        try:
            r = _retry_one_held(job_id, settings, store, send, workers, build_brief, load_brief, Script, factcheck,
                                TopicQueue)
        except Exception as exc:  # noqa: BLE001  one broken job: log, alert once, release it, continue
            log.exception("held video %s could not be retried", job_id)
            _drop_broken_held(settings, store, job_id, exc, send)
            continue
        if r is None:
            continue
        done.append(r)
        if r[2] == "held":
            break  # the voice is still down: don't hammer the API with the rest
    return done


def _retry_one_held(job_id, settings, store, send, workers, build_brief, load_brief, Script, factcheck, TopicQueue):
    try:
        job = store.get(job_id)
    except KeyError:
        _release_held(store, job_id)
        return None
    if job.status != JobStatus.SCRIPTED:
        _release_held(store, job_id)
        return None
    out = settings.output_dir / job.id
    ctx = json.loads((out / "held_render.json").read_text())
    if (out / "brief.json").exists():   # the exact fact sheet the video was checked against
        brief = load_brief(out / "brief.json")
    elif ctx.get("card"):
        brief = build_brief(ctx["card"], date.fromisoformat(ctx["date"]))
    else:
        raise ValueError("no saved brief.json and no topic card to rebuild the fact sheet from")
    script = Script.model_validate_json(Path(job.script_path).read_text())
    claims = factcheck.check_claims(script, brief, ctx["creator"])
    item = TopicQueue(store).get(ctx["item_id"]) if ctx.get("item_id") else None
    cached = Path("reports/research") / f"{ctx['date']}.json"
    report = json.loads(cached.read_text()) if cached.exists() else None
    r = render_and_review(job, script, brief, claims, ctx, settings, store, send, workers, report, item)
    if r[2] != "held" and send:
        _notify(settings, f"▶️ GLIVARAO: held video {job.id} (\"{brief.topic}\") rendered with the Charon voice; "
                          "the review is in Telegram.")
    return r


def _drop_broken_held(settings: Settings, store: JobStore, job_id: str, exc: Exception, send: bool) -> None:
    """A held video that fails for any reason other than the voice: released from the hold, marked failed (so it
    is never sent), one Telegram alert. Its files stay on disk."""
    _release_held(store, job_id)
    try:
        job = store.get(job_id)
        if JobStatus.FAILED in ALLOWED[job.status]:
            store.transition(job, JobStatus.FAILED, f"held retry failed: {type(exc).__name__}: {str(exc)[:200]}")
    except KeyError:
        pass
    key = f"held_error_alerted:{job_id}"
    if send and not store.kv_get(key):
        store.kv_set(key, "1")
        _notify(settings, f"⚠️ GLIVARAO: held video {job_id} could not be made again ({type(exc).__name__}: "
                          f"{str(exc)[:200]}). It was taken off hold and marked failed; nothing was sent. Today's "
                          f"production continues. Remake it with: python -m glivarao remake {job_id}")


def drop_held(store: JobStore, job_ids: list[str] | None = None, before: date | None = None) -> list[tuple]:
    """Take videos off the voice hold for good (you decided): `job_ids`, and/or every held video made before
    `before`. Each is marked failed ('dropped by you') so it is never rendered or sent. Files are kept.
    Returns [(job_id, result)]."""
    held = held_videos(store)
    targets = list(dict.fromkeys(job_ids or []))
    if before is not None:
        for jid, info in held.items():
            made = jid[:8] if jid[:8].isdigit() else ""
            day = (f"{made[:4]}-{made[4:6]}-{made[6:]}" if made else info.get("since", ""))
            if day and day < before.isoformat() and jid not in targets:
                targets.append(jid)
    out = []
    for jid in targets:
        if jid not in held:
            out.append((jid, "not on hold (nothing changed)"))
            continue
        _release_held(store, jid)
        try:
            job = store.get(jid)
            if JobStatus.FAILED in ALLOWED[job.status]:
                store.transition(job, JobStatus.FAILED, "dropped by you (drop-held)")
            out.append((jid, "dropped: marked failed, never sent (files kept)"))
        except KeyError:
            out.append((jid, "dropped (job record was already gone)"))
    return out


def _budget_alert(settings: Settings, store: JobStore, send: bool) -> None:
    """One Telegram alert per month at 80% of each budget (voice, Claude), and one when a cap is reached."""
    from .studio.health import spend_alerts

    for text in spend_alerts(settings, store):
        if send:
            _notify(settings, text)

# ------------------------------------------------------------------------------------- held for the writer
def _hold_for_writer(settings: Settings, store: JobStore, today: date, topic: str, why: str, send: bool) -> DailyResult:
    """Claude couldn't write (quota, outage...): nothing is produced, the topic stays planned, the hourly retry
    runs production again, and you get one alert per day."""
    held = json.loads(store.kv_get("writer_held", "{}"))
    first_today = held.get("alerted") != today.isoformat()
    held.update(since=held.get("since") or today.isoformat(), reason=why[:300], topic=topic,
                alerted=today.isoformat())
    store.kv_set("writer_held", json.dumps(held))
    if first_today and send:
        _notify(settings, f"⏸ GLIVARAO: Claude can't write right now ({why[:200]}). Today's videos are on hold "
                          f"(\"{topic}\"); no other writer is used. I retry every hour and tell you when it works. "
                          "Check: python -m glivarao doctor --live")
    return DailyResult(topic, "claude (held)", note=f"held: waiting for Claude ({why[:120]})")


def _record_variety(script, store: JobStore, art_stats: dict, out: Path, facts: list[str] | None = None) -> None:
    """Save what this video used (for the next video's no-repeat checks); log any repeat."""
    from .studio import variety

    sl = variety.slot(script.variety_slot) if script.variety_slot is not None else {}
    fp = {**variety.script_fingerprint(script), "backgrounds": (art_stats or {}).get("places", []),
          "opening_pose": (art_stats or {}).get("opening_pose") or sl.get("pose"),
          "thumb_layout": "/".join(__import__("glivarao.art.doodle", fromlist=["thumb_style"]).thumb_style(
              int(store.kv_get(f"variety_count:{script.format}", "0")))), "music": sl.get("music"), "job": out.name}
    issues = variety.record(store, script.format, fp)   # example numbers: recorded when the draft passed its checks
    (out / "variety.json").write_text(json.dumps({"fingerprint": fp, "repeats_previous": issues}, indent=2))
    if issues:
        log.warning("%s repeats the previous %s video: %s", out.name, script.format, "; ".join(map(str, issues)))


def make_thumbnails(script, brief, out: Path, settings: Settings, store: JobStore, today: date,
                    theme: str, style_n: int | None = None, number: str = "") -> tuple[Path, list[str]]:
    """The video's thumbnail(s): long = 3 options (you pick in Telegram), Short = 1. Returns (first, how).
    Doodle theme: a complete 2-4 word headline + ONE number badge, or a line chart only with >= 3 real data
    points from the fact sheet (art.doodle.thumb_data)."""
    from .render.thumbnail_editorial import make_thumbnail

    if theme == "doodle":
        from .art.ai_visuals import bold_words
        from .art.doodle import thumb_data
        from .art.doodle import thumbnail as doodle_thumb
        from .art.max_assets import load_pose

        from .studio import variety

        facts = [(f.text, f.url) for f in brief.facts if f.kind == "DATA" and f.url]
        data = thumb_data(facts, today.year)
        if number:                        # your own badge number (from the fact sheet): one badge, nothing else
            from .art.doodle import badge_label, pick_number_fact

            src = pick_number_fact(facts, number)
            data = {"value": number, "points": [], "pair": None, "label": badge_label(src, number) if src else ""}
        words_list = bold_words(script, 3 if script.format == "long" else 1,
                                max_words=3 if script.format == "long" else 4)
        from .art.doodle import TOPIC_PROP, thumb_style

        base_n = int(store.kv_get(f"variety_count:{script.format}", "0")) if style_n is None else style_n
        palette, layout = thumb_style(base_n)
        prop = TOPIC_PROP.get(brief.topic_key, "coin_stack")
        from .art.doodle import pose_for, visual_options

        first = pose_for(variety.hook_type(variety.opening_line(script)),
                         int(store.kv_get(f"variety_count:{script.format}", "0")))   # matches the hook, rotates
        # one clear emotion that fits money bad news: no smiling/pointing Max on a warning (CTR test 2026-12-04)
        if first in ("pointing", "confident", "happy", "cheering"):
            first = "shocked"
        emotions = [first] + [e for e in ("shocked", "worried", "thinking", "sad") if e != first]
        opts = visual_options(data)              # real visuals only; a different one than the last long video
        last_vis = store.kv_get("thumb_visual_last", "")
        vis = next((v for v in opts if v != last_vis), opts[0] if opts else "")
        if script.format == "long" and vis:
            store.kv_set("thumb_visual_last", vis)
        paths, hows = [], []
        vis_order = [vis] + [v for v in opts if v != vis]
        for k, (words, emo) in enumerate(zip(words_list, emotions)):
            # the 3 options really differ (2026-12-05): own colour + layout each, and another real visual if any
            pal_k, lay_k = thumb_style(base_n + k) if script.format == "long" else (palette, layout)
            if script.format == "long":       # 2026-12-08: the whole channel uses our newspaper look (white);
                from .art.doodle import NEWS_ROTATION   # accent colour + layout + Max pose differ per video/option
                pal_k = NEWS_ROTATION[(base_n + k) % len(NEWS_ROTATION)]
            vis_k = vis_order[k % len(vis_order)] if vis_order and vis_order[0] else vis
            dst = out / (f"thumbnail_{k + 1}.jpg" if script.format == "long" else "thumbnail.jpg")
            doodle_thumb(words, emo, dst, seed=k + 1, max_img=load_pose(settings, emo), value=data["value"],
                         points=data["points"] if vis_k == "line" else None, layout=lay_k, palette=pal_k,
                         prop=prop, visual=vis_k, pair=data.get("pair"),
                         value_label=data.get("label", "") if vis_k == "badge" else "")
            paths.append(dst)
            panel = (f"line chart of {len(data['points'])} real data points" if vis_k == "line" else
                     f"{vis_k.replace('_', '/')} {data['pair'][0]} vs {data['pair'][2]}"
                     if vis_k in ("bars", "before_after") else
                     f"number badge {data['value']}" if data["value"] else "no number")
            hows.append(f"doodle (code-drawn) \"{words}\", {panel}, layout {lay_k}, {pal_k} background, holds {prop}")
        return paths[0], hows
    if script.format == "long":  # 3 options (AI + our own bold words); you pick one in Telegram
        from .art.ai_visuals import thumbnail_options

        opts_paths, how = thumbnail_options(
            script, out, settings, store,
            fallback=lambda sc, dst: make_thumbnail(sc, dst, portrait=False, theme=theme))
        thumb = opts_paths[0] if opts_paths else make_thumbnail(script, out / "thumbnail.jpg", theme=theme)
        return thumb, how
    return make_thumbnail(script, out / "thumbnail.jpg", portrait=True, theme=theme), []


def thumb_remake(settings: Settings, store: JobStore, job_id: str, send: bool = True, client=None,
                 text: str = "", number: str = "") -> dict:
    """Make the video's thumbnail(s) again with the current rules (complete headline; number badge unless the
    fact sheet has >= 3 real data points) and send them to Telegram. The video itself is not touched."""
    from .content.brief import load_brief
    from .models import Script
    from .studio import costs

    job = store.get(job_id)
    from .art import outfit

    outfit.use(job.id)                 # same sweater color as the video
    out = settings.output_dir / job.id
    script = Script.model_validate_json((out / "script.json").read_text())
    if text.strip():                   # your own thumbnail headline (2-4 words); the video is not touched
        from .art.ai_visuals import headline_problem
        why = headline_problem(text.strip(), 3 if script.format == "long" else 4)
        if why:                        # say so instead of quietly drawing another headline
            raise ValueError(f"thumbnail text {text.strip()!r} not used: {why}")
        script = script.model_copy(update={"thumbnail_text": text.strip()})
        (out / "script.json").write_text(script.model_dump_json(indent=2))   # the checks see the new cover text
    brief = load_brief(out / "brief.json")
    if number.strip():                 # your badge number: must be written in a sourced fact of this video
        from .art.doodle import pick_number_fact

        if not pick_number_fact([(f.text, f.url) for f in brief.facts if f.kind == "DATA" and f.url], number):
            raise ValueError(f"number {number.strip()!r} not used: it is not in this video's sourced facts")
    meta_file = out / "metadata.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    was_doodle = any(str(h).startswith("doodle") for h in meta.get("thumbnail_options", []))
    theme = "doodle" if was_doodle else getattr(settings, "theme", "editorial")
    day = date.fromisoformat(brief.date) if getattr(brief, "date", "") else date.today()
    with costs.tag(job.id):
        import zlib

        # remaking several videos at once: each gets its own colour (not the counter's next one for all of them)
        thumb, how = make_thumbnails(script, brief, out, settings, store, day, theme,
                                     style_n=zlib.crc32(job.id.encode()), number=number.strip())
    old = Path(job.thumbnail_path).name if job.thumbnail_path else ""
    keep = out / old if old and (out / old).exists() and script.format == "long" else thumb
    job.thumbnail_path = str(keep)        # a long video keeps the option you picked (same number, new image)
    store.save(job)
    if meta:
        meta["thumbnail_options"] = how
        meta_file.write_text(json.dumps(meta, indent=2))
    if send:
        from .publish.telegram import _client, send_thumbnail_picker

        c = _client(settings, client)
        chat = settings.telegram_approver_chat_id
        c.call("sendMessage", chat_id=chat, text=f"🖼 New thumbnail for {job.id} (\"{job.topic}\"): "
                                                 + "; ".join(how)[:600])
        if script.format == "long":
            send_thumbnail_picker(job, settings, c)
        else:
            with open(thumb, "rb") as fh:
                c.call("sendPhoto", files={"photo": fh}, chat_id=chat, caption=f"{job.id}: new thumbnail")
    return {"job": job.id, "thumbnail": str(job.thumbnail_path), "how": how, "theme": theme}


def _tts_record(settings: Settings) -> dict:
    """The exact voice settings used for this video (so it can be found and locked again later)."""
    if settings.tts_provider != "gemini_tts":
        return {"provider": settings.tts_provider}
    from .tts.voice_lock import style_prompt

    from .tts.gemini_tts import PROMPT_VERSION

    return {"provider": "gemini_tts", "model": settings.gemini_tts_model, "voice": settings.gemini_tts_voice,
            "pace": settings.gemini_tts_pace, "style": settings.gemini_tts_style, "style_sent": style_prompt(settings),
            "direction_sent": settings.gemini_tts_direction, "prompt": PROMPT_VERSION,
            "pace_wpm": settings.tts_pace_wpm,
            "speed": settings.gemini_tts_speed}


def _mss(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}:{s:02d}"


def _voice_seconds(script, settings: Settings, out: Path, tempo: float = 1.0) -> float:
    """Voice the Short with the locked voice (clips are cached, so the render reuses them at no extra cost),
    write the narration exactly as the render will build it, and measure the REAL length with ffprobe."""
    import numpy as np
    import soundfile as sf

    from .tts.kokoro import KOKORO_SR
    from .tts.narrator import get_narrator, narrate_all

    texts = [s.narration for s in script.scenes]
    choice = get_narrator(settings, "\n\n".join(texts))
    if tempo != 1.0 and hasattr(choice.narrator, "speed"):
        if hasattr(choice.narrator, "boost"):
            choice.narrator.boost = choice.narrator.boost * tempo
        else:
            choice.narrator.speed = choice.narrator.speed * tempo
    narrations, _ = narrate_all(choice, texts, settings)
    audio = np.concatenate([n.audio for n in narrations])
    out.mkdir(parents=True, exist_ok=True)
    wav = out / "short_voice_check.wav"
    sf.write(wav, audio, KOKORO_SR, subtype="PCM_16")
    return _video_seconds(wav) or len(audio) / KOKORO_SR


HARD_SHORT_WORDS, MIN_SHORT_WORDS = 70, 40


def fit_short_voice(script, settings: Settings, out: Path, job_id: str = "") -> tuple:
    """Shorts rule (before any rendering): <=SHORT_MAX_WORDS words; voiced length over SHORT_REDO_SECONDS (55 s)
    -> trim and re-voice (max 2 tries); over SHORT_TEMPO_SECONDS (58 s) -> atempo up to SHORT_MAX_TEMPO (1.15x);
    over SHORT_MAX_SECONDS (59 s) -> ShortTooLong (held, not rendered). Returns (script, tempo, seconds)."""
    from .content.short_fit import ShortTooLong, trim_to_words, words_for

    # The writer aims at SHORT_MAX_WORDS; the hard cap is looser so a draft is never gutted (hook + loop line only)
    script = trim_to_words(script, max(settings.short_max_words, HARD_SHORT_WORDS))
    base = settings.short_base_tempo                      # Shorts always a little faster (retention)
    secs = _voice_seconds(script, settings, out, base)
    need = base * secs / settings.short_redo_seconds
    if secs > settings.short_redo_seconds and need <= settings.short_max_tempo:   # faster voice, same words
        log.info("Short %s voiced at %.1f s: speeding up x%.2f instead of cutting sentences", job_id, secs, need)
        base = need
        secs = _voice_seconds(script, settings, out, base)
    tries = 0
    while secs > settings.short_redo_seconds and tries < 2:
        tries += 1
        log.warning("Short %s voiced at %.1f s (> %.0f s); trimming and re-voicing (try %d)", job_id, secs,
                    settings.short_redo_seconds, tries)
        script = trim_to_words(script, max(MIN_SHORT_WORDS,
                                           words_for(secs, script.word_count, settings.short_target_seconds)))
        secs = _voice_seconds(script, settings, out, base)
    tempo = base
    wpm = script.word_count / max(secs, 1e-6) * 60          # a slow Short loses viewers in seconds: keep it brisk
    if wpm < settings.short_min_wpm and tempo < settings.short_max_tempo:
        tempo = min(settings.short_max_tempo, base * settings.short_min_wpm / max(wpm, 1.0))
        log.info("Short %s spoken at %.0f wpm: speeding up x%.2f (target >= %d wpm)", job_id, wpm, tempo,
                 settings.short_min_wpm)
        secs = _voice_seconds(script, settings, out, tempo)
    if secs > settings.short_tempo_seconds and tempo < settings.short_max_tempo:
        tempo = min(settings.short_max_tempo, tempo * secs / settings.short_redo_seconds)
        log.warning("Short %s still %.1f s; speeding up x%.2f", job_id, secs, tempo)
        secs = _voice_seconds(script, settings, out, tempo)
    if secs > settings.short_max_seconds:
        raise ShortTooLong(f"the voiced Short is {_mss(secs)} after {tries} shortening tries and tempo x{tempo:.2f} "
                           f"(limit {_mss(settings.short_max_seconds)}); not rendered", seconds=secs)
    return script, tempo, secs


def _video_seconds(path) -> float:
    """Real length of the finished file (ffprobe); 0 if it can't be read."""
    import subprocess

    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip() or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def _release_writer_hold(settings: Settings, store: JobStore, send: bool) -> None:
    held = json.loads(store.kv_get("writer_held", "{}"))
    if held:
        store.kv_set("writer_held", "{}")
        if send:
            _notify(settings, f"▶️ GLIVARAO: Claude is writing again (held since {held.get('since')}); production "
                              "continues.")


def writer_held(store: JobStore) -> dict:
    return json.loads(store.kv_get("writer_held", "{}"))


def _render_with_retry(render_animated, script, out, settings, workers, tempo: float = 1.0):
    """One retry with a single worker: the usual cause of a failed render is memory pressure or a crashed worker.
    A voice outage is not retried here (the voice client already retried with backoff); the video is held."""
    from .tts.voice_lock import VoiceUnavailable

    kw = {"tempo_boost": tempo} if tempo != 1.0 else {}
    try:
        return render_animated(script, out, settings, workers=workers, **kw)
    except VoiceUnavailable:
        raise
    except Exception as exc:
        log.warning("render failed (%s: %s); retrying once with 1 worker", type(exc).__name__, exc)
        return render_animated(script, out, settings, workers=1, **kw)


class AlreadyRunning(RuntimeError):
    pass


def supervised_daily(settings: Settings, store: JobStore, today: date | None = None, send: bool = True,
                     workers: int | None = None, shorts: int | None = None, force: bool = False, retries: int = 1,
                     retry_delay: float = 120.0, lock_path: Path | None = None, notifier=None,
                     scheduled: bool = False) -> DailyResult | None:
    """Production entry point used by the systemd timer.

    - single instance (file lock), so a slow run and the next timer tick never overlap;
    - idempotent: a day that already completed is skipped (use force=True to produce again);
    - checks free disk first; retries a failed run once; on final failure sends a Telegram alert;
    - also alerts when the day finished but any video failed or was rejected by compliance.
    Never uploads, publishes or schedules anything on YouTube."""
    import fcntl

    from .studio.pause import guard

    guard(settings, "daily production")
    import time

    from .sysres import check_disk

    today = today or date.today()
    notifier = notifier or _notify
    lock_path = lock_path or Path(settings.db_path).with_name("daily.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise AlreadyRunning("another daily run holds the lock")
    try:
        done_key = f"daily_done:{today.isoformat()}"
        if store.kv_get(done_key) and not force:
            short_of = _still_needed_today(settings, store, today) if scheduled else 0
            if not short_of:
                log.info("daily set for %s already produced; skipping (use --force to redo)", today)
                return None
            rounds_key = f"daily_replacements:{today.isoformat()}"
            rounds = int(store.kv_get(rounds_key, "0") or 0)
            if rounds >= MAX_REPLACEMENT_ROUNDS:
                log.info("%d video(s) still needed today, but the replacement limit (%d round(s)/day) is reached; "
                         "no more paid writing today (use make-now or --force)", short_of, MAX_REPLACEMENT_ROUNDS)
                return None
            store.kv_set(rounds_key, str(rounds + 1))
            log.info("%d video(s) still needed today (rejected or duplicates don't count): making replacements "
                     "(round %d of %d)", short_of, rounds + 1, MAX_REPLACEMENT_ROUNDS)
        from .studio import delivery

        plan_ = None
        if scheduled and not force:   # the timer checks every 15 min; start when the delivery plan says so
            ok, plan_ = delivery.due(settings, store)
            if not ok:
                log.info("not yet: planned start %s (%s)", f"{plan_['start']:%H:%M}", plan_["why"])
                return None
            delivery.start_run(settings, store, today, plan_)
        check_disk(Path(settings.output_dir))
        last = None
        for attempt in range(retries + 1):
            try:
                res = run_daily_v2(settings, store, today=today, send=send, workers=workers, shorts=shorts,
                                   ignore_input_wait=bool(plan_) and delivery.input_wait_overridden(settings, plan_),
                                   deliver_day=today if plan_ else None)
                break
            except Exception as exc:  # research outage, disk, etc.
                last = exc
                log.exception("daily run attempt %d failed", attempt + 1)
                if attempt < retries:
                    time.sleep(retry_delay)
        else:
            nxt = ""
            if scheduled:   # crash-loop protection: back off 30 min, 1 h, 2 h, then stop for today
                nxt = _back_off(settings, store, today, delivery)
            notifier(settings, f"GLIVARAO daily run FAILED for {today} after {retries + 1} attempts: "
                               f"{type(last).__name__}: {str(last)[:300]}\nSee logs/daily.log on the server."
                               + (f"\n{nxt}" if nxt else ""))
            raise last
        if res.jobs:  # nothing produced (pace / waiting for your input) -> a later run today may still produce
            store.kv_set(done_key, json.dumps([j[0] for j in res.jobs]))
        elif scheduled:   # nothing produced: the 15-minute timer tries again in 2 hours, not every tick
            store.kv_set(f"daily_retry_after:{today.isoformat()}", str(delivery.now_local(settings).timestamp() + 2 * 3600))
        if plan_:
            delivery.close_day(settings, store, today, notifier)
        bad = [j for j in res.jobs if j[2] in ("failed", "rejected_compliance")]
        if bad:
            notifier(settings, f"GLIVARAO {today}: {len(bad)} of {len(res.jobs)} videos need attention:\n" +
                     "\n".join(f"- {j[0]} ({j[1]}): {j[2]}: {j[4]}" for j in bad))
        try:  # batch test finished (every part made, last one published 7+ days ago): the ranking, once
            from .studio import batch as _batch

            if _batch.due_for_report(store, today) and send:
                _batch.send_report(settings, store)
        except Exception:  # noqa: BLE001
            log.exception("batch report failed")
        try:  # buffer low / disk / spend alerts after every run
            from .studio.health import alerts

            for text in alerts(settings, store):
                notifier(settings, text)
        except Exception:  # noqa: BLE001
            log.exception("health alerts failed")
        return res
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()


DAILY_MAX_FAILED_RUNS = 4


def _back_off(settings: Settings, store: JobStore, today: date, delivery) -> str:
    """After a failed scheduled run: no new attempt for 30 min, then 1 h, then 2 h; after 4 failed runs, none
    until tomorrow. Returns the line for the alert."""
    key = f"daily_failures:{today.isoformat()}"
    n = int(store.kv_get(key, "0")) + 1
    store.kv_set(key, str(n))
    now = delivery.now_local(settings)
    if n >= DAILY_MAX_FAILED_RUNS:
        end = now.replace(hour=23, minute=59, second=59, microsecond=0)
        store.kv_set(f"daily_retry_after:{today.isoformat()}", str(end.timestamp()))
        return (f"{n} failed runs today: no more automatic attempts today. Fix the cause, then run "
                "python -m glivarao daily-v2 (or wait for tomorrow).")
    wait = 30 * 2 ** (n - 1)
    store.kv_set(f"daily_retry_after:{today.isoformat()}", str(now.timestamp() + wait * 60))
    return f"Failed run {n} of {DAILY_MAX_FAILED_RUNS} today: next automatic attempt in {wait} min."


def _series_name(store, ctx: dict, brief, today: date) -> str | None:
    """Batch test: a topic's 3 parts are one series ("Card Debt Escape", Part 1-3). While a batch runs, other
    videos get no series (batch testing replaces series mode)."""
    from .studio import batch
    from .studio.pillars import series_for

    b = (ctx.get("card") or {}).get("batch")
    if b:
        return b["series"]
    return None if batch.active(store) else series_for(brief.topic_key, today)


def _still_needed_today(settings: Settings, store: JobStore, today: date) -> int:
    """Videos today still needs (weekly pace; rejected and duplicate videos don't count), until the deadline."""
    if getattr(settings, "pace_mode", "") != "weekly":
        return 0
    from .studio import delivery, week

    now = delivery.now_local(settings)
    if now >= delivery._at(settings, today, settings.delivery_deadline):
        return 0
    n_long, n_short, _ = week.today_quota(store, settings, today)
    return n_long + n_short


def cost_dir(settings: Settings) -> Path:
    return Path(settings.claude_spend_ledger_path).parent


def _notify(settings: Settings, text: str) -> None:
    try:
        from .publish.telegram import notify

        notify(settings, text)
    except Exception:  # an alert failure must never mask the original error
        log.exception("could not send Telegram alert")


def _topic_block(brief, item, script, store=None, today: date | None = None, writer: str = "",
                 duration: float | None = None) -> str:
    """First thing in the review message: what the topic is and why it was picked."""
    from .studio.formats import FORMATS
    from .studio.pillars import pillar_of, series_for
    from .studio.series import next_episode_number

    how = "picked automatically by research" if (item is None or item.auto) else "picked by you"
    p, lt = pillar_of(brief.topic_key), None
    if p is None and brief.topic_key.startswith("pool_"):
        from .studio.pillars import PILLARS
        from .studio.shorts_pool import long_topic, pillar_key

        p = PILLARS.get(pillar_key(brief.topic_key) or "")
        lt = long_topic(brief.topic_key)
    s = series_for(brief.topic_key, today or date.fromisoformat(brief.date))
    lines = [f"TOPIC: {brief.topic} ({how})",
             f"PILLAR: {p.name if p else 'outside the 5 pillars'}"
             + (f" · LONG VIDEO (link it as related): {lt}" if brief.topic_key.startswith("pool_") and lt else "")
             + (f" · SERIES: {s}" + (f" (episode {next_episode_number(store, s, script.format)} if approved)"
                                     if store is not None else "") if s else ""),
             f"FORMAT: {FORMATS.get(script.style or '', FORMATS['explainer']).label if script.format == 'long' else script.style}",
             "WHY THIS TOPIC:"]
    lines += [f"• {w}" for w in ((item.why if item is not None and item.why else brief.why)[:8])]
    take = (item.creator_input if item is not None else "") or ""
    lines.append(f"YOUR TAKE: \"{take[:300]}\"" if take else "YOUR TAKE: none received (made without \"My take\")")
    if duration:
        m, sec = divmod(int(round(duration)), 60)
        lines.append(f"LENGTH: {m}:{sec:02d} ({script.word_count} words, "
                     f"{script.word_count / max(duration, 1) * 60:.0f} words/min)"
                     + (" — Short, limit 0:59" if script.format == "short" else ""))
    if writer:
        lines.append(f"WRITER: {writer}")
    lines.append("Don't like the topic? Tap ❌ Reject: the whole video is discarded and nothing is uploaded.")
    return "\n".join(lines)


def _why_card(brief, report: dict, item=None) -> str:
    runners = [t for t in report.get("ranked", [])[:4] if t["key"] != brief.topic_key][:2]
    if item is not None and item.auto:
        picked = "Picked automatically by research.\n\n" + "\n".join(f"- {w}" for w in item.why)
    elif item is not None:
        picked = f"Picked by you on {item.picked_at[:10]} from the weekly ideas."
    else:
        picked = "Picked automatically."
    if item is not None and item.creator_input:
        picked += f"\n\nYour take: \"{item.creator_input}\""
    lines = [f"# Why \"{brief.topic}\" was chosen ({brief.date})", "", picked, "",
             f"Research score {brief.score}/100 · {brief.confidence} confidence · {brief.category} · {brief.market}",
             "", "## Evidence"] + [f"- {w}" for w in brief.why]
    lines += ["", f"**Angle:** {brief.angle}", "", "## Runner-up topics"]
    lines += [f"- {t['topic']} ({t['score']}, {t['confidence']})" for t in runners]
    lines += ["", "Scores are opportunity estimates, not predictions of views. Full report: "
              f"reports/research/{brief.date}.md"]
    return "\n".join(lines) + "\n"
