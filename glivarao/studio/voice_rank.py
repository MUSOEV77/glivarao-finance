"""Voice ranking for the two new channels (Rise & Ruin, Scam Signal): no human ear needed.

Each candidate Gemini voice reads the same channel sample. Every sample is transcribed again (local faster-whisper
if installed, else Gemini) and compared with the script: the voice whose words, numbers and names come back most
exactly is the clearest. Ties go to the pace closest to the target. Results and the audio go to Telegram, ranked.
Nothing is locked: the finance channel voice is untouched.

    python -m glivarao voice-rank                 # both channels
    python -m glivarao voice-rank --channel rise   # one channel
Cost: about 8 samples x 30 s of audio plus 8 short transcriptions, a few cents in total.
"""
from __future__ import annotations

import base64
import difflib
import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

CHANNELS = {
    "rise": {
        "name": "Rise & Ruin",
        "direction": "Say like a gripping, serious documentary narrator",
        "voices": ["Algenib", "Charon", "Rasalgethi", "Gacrux"],
        "text": ("In 1975, a young engineer at Kodak built the first digital camera. It weighed eight pounds and "
                 "took twenty-three seconds to save one picture. His bosses looked at it and saw a threat. Kodak "
                 "earned billions selling film, so they buried the idea. Thirty-seven years later, in 2012, Kodak "
                 "filed for bankruptcy, killed by the very invention it had created."),
    },
    "scam": {
        "name": "Scam Signal",
        "direction": "Say like a calm, trustworthy security expert",
        "voices": ["Sadaltager", "Charon", "Iapetus", "Schedar"],
        "text": ("Your phone buzzes. A text says you owe four dollars and fifteen cents in unpaid tolls, and the "
                 "fee doubles tomorrow. It looks official. It is not. The FTC says toll texts are one of the "
                 "fastest-growing scams in America. Here is the rule: never pay from a link in a text. Go to the "
                 "official website yourself, or call the number on your bill."),
    },
}
TARGET_WPM = (150, 175)


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower().replace("-", " "))


def word_error_rate(ref: str, hyp: str) -> float:
    """Share of script words that did not come back in the transcript (0.0 = perfect)."""
    a, b = _words(ref), _words(hyp)
    if not a:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    matched = sum(m.size for m in sm.get_matching_blocks())
    return round(1 - matched / len(a), 4)


def missed_names(ref: str, hyp: str) -> list[str]:
    """Capitalised names / acronyms (Kodak, FTC) that the transcript lost."""
    got = set(_words(hyp))
    names = {w for w in re.findall(r"\b[A-Z][A-Za-z]+\b", ref)} - {"In", "His", "It", "Your", "A", "The", "Here",
                                                                  "Go", "Thirty", "Kodak's"}
    return sorted(n for n in names if n.lower() not in got)


def rank(results: list[dict]) -> list[dict]:
    def key(r):
        wpm = r.get("wpm", 0)
        lo, hi = TARGET_WPM
        pace_off = 0 if lo <= wpm <= hi else min(abs(wpm - lo), abs(wpm - hi))
        return (len(r.get("missed", [])), r.get("wer", 1.0), pace_off)

    ok = sorted([r for r in results if "path" in r], key=key)
    return ok + [r for r in results if "path" not in r]


def _transcribe(path: Path, settings, session=None) -> str | None:
    from .transcribe import _local

    try:
        t = _local(path)
        if t:
            return t
    except Exception as exc:  # noqa: BLE001
        log.warning("local transcription failed: %s", exc)
    if not settings.gemini_api_key:
        return None
    import requests

    from .transcribe import GEMINI_URL

    body = {"contents": [{"parts": [
        {"text": "Transcribe this audio exactly, word for word, in English. Return only the transcript."},
        {"inline_data": {"mime_type": "audio/mpeg", "data": base64.b64encode(path.read_bytes()).decode()}}]}]}
    model = getattr(settings, "gemini_transcribe_model", "gemini-3.5-flash")
    try:
        r = (session or requests).post(GEMINI_URL.format(model=model),
                                       headers={"x-goog-api-key": settings.gemini_api_key}, json=body, timeout=120)
        if r.status_code != 200:
            log.warning("transcription HTTP %s", r.status_code)
            return None
        return " ".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip() or None
    except Exception as exc:  # noqa: BLE001  (requests errors never contain the key header)
        log.warning("transcription failed: %s", type(exc).__name__)
        return None


