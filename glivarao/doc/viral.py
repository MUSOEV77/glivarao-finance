"""Viral checklist: every doc story is scored before rendering, so weak openings never reach YouTube unnoticed.

Rules come from what moved our own numbers (Dec 2026) and the Shorts research: viewers decide in ~2 seconds, a
logo/title-card opening reads as an ad, a big number or a question at frame one holds, loops and an ending question
raise rewatches and comments. Longs live on the thumbnail + title and the first 30 seconds.
"""
from __future__ import annotations

import re

NUM = re.compile(r"\d|\$|%|¢|\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve|hundred|thousand|million|"
                 r"billion|trillion)\b", re.I)
STRONG_OPENERS = {"stat", "phone_lock", "phone_sms", "phone_call", "art", "photo", "chart"}


def _words(text: str) -> int:
    return len(text.split())


def check(story: dict) -> tuple[int, list[str]]:
    """(score 0-100, problems). 80+ is ready; below 60 should be rewritten."""
    probs: list[str] = []
    scenes = story.get("scenes", [])
    if not scenes:
        return 0, ["no scenes"]
    first, last = scenes[0], scenes[-1]
    total = sum(_words(s["say"]) for s in scenes)
    if story.get("format") == "long":
        title = story.get("title", "")
        if len(title) > 70:
            probs.append(f"title {len(title)} chars (keep it under 70 so it is not cut)")
        th = story.get("thumb")
        if not th:
            probs.append("no 'thumb' (AI thumbnail scene + 2 short lines)")
        elif any(_words(t) > 3 for t in th.get("text", [])):
            probs.append("thumbnail lines over 3 words")
        if _words(first["say"]) > 25:
            probs.append("first line over 25 words: open with the most shocking fact")
        if not any("?" in s["say"] or " but " in s["say"].lower() for s in scenes[:3]):
            probs.append("no open question / 'but' twist in the first 3 scenes")
        if sum(1 for s in scenes if s.get("chapter")) < 3:
            probs.append("fewer than 3 chapters")
        if not NUM.search(title + " " + first["say"]):
            probs.append("no number in the title or first line")
    else:
        hook = story.get("hook") or []
        if len(hook) != 2:
            probs.append("hook must be 2 short lines")
        elif any(_words(h) > 4 for h in hook):
            probs.append("hook line over 4 words")
        if story.get("hook_mode") != "top":
            probs.append("hook_mode is not 'top' (dimmed title card reads as an ad)")
        if first["visual"]["type"] not in STRONG_OPENERS:
            probs.append(f"first visual '{first['visual']['type']}' is a text card, not motion/number/scene")
        if _words(first["say"]) > 14:
            probs.append("first line over 14 words")
        if not NUM.search(" ".join(hook) + " " + first["say"]):
            probs.append("no number or price in the hook/first line")
        if not story.get("loop"):
            probs.append("not a loop")
        if total > 40:
            probs.append(f"{total} words (over 40, longer than ~15 s)")
        if not (last["say"].rstrip().endswith("?") or last["say"].rstrip().endswith("...")):
            probs.append("last line is neither a question nor a loop back ('...')")
        if not any(s["visual"]["type"] == "art" for s in scenes):
            probs.append("no AI art scene")
    score = max(0, 100 - 15 * len(probs))
    return score, probs
