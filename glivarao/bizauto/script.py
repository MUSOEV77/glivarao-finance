"""Claude writes the storyboard: 7 sections, scene by scene, grounded ONLY in the fact sheet and in what the real
recording showed. Code checks it (length, structure, numbers, demo steps, hype) and asks for one fix if needed."""
from __future__ import annotations

import json
import re

from .facts import Topic

SECTIONS = ["hook", "intro", "problem", "solution", "demo", "results", "conclusion"]
VISUALS = ["stock", "screen", "diagram", "title", "stat"]
CAMERAS = ["static", "slow_push", "pan_left", "pan_right"]
HYPE = re.compile(r"\b(game[- ]changer|revolutioni[sz]e|insane|mind[- ]blowing|skyrocket|10x your|"
                   r"passive income|secret (trick|hack)|guaranteed|never work again|replace your (whole )?staff)\b",
                   re.I)
WORDS = (1250, 1750)          # about 8.5-12 minutes at ~150 words/min

_str = {"type": "string"}
SCENE = {"type": "object", "additionalProperties": False,
         "required": ["n", "section", "visual", "stock_query", "screen_step", "camera", "background",
                      "on_screen_text", "narration", "sfx", "transition", "assets", "diagram_nodes"],
         "properties": {"n": {"type": "integer"}, "section": {"type": "string", "enum": SECTIONS},
                        "visual": {"type": "string", "enum": VISUALS}, "stock_query": _str, "screen_step": _str,
                        "camera": {"type": "string", "enum": CAMERAS}, "background": _str,
                        "on_screen_text": _str, "narration": _str, "sfx": _str, "transition": _str, "assets": _str,
                        "diagram_nodes": {"type": "array", "items": _str}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["titles", "final_title", "description", "tags", "thumbnails", "final_thumbnail", "scenes",
                       "shorts"],
          "properties": {
              "titles": {"type": "array", "items": _str}, "final_title": _str, "description": _str,
              "tags": {"type": "array", "items": _str},
              "thumbnails": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False, "required": ["text", "concept", "uses"],
                  "properties": {"text": _str, "concept": _str,
                                 "uses": {"type": "string", "enum": ["screenshot", "stat"]}}}},
              "final_thumbnail": {"type": "integer"},
              "scenes": {"type": "array", "items": SCENE},
              "shorts": {"type": "array", "items": {
                  "type": "object", "additionalProperties": False,
                  "required": ["scenes", "hook_text", "title", "script"],
                  "properties": {"scenes": {"type": "array", "items": {"type": "integer"}}, "hook_text": _str,
                                 "title": _str, "script": _str}}}}}

SYSTEM = ("You are the head writer of a calm, credible American technology documentary channel about AI business "
          "automation for small-business owners. Natural spoken American English, like a smart friend who runs a "
          "business: short sentences, concrete, no hype, no ad-speak, no 'smash that like button'. You never invent "
          "results, savings, testimonials, prices or software features. Answer with JSON only.")


def _recording_block(rec: dict) -> str:
    steps = [s for s in rec.get("steps", []) if s.get("ok")]
    lines = []
    for a, b in zip(steps, steps[1:] + [{"t": rec.get("duration", steps[-1]["t"] if steps else 0)}]):
        lines.append(f"- {a['step']}: {a['note']} (about {max(0.0, b['t'] - a['t']):.0f} s of real screen)")
    res = rec.get("results") or []
    out = "REAL SCREEN RECORDING STEPS you may use as screen_step (only these):\n" + "\n".join(lines)
    if res:
        out += "\n\nWHAT THE LIVE RUN REALLY RETURNED (quote faithfully, never improve it):\n" + json.dumps(res, indent=1)
    elif rec.get("result_panel"):
        out += "\n\nTEXT VISIBLE IN THE RESULT PANEL AFTER THE LIVE RUN:\n" + rec["result_panel"][:4000]
    else:
        out += "\n\nThe run's answers could not be read back: describe the result screens only in general terms."
    return out


