"""The channel learns from its own YouTube analytics (kv 'analytics_daily', filled daily by analytics-pull).

What it changes automatically (never stops variety, only reorders):
* Shorts topics: Shorts about a long-video topic whose Shorts get more views than the channel median are written
  FIRST; weaker long topics still come, after them.
* Hooks: a hook type whose 30-second retention is clearly below the channel average (>= 3 measured videos) is used
  LAST in the rotation.
`channel-review` sends the whole picture to Telegram: best/worst videos, topics, hooks, and the next long topic.
Nothing is changed on YouTube."""
from __future__ import annotations

import json
from statistics import mean, median

MIN_PER_GROUP = 2      # a long topic needs >= 2 measured Shorts before it counts as a winner
MIN_HOOK = 3           # a hook type needs >= 3 measured videos before it can be judged weak
WEAK = 0.7             # weak hook: 30-s retention below 70% of the channel average


def data(store) -> dict:
    try:
        return json.loads(store.kv_get("analytics_daily", "{}") or "{}")
    except (TypeError, ValueError):
        return {}


def _pool_jobs(store) -> dict:
    try:
        return json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}")
    except (TypeError, ValueError):
        return {}


def short_groups(store, d: dict | None = None) -> dict:
    """{long topic key: {'views': avg, 'r30': avg or None, 'n': count}} for measured pool Shorts."""
    from .shorts_pool import LONG_TOPIC

    d = data(store) if d is None else d
    g: dict[str, list[dict]] = {}
    for job, slug in _pool_jobs(store).items():
        m = d.get(job)
        lt = LONG_TOPIC.get(slug)
        if m and lt and m.get("format") == "short":
            g.setdefault(lt, []).append(m)
    out = {}
    for k, ms in g.items():
        r = [x["r30"] for x in ms if x.get("r30") is not None]
        out[k] = {"views": mean(x.get("views", 0) or 0 for x in ms), "r30": mean(r) if r else None, "n": len(ms)}
    return out


def winner_topics(store, d: dict | None = None) -> set[str]:
    """Long topics whose Shorts beat the median of all measured long topics (needs >= 2 topics with data)."""
    g = {k: v for k, v in short_groups(store, d).items() if v["n"] >= MIN_PER_GROUP}
    if len(g) < 2:
        return set()
    med = median(v["views"] for v in g.values())
    return {k for k, v in g.items() if v["views"] > med}


def hook_scores(store, fmt: str, d: dict | None = None) -> dict:
    """{hook type: (avg 30-s retention, count)} for measured videos of this format."""
    from .variety import history

    d = data(store) if d is None else d
    g: dict[str, list[float]] = {}
    for h in history(store, fmt):
        m = d.get(h.get("job", ""))
        if m and h.get("hook_type") and m.get("r30") is not None:
            g.setdefault(h["hook_type"], []).append(float(m["r30"]))
    return {k: (mean(v), len(v)) for k, v in g.items()}


def weak_hooks(store, fmt: str, d: dict | None = None) -> set[str]:
    s = {k: v for k, v in hook_scores(store, fmt, d).items() if v[1] >= MIN_HOOK}
    if len(s) < 2:
        return set()
    avg = mean(v[0] for v in s.values())
    return {k for k, v in s.items() if v[0] < WEAK * avg}


def _title(store, job: str) -> str:
    from . import series as S

    for e in S.episodes(store):
        if e["job"] == job and e.get("title"):
            return e["title"]
    try:
        return store.get(job).topic
    except KeyError:
        return job


def review_text(store, d: dict | None = None) -> str:
    from .shorts_pool import LONG_TOPIC  # noqa: F401  (imported for the names below)

    d = data(store) if d is None else d
    lines = ["🔎 GLIVARAO channel review (YouTube analytics, last 90 days)"]
    if not d:
        return "\n".join(lines + ["No measured videos yet: run analytics-pull after the YouTube sign-in."])
    for fmt, name in (("long", "LONG videos"), ("short", "SHORTS")):
        rows = sorted(((j, m) for j, m in d.items() if m.get("format") == fmt), key=lambda t: -(t[1].get("views") or 0))
        if not rows:
            continue
        lines += ["", f"{name}: {len(rows)} measured, avg {mean(m.get('views', 0) or 0 for _, m in rows):.0f} views"]
        for label, part in (("Best", rows[:3]), ("Weakest", rows[-3:] if len(rows) > 3 else [])):
            for j, m in part:
                extra = []
                if m.get("ctr"):
                    extra.append(f"CTR {m['ctr']:.1f}%")
                if m.get("avp"):
                    extra.append(f"viewed {m['avp']:.0f}%")
                if m.get("r30") is not None:
                    extra.append(f"30s {m['r30'] * 100:.0f}%")
                lines.append(f"{label}: {_title(store, j)[:60]} — {m.get('views', 0):.0f} views"
                             + (f" ({', '.join(extra)})" if extra else ""))
    g = short_groups(store, d)
    if g:
        lines += ["", "Shorts by long-video topic (avg views):"]
        for k, v in sorted(g.items(), key=lambda kv: -kv[1]["views"]):
            lines.append(f"• {k}: {v['views']:.0f} views, {v['n']} Shorts"
                         + (f", 30s {v['r30'] * 100:.0f}%" if v["r30"] is not None else ""))
    hs = hook_scores(store, "short", d)
    if hs:
        lines += ["", "Shorts hooks (30-s retention): " + ", ".join(
            f"{k} {v[0] * 100:.0f}% ({v[1]})" for k, v in sorted(hs.items(), key=lambda kv: -kv[1][0]))]
    win, weak = winner_topics(store, d), weak_hooks(store, "short", d)
    lines += ["", "What the system does now:",
              "• Shorts topics first: " + (", ".join(sorted(win)) if win else "not enough data yet (rotation as before)"),
              "• Hooks used last: " + (", ".join(sorted(weak)) if weak else "none (not enough data or all similar)")]
    if g:
        best = max(g.items(), key=lambda kv: kv[1]["views"])[0]
        lines.append(f"• Next long video: a new part on '{best}' (its Shorts pull the most views)")
    return "\n".join(lines)


__all__ = ["data", "short_groups", "winner_topics", "hook_scores", "weak_hooks", "review_text"]
