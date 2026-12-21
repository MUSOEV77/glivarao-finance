"""Visual variety: every video gets its own combination of caption style, transitions, grade, grain, camera moves,
paper card and sound bed, chosen to differ as much as possible from the channel's last videos. The channel identity
(name, colours, voice) stays fixed; the packaging changes, so no two videos look like copies of each other.

The choice is stored per video (data/doc_styles.json): re-rendering the same video keeps its look.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

OPTIONS = {
    "caption": ["stroke", "box", "karaoke"],
    "cap_y": [1430, 1290],
    "transition": ["dip", "flash", "whip", "punch"],
    "sat": [0.62, 0.74, 0.88],
    "temp": ["warm", "neutral", "cool"],
    "grain": [1.5, 3.0, 4.5],
    "vignette": [0.45, 0.55, 0.66],
    "moves": ["in-out", "out-in", "pan"],
    "paper": ["cream", "white", "aged"],
    "tilt": [-2.2, 1.6, -1.0],
    "brand": ["center", "left"],
    "bed": ["low", "mid", "pulse"],
    "bg": ["bokeh", "grid", "glow"],
    "layout": ["center", "left"],
    "chart": ["line", "bars"],
    "palette": [0, 1, 2, 3, 4],
}
TEMP = {"warm": (1.05, 1.0, 0.9), "neutral": (1.0, 1.0, 1.0), "cool": (0.94, 1.0, 1.07)}
PAPER = {"cream": (236, 229, 212), "white": (244, 242, 236), "aged": (226, 212, 182)}


def _sig(st: dict) -> tuple:
    return tuple(st.get(k) for k in OPTIONS)


def pick(channel: str, slug: str, path: Path, recent: int = 4) -> dict:
    data = json.loads(path.read_text()) if path.exists() else {"videos": []}
    for v in data["videos"]:
        if v["channel"] == channel and v["slug"] == slug:
            return v["style"]
    last = [v["style"] for v in data["videos"] if v["channel"] == channel][-recent:]
    rng = random.Random(int(hashlib.sha1(f"{channel}|{slug}".encode()).hexdigest()[:8], 16))
    best, best_score = None, -1.0
    for _ in range(60):
        cand = {k: rng.choice(v) for k, v in OPTIONS.items()}
        # differ from every recent video, weighting the newest most
        score = sum((i + 1) * sum(cand[k] != old.get(k) for k in OPTIONS) + 3 * (cand["palette"] != old.get("palette")) for i, old in enumerate(last))
        score += rng.random() * 0.5
        if not last:
            score = rng.random()
        if score > best_score:
            best, best_score = cand, score
    data["videos"].append({"channel": channel, "slug": slug, "style": best})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))
    return best


def forget(path: Path, slugs: list[str]) -> None:
    """Drop the stored look of these videos so the next render picks a new one."""
    if not path.exists():
        return
    data = json.loads(path.read_text())
    data["videos"] = [v for v in data["videos"] if v["slug"] not in set(slugs)]
    path.write_text(json.dumps(data, indent=1))


__all__ = ["pick", "forget", "OPTIONS", "TEMP", "PAPER"]