def prompt(topic: Topic, rec: dict, fix: list[str] | None = None) -> str:
    facts = "\n".join(f"- {f.text} (source: {f.source}, {f.url})" for f in topic.facts)
    limits = "\n".join(f"- {x}" for x in topic.limits)
    p = f"""Write the full storyboard for one long-form video (8-12 minutes, {WORDS[0]}-{WORDS[1]} narrated words).

TOPIC: {topic.title_idea}
ANGLE: {topic.angle}
AUDIENCE: {topic.audience}

FACT SHEET (the ONLY numbers, prices and claims allowed, besides what the live run returned):
{facts}

HONEST LIMITATIONS (say each one somewhere, plainly):
{limits}

{_recording_block(rec)}

STRUCTURE (section values, in this order; several scenes per section):
1 hook (0-20 s): THE RESULT FIRST: show the score screen (screen_step "open_score" or "result_scrolled" if recorded)
  and say the real numbers (emails, correct, sent to a human, cost). No intro, no channel name.
2 intro (20-60 s): what they will see and why it matters to their business.
3 problem (1-2 min): the BUSINESS problem at a front desk (missed urgent emails, repeated questions, time), fact
  sheet numbers only. Business outcomes before any software detail.
4 solution (2-4 min): what n8n is, self-hosted vs cloud (fact sheet prices only), how the 4 steps work.
5 demo (3-4 min): narrate the REAL screen step by step; every demo scene has visual "screen" and a screen_step from
  the list; say what is on screen right now; read out what the AI really answered.
6 results (about 1 min): the real score, at least one real MISTAKE read out, what the run cost (only what the run
  reported), and that a person still reviews every draft.
7 conclusion (30-45 s): honest verdict and one relevant call to action (e.g. try it on 10 of your own emails, with
  a human approving replies).

SCENES: 28-40 scenes, each 8-30 seconds of narration. Vary visuals: stock (real-world business footage; stock_query =
2-4 plain English words for a Pexels search, e.g. "dental receptionist phone", never a brand), screen (real
recording), diagram (clearly a concept drawing; diagram_nodes = 3-5 short labels), title (big clean typography),
stat (one fact-sheet number big, with its source). Never two stock scenes with the same query. Never the same visual
type more than 3 scenes in a row except in the demo. on_screen_text: max 7 words, or "" for none. camera, background,
sfx, transition, assets: short production notes. screen_step "" unless visual is screen.

TITLES: 3 variations (max 70 characters, honest, US search intent, no clickbait, no fake numbers) + final_title.
THUMBNAILS: 2 concepts: text max 4 words, it must be literally true for THIS video (no promised savings or results the demo did not show); uses "screenshot" (real n8n canvas) or "stat"; final_thumbnail = 0 or 1.
DESCRIPTION: 3 short paragraphs + "Sources:" lines with the fact-sheet URLs + "Sample emails are fictional." TAGS: 12.
SHORTS: exactly 3 INDEPENDENT clips, each with its OWN script (55-100 words, 20-40 seconds): a standalone hook in the
first sentence, one idea, a clear conclusion in the last sentence; understandable without the long video; only facts
from the fact sheet or the real run. scenes = 2-4 consecutive scene numbers whose VISUALS fit the script (they are
re-edited under the new voice). hook_text = max 6 words shown in the first 2 seconds; title max 60 characters. Make
the three different: the result, one email the AI must never answer alone, the real cost."""
    if fix:
        p += "\n\nYOUR PREVIOUS VERSION HAD THESE PROBLEMS. Fix all of them:\n" + "\n".join(f"- {x}" for x in fix)
    return p


def _numbers(text: str) -> set[str]:
    return {m.replace(",", "") for m in re.findall(r"\$?\d[\d,]*(?:\.\d+)?%?", text)}


