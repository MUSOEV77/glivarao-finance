"""Pilot, end to end: storyboard (Claude) -> voice (locked Gemini voice) -> visuals (Pexels, real screen, diagrams,
cards) -> long video + .srt -> 3 Shorts -> 2 thumbnails -> quality checks -> cost report -> Telegram for review.
Nothing is uploaded to YouTube."""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

import numpy as np

from . import render as R
from .facts import PILOT, Topic
from .script import write as write_storyboard

log = logging.getLogger(__name__)
PAD = 0.3                      # breath after each scene


def _segments(rec: dict) -> dict[str, tuple[float, float]]:
    steps = [s for s in rec.get("steps", []) if s.get("ok")]
    ends = [s["t"] for s in steps[1:]] + [rec.get("duration", steps[-1]["t"] + 5 if steps else 0)]
    return {s["step"]: (s["t"], e) for s, e in zip(steps, ends)}


def _short_text(sentences) -> list[tuple[float, float, str]]:
    return [(s.start, s.end, s.text) for s in sentences]


class Voice:
    """Narrates each scene with the channel's locked narrator; returns (audio, sr, sentence cues)."""

    def __init__(self, settings, store, text: str, narrator=None):
        from ..tts.kokoro import KOKORO_SR

        self.sr = KOKORO_SR
        if narrator is None:
            from ..tts.narrator import get_narrator

            narrator = get_narrator(settings, text, store=store).narrator
        self.n = narrator

    def __call__(self, text: str):
        nar = self.n.narrate(text)
        return nar.audio, [(s.start, s.end, s.text) for s in nar.sentences]

    @property
    def usd(self) -> float:
        return float(getattr(self.n, "spent_usd", 0.0) or 0.0)