def run(settings, out_dir: Path, channels: list[str], session=None) -> dict:
    from .voice_audition import _mp3
    from ..tts.gemini_tts import KOKORO_SR, GeminiTTSNarrator, SpendLedger, words_per_minute
    from ..tts.voice_lock import VoiceUnavailable

    report = {}
    for ch in channels:
        cfg = CHANNELS[ch]
        d = out_dir / ch
        d.mkdir(parents=True, exist_ok=True)
        results = []
        for voice in cfg["voices"]:
            n = GeminiTTSNarrator(settings.gemini_api_key, model=settings.gemini_tts_model, voice=voice,
                                  direction=cfg["direction"], price_per_m_audio=settings.gemini_tts_price,
                                  tokens_per_sec=settings.gemini_tts_tokens_per_sec,
                                  monthly_budget_usd=settings.tts_monthly_budget_usd,
                                  cache_dir=Path(settings.tts_cache_dir),
                                  ledger=SpendLedger(Path(settings.tts_spend_ledger_path)), session=session,
                                  retries=settings.gemini_tts_retries, backoff_sec=settings.gemini_tts_backoff_sec)
            try:
                audio = n._scene_audio(n._prep(cfg["text"]))
            except VoiceUnavailable as exc:
                results.append({"voice": voice, "error": str(exc)[:200]})
                continue
            path = _mp3(audio * (0.89 / (float(abs(audio).max()) or 1.0)), KOKORO_SR, d / f"{voice}.mp3")
            heard = _transcribe(path, settings, session) or ""
            results.append({"voice": voice, "path": str(path), "wpm": round(words_per_minute(cfg["text"], audio)),
                            "seconds": round(len(audio) / KOKORO_SR, 1), "wer": word_error_rate(cfg["text"], heard),
                            "missed": missed_names(cfg["text"], heard), "transcript": heard})
        report[ch] = rank(results)
    (out_dir / "result.json").write_text(json.dumps(report, indent=2))
    return report


def send(settings, report: dict, client=None) -> None:
    from ..publish.telegram import _client

    c = _client(settings, client)
    chat = settings.telegram_approver_chat_id
    for ch, rows in report.items():
        ok = [r for r in rows if "path" in r]
        lines = [f"🎙 {CHANNELS[ch]['name']}: voices ranked by clarity (the transcript is compared with the script)"]
        for k, r in enumerate(ok, 1):
            lines.append(f"{k}. {r['voice']}: {100 - r['wer'] * 100:.0f}% words exact, {r['wpm']} wpm"
                         + (f", missed: {', '.join(r['missed'])}" if r["missed"] else ""))
        lines += [f"⚠️ {r['voice']} failed: {r['error']}" for r in rows if "error" in r]
        if ok:
            lines.append(f"✅ Winner: {ok[0]['voice']}")
        c.call("sendMessage", chat_id=chat, text="\n".join(lines))
        for k, r in enumerate(ok, 1):
            with open(r["path"], "rb") as fh:
                c.call("sendAudio", files={"audio": (f"{ch}_{k}_{r['voice']}.mp3", fh)}, chat_id=chat,
                       title=f"{CHANNELS[ch]['name']} #{k} {r['voice']}", performer="GLIVARAO voice rank")


__all__ = ["run", "send", "rank", "word_error_rate", "missed_names", "CHANNELS"]
