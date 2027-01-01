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
    import glob, os
    for name in sorted(os.path.basename(p)[:-5] for p in glob.glob("glivarao/doc/stories/*_short.json")):
        st = load_story(name)
        assert st["channel"] in CHANNELS and st["sources"]
        if st.get("format") == "ranking":                                   # drawn bar ranking: items, no script
            assert len(st["items"]) >= 5 and all(i["name"] and i["code"] and i["value"] > 0 for i in st["items"])
            continue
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
    for name in ("kodak_long", "bank_call_long", "voice_clone_long", "blockbuster_long", "nokia_long", "tech_support_long", "wework_long", "yahoo_long", "pig_butchering_long"):
        st = load_story(name)
        assert st["format"] == "long" and st["sources"]
        words = sum(len(s["say"].split()) for s in st["scenes"])
        assert 850 <= words <= 1900                                   # about 6-14 minutes spoken
        ch = chapters(st, narrate(st, None, True))
        assert len(ch) >= 3 and ch[0].startswith("0:00 ")


def test_must_words_reject_loose_matches(monkeypatch, tmp_path):
    from glivarao.doc import commons
    hits = [{"title": "File:Trinity Square car park demolition.JPG", "url": "u1", "license": "PD", "credit": "c", "w": 2000, "h": 1500}]
    monkeypatch.setattr(commons, "search", lambda q, http=None, limit=25: hits)
    assert commons.fetch(["Kodak Park demolition"], tmp_path, must=["kodak"]) is None


def test_music_upload_saved_to_channel_library(tmp_path):
    from types import SimpleNamespace
    from glivarao.studio.bot import _music_upload

    sent = []

    class C:
        def call(self, method, **kw):
            sent.append((method, kw))
            return {"file_path": "x/y.mp3"} if method == "getFile" else {}

        def download(self, path, dst):
            dst.write_bytes(b"ID3")

    s = SimpleNamespace(telegram_approver_chat_id=1, db_path=str(tmp_path / "data" / "glivarao.db"))
    msg = {"message_id": 5, "audio": {"file_id": "f", "file_name": "Dark Cinematic.mp3"}, "caption": "shield"}
    assert _music_upload(msg, "shield", s, C()) == "music_saved"
    assert (tmp_path / "data" / "music" / "shield" / "Dark Cinematic.mp3").exists()
    assert _music_upload({"audio": {"file_id": "f"}}, "", s, C()) is None          # no caption: not music


def test_audio_must_be_public_domain(monkeypatch, tmp_path):
    from glivarao.doc import commons

    class R:
        def __init__(self, pages): self.pages = pages
        def raise_for_status(self): pass
        def json(self): return {"query": {"pages": self.pages}}

    def page(lic, title="File:Gymnopedie No 1.ogg"):
        return {"1": {"index": 1, "title": title, "imageinfo": [{"url": "https://x/a.ogg", "mime": "application/ogg",
                "duration": 200, "extmetadata": {"LicenseShortName": {"value": lic}}}]}}

    class S:
        def __init__(self, lic): self.lic = lic
        def get(self, url, **kw): return R(page(self.lic)) if "api.php" in url else type("D", (), {"content": b"x", "raise_for_status": lambda s: None})()
    assert commons.fetch_audio("Satie", ["gymnop"], tmp_path, session=S("CC BY-SA 4.0")) is None
    assert commons.fetch_audio("Satie", ["gymnop"], tmp_path, session=S("Public domain"))["license"] == "Public domain"


def test_no_photos_of_people():
    assert not usable(_info("Public domain"), "File:Steve Jobs and Macintosh computer, January 1984.jpg")[0]
    assert not usable(_info("CC BY 4.0"), "File:Bill Gates speaking at an event.jpg")[0]
    assert usable(_info("CC BY-SA 4.0"), "File:Macintosh 128k transparency.png".replace(".png", ".jpg"))[0]
    assert usable(_info("CC BY-SA 3.0"), "File:Kodak Tower Morrie Silver Way.JPG")[0]


def test_loop_shorts_are_about_15_seconds():
    """Loop Shorts (15-20 s) stay at 40 spoken words or fewer and carry an on-screen hook."""
    import json
    from pathlib import Path
    for p in Path("glivarao/doc/stories").glob("*_short.json"):
        d = json.loads(p.read_text())
        if d.get("loop"):
            assert sum(len(s["say"].split()) for s in d["scenes"]) <= 40, p.name
            assert len(d.get("hook", [])) == 2, p.name


def test_voice_directions_fit_the_tts_limit():
    """Gemini TTS rejects a direction over 10 words; every channel's long and short direction must fit."""
    from glivarao.doc.short import CHANNELS
    for ch in CHANNELS.values():
        for key in ("direction", "short_direction"):
            if key in ch:
                assert len(ch[key].split()) <= 10, (key, ch[key])


def test_art_scenes_use_ai_image_or_fall_back(tmp_path):
    from PIL import Image
    from glivarao.doc import short
    img = tmp_path / "a.png"; Image.new("RGB", (90, 160)).save(img)
    mk = lambda: [short.Scene(say="One two three four five.", visual={"type": "art", "prompt": "x"})]
    sc = mk(); short.attach_images(sc, tmp_path, False, art=lambda p: str(img))
    assert sc[0].image["ai"] and sc[0].visual["type"] == "art"
    sc = mk(); short.attach_images(sc, tmp_path, False, art=None)
    assert sc[0].visual["type"] == "rule"


def test_new_format_shorts_pass_the_viral_check():
    import json
    from glivarao.doc import short, viral
    for p in sorted(short.STORIES.glob("*.json")):
        d = json.loads(p.read_text())
        if d.get("hook_mode") == "top":
            score, probs = viral.check(d)
            assert score >= 85, (p.name, probs)