def build(settings, store, out: Path, topic: Topic = PILOT, chat=None, narrator=None, stock=None) -> dict:
    t_start = time.time()
    rec_dir = out / "recording"
    rec = json.loads((rec_dir / "recording.json").read_text())
    panel = rec_dir / "result_panel.txt"
    if panel.exists():
        rec["result_panel"] = panel.read_text()
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)

    sb_file = out / "storyboard.json"
    if sb_file.exists():                       # re-render without paying for a new script
        saved = json.loads(sb_file.read_text())
        sb, probs, usd_script = saved["storyboard"], saved["problems"], 0.0
    else:
        sb, probs, usd_script = write_storyboard(settings, topic, rec, chat=chat)
        R.save_json({"storyboard": sb, "problems": probs, "usd": usd_script}, sb_file)
    scenes = sb["scenes"]

    voice = Voice(settings, store, "\n\n".join(s["narration"] for s in scenes), narrator)
    if stock is None:
        from .stock import fetch as stock
    segs = _segments(rec)
    cursor: dict[str, float] = {}
    frame_bg = R.screen_frame_bg(work / "screen_bg.png")
    screen = rec_dir / rec["video"]
    used: set[int] = set()
    credits, notes = [], []
    clips, audio_parts, cues_all, tl = [], [], [], R.Timeline()
    t = 0.0
    for s in scenes:
        audio, cues = voice(s["narration"])
        audio = np.concatenate([audio, np.zeros(int(PAD * voice.sr), np.float32)])
        d = len(audio) / voice.sr
        dst = work / f"s{s['n']:02d}.mp4"
        txt = s["on_screen_text"].strip()
        kind = s["visual"]
        try:
            if kind == "stock":
                meta = stock(s["stock_query"], out / "stock", used)
                credits.append(f"{meta['author']} (Pexels) {meta['url']}")
                R.stock_clip(Path(meta["path"]), d, s["camera"], txt, dst)
            elif kind == "screen":
                a, b = segs[s["screen_step"]]
                st = cursor.get(s["screen_step"], a)
                st = st if st < b - 1 else a
                R.screen_clip(screen, st, d, s["camera"], txt, dst, frame_bg)
                cursor[s["screen_step"]] = st + d
            elif kind == "diagram":
                R.diagram_clip(s["diagram_nodes"], d, txt, dst)
            elif kind == "stat":
                big, rest = _stat_parts(txt or _headline(s["narration"]))
                src = next((f.source for f in topic.facts if big.strip("$+%") and big.strip("$+%") in f.text), "")
                R.card_clip(R.card_png("stat", big, rest, work / f"s{s['n']:02d}.png",
                                       f"Source: {src}" if src else ""), d, dst)
            else:
                R.card_clip(R.card_png("title", txt or _headline(s["narration"]), "", work / f"s{s['n']:02d}.png"),
                            d, dst)
        except Exception as exc:  # noqa: BLE001  a missing asset never stops the pilot: say so, use a card
            notes.append(f"scene {s['n']} ({kind}): {type(exc).__name__}: {str(exc)[:140]} -> title card used")
            R.card_clip(R.card_png("title", txt or _headline(s["narration"]), "", work / f"s{s['n']:02d}.png"), d, dst)
        clips.append(dst)
        audio_parts.append(audio)
        cues_all += [(t + a, t + b, x) for a, b, x in cues]
        tl.scenes.append({"n": s["n"], "start": t, "dur": d, "visual": kind})
        t += d

    wav = R.write_wav(np.concatenate(audio_parts), voice.sr, work / "narration.wav")
    master = R.concat(clips, wav, out / "long_master.mp4", work)
    sub_cues = [(a, b, c) for x, y, line in cues_all for a, b, c in _split_cue(x, y, line, 12)]
    (out / "long_captions.srt").write_text(R.srt(sub_cues))

    shorts = []
    clip_of = {s["n"]: c for s, c in zip(scenes, clips)}
    for k, sh in enumerate(sb["shorts"][:3], 1):
        try:
            audio, cues = voice(sh["script"])
            wav_k = R.write_wav(np.concatenate([audio, np.zeros(int(0.4 * voice.sr), np.float32)]), voice.sr,
                                work / f"short_{k}.wav")
            sc = [x for a, b, line in cues for x in _split_cue(a, b, line, 4)]
            p = R.short_own([clip_of[n] for n in sh["scenes"] if n in clip_of], wav_k, sc, sh["hook_text"],
                            out / f"short_{k}.mp4", work)
            shorts.append({"file": p.name, "title": sh["title"], "seconds": round(R.probe_duration(p), 1),
                           "scenes": sh["scenes"], "script": sh["script"]})
        except Exception as exc:  # noqa: BLE001
            notes.append(f"short {k}: {type(exc).__name__}: {str(exc)[:140]}")

    shots = rec_dir / "shots"
    canvas = next(iter(sorted(shots.glob("*_end.png")) or sorted(shots.glob("*_canvas*.png"))), None)
    stat_line = next((f.source for f in topic.facts), "")
    thumbs = []
    for k, th in enumerate(sb["thumbnails"][:2], 1):
        thumbs.append(R.thumbnail(th["text"], th["uses"], canvas, out / f"thumbnail_{k}.jpg",
                                  "" if th["uses"] == "screenshot" else stat_line).name)

    demo_cost = sum(float(r.get("cost_usd") or 0) for r in rec.get("results") or [] if "SCORE" not in r)
    report = {
        "final_title": sb["final_title"], "titles": sb["titles"], "description": sb["description"],
        "credits": credits, "tags": sb["tags"], "thumbnails": thumbs, "final_thumbnail": sb["final_thumbnail"] + 1,
        "thumbnail_concepts": sb["thumbnails"], "long": master.name, "captions": "long_captions.srt",
        "long_minutes": round(R.probe_duration(master) / 60, 2), "shorts": shorts,
        "script_problems_left": probs, "notes": notes, "leak_check": rec.get("leak_check"),
        "costs_usd": {"storyboard_claude": round(usd_script, 4), "voice_gemini": round(voice.usd, 4),
                      "demo_run_openrouter": round(demo_cost, 5), "stock_pexels": 0.0, "n8n_self_hosted": 0.0},
        "render_minutes": round((time.time() - t_start) / 60, 1),
    }
    report["costs_usd"]["total"] = round(sum(v for v in report["costs_usd"].values()), 4)
    report["qc"] = quality(report, sb, tl, out)
    R.save_json(report, out / "report.json")
    return report


def _headline(text: str, words: int = 7) -> str:
    """A whole-word headline from the narration (never a word cut in half)."""
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0]
    w = first.split()
    return " ".join(w[:words]).rstrip(",;:") + ("..." if len(w) > words else "")


def _stat_parts(text: str) -> tuple[str, str]:
    """'Over 10 hours a week' -> ('10+', 'hours a week'): the number big, the rest under it."""
    w = text.split()
    k = next((i for i, x in enumerate(w) if re.search(r"\d", x)), None)
    if k is None:
        return text, ""
    big = w[k] + ("+" if k and w[k - 1].lower() in ("over", "more") else "")
    return big, " ".join(w[:k - 1 if big.endswith("+") and k else k] + w[k + 1:])