def check(sb: dict, topic: Topic, rec: dict) -> list[str]:
    probs: list[str] = []
    scenes = sb.get("scenes", [])
    words = sum(len(s["narration"].split()) for s in scenes)
    if not WORDS[0] <= words <= WORDS[1]:
        probs.append(f"narration is {words} words; it must be {WORDS[0]}-{WORDS[1]}")
    if [s["n"] for s in scenes] != list(range(1, len(scenes) + 1)):
        probs.append("scene numbers must be 1, 2, 3 ... without gaps")
    secs = [s["section"] for s in scenes]
    for sec in SECTIONS:
        if sec not in secs:
            probs.append(f"section {sec!r} is missing")
    order = [SECTIONS.index(s) for s in secs]
    if order != sorted(order):
        probs.append("sections are out of order")
    ok_steps = {s["step"] for s in rec.get("steps", []) if s.get("ok")}
    for s in scenes:
        if s["visual"] == "screen" and s["screen_step"] not in ok_steps:
            probs.append(f"scene {s['n']}: screen_step {s['screen_step']!r} is not a recorded step")
        if s["visual"] == "stock" and not s["stock_query"].strip():
            probs.append(f"scene {s['n']}: stock scene without stock_query")
        if HYPE.search(s["narration"]) or HYPE.search(s["on_screen_text"]):
            probs.append(f"scene {s['n']}: hype wording")
        if len(s["on_screen_text"].split()) > 7:
            probs.append(f"scene {s['n']}: on_screen_text longer than 7 words")
    if sum(1 for s in scenes if s["section"] == "demo" and s["visual"] == "screen") < 5:
        probs.append("the demo needs at least 5 real screen scenes")
    allowed = _numbers(topic.angle)
    for f in topic.facts:
        allowed |= _numbers(f.text)
    allowed |= _numbers(json.dumps(rec.get("results") or "")) | _numbers(rec.get("result_panel", "")[:4000])
    allowed |= {str(i) for i in range(0, 13)} | {"2023", "2026", "2027"}
    for s in scenes:
        for n in _numbers(s["narration"] + " " + s["on_screen_text"]):
            if n not in allowed and n.rstrip("%") not in allowed and n.lstrip("$") not in allowed:
                probs.append(f"scene {s['n']}: number {n} is not in the fact sheet or the real run")
    shorts = sb.get("shorts", [])
    if len(shorts) != 3:
        probs.append("exactly 3 shorts are needed")
    by_n = {s["n"]: s for s in scenes}
    for k, sh in enumerate(shorts, 1):
        w = len(sh.get("script", "").split())
        if not 50 <= w <= 105:
            probs.append(f"short {k}: its own script is {w} words; it must be 55-100 words")
        if any(n not in by_n for n in sh["scenes"]):
            probs.append(f"short {k}: scenes {sh['scenes']} are not all existing scene numbers")
        if HYPE.search(sh.get("script", "")):
            probs.append(f"short {k}: hype wording")
        for n in _numbers(sh.get("script", "")):
            if n not in allowed and n.rstrip("%") not in allowed and n.lstrip("$") not in allowed:
                probs.append(f"short {k}: number {n} is not in the fact sheet or the real run")
        if sh["scenes"] != list(range(sh["scenes"][0], sh["scenes"][0] + len(sh["scenes"]))) if sh["scenes"] else True:
            probs.append(f"short {k}: scenes must be consecutive")
    if len(sb.get("titles", [])) != 3 or len(sb.get("thumbnails", [])) != 2:
        probs.append("need 3 titles and 2 thumbnail concepts")
    for t in sb.get("thumbnails", []):
        if len(t["text"].split()) > 4:
            probs.append(f"thumbnail text {t['text']!r} has more than 4 words")
    return probs


def write(settings, topic: Topic, rec: dict, chat=None) -> tuple[dict, list[str], float]:
    """(storyboard, remaining problems, usd). One fix round at most (cost control)."""
    from ..scriptgen.backends import openrouter_chat

    chat = chat or openrouter_chat
    usd = 0.0
    fix: list[str] | None = None
    sb: dict = {}
    probs: list[str] = []
    for _ in range(2):
        text, usage = chat(settings, SYSTEM, prompt(topic, rec, fix), max_tokens=16000, schema=SCHEMA)
        usd += float(usage.get("cost") or 0)
        sb = json.loads(text)
        sb["scenes"] = sorted(sb["scenes"], key=lambda s: s["n"])
        probs = check(sb, topic, rec)
        if not probs:
            break
        fix = probs
    return sb, probs, usd
