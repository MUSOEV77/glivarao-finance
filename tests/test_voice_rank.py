from glivarao.studio import voice_rank as vr


def test_wer_and_names():
    ref = vr.CHANNELS["rise"]["text"]
    assert vr.word_error_rate(ref, ref) == 0.0
    assert vr.missed_names(ref, ref) == []
    bad = ref.replace("Kodak", "co-dack")
    assert "Kodak" in vr.missed_names(ref, bad)
    assert vr.word_error_rate(ref, bad) > 0


def test_rank_prefers_clear_voice():
    rows = [{"voice": "A", "path": "a", "wer": 0.10, "missed": [], "wpm": 160},
            {"voice": "B", "path": "b", "wer": 0.02, "missed": [], "wpm": 160},
            {"voice": "C", "path": "c", "wer": 0.0, "missed": ["Kodak"], "wpm": 160},
            {"voice": "D", "error": "x"}]
    assert [r["voice"] for r in vr.rank(rows)] == ["B", "A", "C", "D"]


def test_directions_are_short():
    from glivarao.tts.gemini_tts import tts_prompt
    for cfg in vr.CHANNELS.values():
        tts_prompt("x", cfg["direction"])