def _split_cue(a: float, b: float, text: str, max_words: int):
    parts = R.chunk_caption(text, max_words)
    n = sum(len(p.split()) for p in parts) or 1
    t = a
    for p in parts:
        dt = (b - a) * len(p.split()) / n
        yield (t, t + dt, p)
        t += dt


def quality(report: dict, sb: dict, tl: R.Timeline, out: Path) -> list[str]:
    """Plain pass/fail lines for the checklist in the brief (what code can measure)."""
    q = []
    m = report["long_minutes"]
    q.append(("OK" if 8 <= m <= 12.5 else "FAIL") + f": long video length {m} min (8-12)")
    runs, prev, worst = 0, "", 0
    for s in tl.scenes:
        runs = runs + 1 if s["visual"] == prev else 1
        prev = s["visual"]
        worst = max(worst, runs if s["visual"] != "screen" else 0)
    q.append(("OK" if worst <= 3 else "FAIL") + f": longest run of the same visual type (outside the demo) = {worst}")
    queries = [s["stock_query"].lower() for s in sb["scenes"] if s["visual"] == "stock"]
    q.append(("OK" if len(queries) == len(set(queries)) else "FAIL") + ": no repeated stock search")
    q.append(("OK" if not report["script_problems_left"] else "FAIL") + ": script checks (facts, structure, hype)"
             + ("" if not report["script_problems_left"] else ": " + "; ".join(report["script_problems_left"][:4])))
    q.append(("OK" if report["leak_check"] == "clean" else "WARN") + f": screen recording key check: "
             f"{report['leak_check']}")
    for sh in report["shorts"]:
        q.append(("OK" if 20 <= sh["seconds"] <= 45 else "WARN") + f": {sh['file']} {sh['seconds']} s (20-45)")
    if len(report["shorts"]) < 3:
        q.append("FAIL: fewer than 3 Shorts were made")
    lufs = _loudness(out / report["long"])
    q.append(("OK" if lufs is not None and -16 <= lufs <= -12 else "WARN") + f": loudness {lufs} LUFS (-14 target)")
    q.append("MANUAL: is the narration natural? is the opening engaging? (watch the first 30 s)")
    q.append("NOTE: no background music or sound effects yet (needs a licensed music source)")
    return q


def _loudness(p: Path) -> float | None:
    import subprocess

    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(p), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", r.stderr)
    return float(m[-1]) if m else None


def send_review(settings, out: Path, report: dict, client=None) -> None:
    """Preview + Shorts + thumbnails + summary to Telegram. Never uploads to YouTube."""
    from ..publish.telegram import _client, _chunks

    c = _client(settings, client)
    chat = settings.telegram_approver_chat_id
    costs = report["costs_usd"]
    summary = (f"🎬 AI AUTOMATION PILOT (not uploaded)\nFinal title: {report['final_title']}\n\nTitle options:\n"
               + "\n".join(f"{i}. {t}" for i, t in enumerate(report["titles"], 1))
               + f"\n\nLong: {report['long_minutes']} min + captions .srt\nShorts: "
               + ", ".join(f"{s['file']} ({s['seconds']} s)" for s in report["shorts"])
               + f"\nRecommended thumbnail: {report['final_thumbnail']}\n\nQUALITY CHECK:\n" + "\n".join(report["qc"])
               + "\n\nCOST: " + ", ".join(f"{k} ${v}" for k, v in costs.items())
               + (("\n\nPROBLEMS:\n" + "\n".join(report["notes"])) if report["notes"] else "")
               + f"\n\nDESCRIPTION:\n{report['description']}\n\nTAGS: {', '.join(report['tags'])}")
    for part in _chunks(summary):
        c.call("sendMessage", chat_id=chat, text=part)
    prev = out / "long_preview.mp4"
    R.ff("-i", str(out / report["long"]), "-vf", "scale=1280:-2", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "30", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(prev))
    for p, cap in [(prev, "Long video (preview, lower quality; full quality is on the server)")] + \
            [(out / s["file"], f"Short: {s['title']}") for s in report["shorts"]]:
        with open(p, "rb") as fh:
            c.call("sendVideo", files={"video": fh}, chat_id=chat, caption=cap[:1000], supports_streaming=True)
    for k, th in enumerate(report["thumbnails"], 1):
        with open(out / th, "rb") as fh:
            c.call("sendPhoto", files={"photo": fh}, chat_id=chat,
                   caption=f"Thumbnail {k}: {report['thumbnail_concepts'][k - 1]['concept'][:300]}")
    with open(out / report["captions"], "rb") as fh:
        c.call("sendDocument", files={"document": fh}, chat_id=chat, caption="English captions for YouTube (.srt)")
