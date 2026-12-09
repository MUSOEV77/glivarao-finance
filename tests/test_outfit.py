"""Max's outfit changes per video (sweater color), same in thumbnail, cover and scenes; default green untouched."""
from PIL import Image

from glivarao.art import outfit


def test_outfit_is_fixed_per_video_and_varies_across_videos():
    ids = [f"20261206-short-{i:06x}" for i in range(40)]
    assert len({outfit.for_job(j) for j in ids}) >= 5
    assert outfit.for_job(ids[0]) == outfit.for_job(ids[0])


def test_recolor_turns_the_green_sweater_into_the_outfit_color():
    img = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    for x in range(10):
        img.putpixel((x, 5), (31, 138, 76, 255))       # sweater
        img.putpixel((x, 2), (240, 220, 200, 255))     # skin
    navy = outfit.recolor(img, 1)
    r, g, b, a = navy.getpixel((3, 5))
    assert b > g and b > r                             # navy now
    assert navy.getpixel((3, 2)) == (240, 220, 200, 255)
    assert outfit.recolor(img, 0) is img


def test_scene_prompt_names_the_outfit_only_when_not_green():
    outfit._STATE["i"] = 0
    assert outfit.prompt_note() == ""
    outfit._STATE["i"] = 2
    assert "burgundy red" in outfit.prompt_note()
    outfit._STATE["i"] = 0


def test_shorts_without_a_keyword_dont_all_get_the_same_street():
    from glivarao.art import scene_library as L

    picks = {L.place_for("Now wait ten years and see.", seed=s) for s in range(12)}
    assert len(picks) >= 6
    assert L.place_for("your card interest", seed=5) == "kitchen_bills"


def test_library_variant_files_differ_and_fall_back_to_the_base(tmp_path):
    from types import SimpleNamespace

    from glivarao.art import scene_library as L

    st = SimpleNamespace(doodle_library_dir=str(tmp_path))
    assert L.path_for(st, "grocery", True, 1) != L.path_for(st, "grocery", True, 0)
    L.path_for(st, "grocery", True).write_bytes(b"x")
    assert L.background(st, "grocery", True, None, variant=2) == L.path_for(st, "grocery", True)


def test_short_frame_one_is_a_moving_scene_with_big_hook_words_not_the_flat_card(tmp_path):
    from types import SimpleNamespace as N

    from PIL import Image

    from glivarao.render.doodle import DoodleFrames

    Image.new("RGB", (1080, 1920), (30, 120, 200)).save(tmp_path / "bg.png")
    sc = N(heading="x", narration="x", chart=N(kind="none"), key_points=[], max_pose_path=None,
           cover={"text": "Raise Lowers Pay?", "number": "", "palette": "green", "layout": "text_top"},
           bg_path=str(tmp_path / "bg.png"))
    fr = DoodleFrames(N(scenes=[sc]), 0, [(0.0, 2.0, "Can a raise lower your paycheck?")], 96)
    img = fr.frame(5, True)
    r, g, b = img.getpixel((540, 1500))[:3]          # the scene picture (brightened), not the flat cover card
    assert b > 200 and b > g > r
    assert img.getpixel((60, 330))[0] < 40                      # dark hook band in the upper third
