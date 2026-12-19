from glivarao.doc.commons import usable
from glivarao.doc.short import chunks, load_story, CHANNELS


def _info(lic, restr="", mime="image/jpeg", w=2000, h=1500):
    return {"extmetadata": {"LicenseShortName": {"value": lic}, "Restrictions": {"value": restr}},
            "mime": mime, "width": w, "height": h}


def test_license_filter():
    assert usable(_info("CC BY-SA 4.0"), "File:Kodak Tower.jpg")[0]
    assert usable(_info("Public domain"), "File:Film.jpg")[0]
    assert not usable(_info("CC BY-NC 2.0"), "File:x.jpg")[0]
    assert not usable(_info("CC BY 4.0", "personality"), "File:x.jpg")[0]
    assert not usable(_info("CC BY 4.0"), "File:Portrait of someone.jpg")[0]
    assert not usable(_info("CC BY 4.0", w=500), "File:x.jpg")[0]


def test_chunks_cover_the_sentence_in_order():
    out = chunks("Revenue fell from sixteen billion dollars to six.", 1.0, 4.0)
    assert " ".join(g for g, _, _ in out) == "Revenue fell from sixteen billion dollars to six."
    assert abs(out[0][1] - 1.0) < 1e-9 and abs(out[-1][2] - 4.0) < 1e-9
    assert all(len(g.split()) <= 3 for g, _, _ in out)


def test_stories_are_valid():
    for name in ("kodak_short", "bank_call_short", "blockbuster_short", "nokia_short", "voice_clone_short", "toll_text_short"):
        st = load_story(name)
        assert st["channel"] in CHANNELS and st["sources"]
        assert all(s["say"] and s["visual"]["type"] for s in st["scenes"])
        assert sum(len(s["say"].split()) for s in st["scenes"]) <= 50       # 15-20 s Shorts


def test_styles_differ_between_videos_and_stay_fixed_per_video(tmp_path):
    from glivarao.doc.style import pick, OPTIONS
    p = tmp_path / "styles.json"
    styles = [pick("boardroom", f"v{i}", p) for i in range(6)]
    for a, b in zip(styles, styles[1:]):
        assert sum(a[k] != b[k] for k in OPTIONS) >= len(OPTIONS) // 2      # neighbours look clearly different
    assert pick("boardroom", "v2", p) == styles[2]                           # re-render keeps its look


def test_long_stories_have_chapters_and_length():
    from glivarao.doc.short import narrate, chapters
    for name in ("kodak_long", "bank_call_long"):
        st = load_story(name)
        assert st["format"] == "long" and st["sources"]
        words = sum(len(s["say"].split()) for s in st["scenes"])
        assert 950 <= words <= 1900                                   # about 8-14 minutes spoken
        ch = chapters(st, narrate(st, None, True))
        assert len(ch) >= 3 and ch[0].startswith("0:00 ")


def test_must_words_reject_loose_matches(monkeypatch, tmp_path):
    from glivarao.doc import commons
    hits = [{"title": "File:Trinity Square car park demolition.JPG", "url": "u1", "license": "PD", "credit": "c", "w": 2000, "h": 1500}]
    monkeypatch.setattr(commons, "search", lambda q, http=None, limit=25: hits)
    assert commons.fetch(["Kodak Park demolition"], tmp_path, must=["kodak"]) is None
