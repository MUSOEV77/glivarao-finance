"""Long-video thumbnails in the channel's AI house style: one 16:9 cartoon scene + 2 lines of big words.

Story field: "thumb": {"prompt": "<scene>", "text": ["LINE ONE", "LINE TWO"]}
The art comes from the same budget-capped Gemini image client as the Shorts (DOC_ART=true); the words are drawn
by our code so they are always spelled right. Nothing is uploaded: the file goes to Telegram for the owner.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from PIL import Image, ImageDraw

from . import short

TW, TH = 1280, 720


def compose(art: Image.Image, lines: list[str], accent: tuple) -> Image.Image:
    img = art.convert("RGB").resize((TW, TH), Image.LANCZOS)
    shade = Image.new("L", (TW, TH), 0)                         # darken the left side under the words
    d = ImageDraw.Draw(shade)
    for x in range(TW):
        d.line([(x, 0), (x, TH)], fill=int(190 * max(0.0, 1 - x / (TW * 0.62))))
    img = Image.composite(Image.new("RGB", (TW, TH), (0, 0, 0)), img, shade)
    d = ImageDraw.Draw(img)
    y = 90
    for i, line in enumerate(lines[:2]):
        up = line.upper(); size = 150
        f = short.font("InterDisplay-Black.otf", size)
        while d.textlength(up, font=f) > TW * 0.58 and size > 60:
            size -= 6; f = short.font("InterDisplay-Black.otf", size)
        w = d.textlength(up, font=f); h = size
        if i == 1:                                              # second line on an accent block
            d.rectangle([48, y - 8, 48 + w + 44, y + h + 18], fill=accent)
            d.text((70, y), up, font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
        else:
            d.text((70, y), up, font=f, fill=(255, 255, 255), stroke_width=7, stroke_fill=(0, 0, 0))
        y += h + 46
    return img


def make(settings, name: str, variants: bool = False) -> list[Path]:
    """One thumbnail (story['thumb']); with variants=True also the 'thumb_variants' (up to 3, for Test & Compare)."""
    story = short.load_story(name)
    th = story.get("thumb")
    if not th:
        print(f"{name}: no 'thumb' field, skipped"); return []
    from ..art.gemini_image import GeminiImage
    gi = GeminiImage(dataclasses.replace(settings, allow_paid_apis=True))
    ch = story["channel"]
    out = Path(settings.output_dir) / "doc" / ch / story["slug"]
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, t in enumerate([th] + (list(story.get("thumb_variants", []))[:2] if variants else []), 1):
        prompt = (((short.ART_STYLE.get(f"{ch}_{story['style']}") if story.get("style") else None) or short.ART_STYLE.get(ch, short.ART_STYLE["boardroom"])) + short.wardrobe(ch, story["slug"], story.get("wardrobe")) +
                  short.ART_RULES + t["prompt"] +
                  " Composition for a YouTube thumbnail: the main subject large on the RIGHT half, the left half "
                  "calm and darker with nothing important in it.")
        art = gi.generate(prompt, size=settings.image_thumb_size, aspect="16:9")
        path = out / f"thumbnail_{i}.jpg"
        compose(art, t["text"], short.CHANNELS[ch]["accent"]).save(path, "JPEG", quality=92)
        paths.append(path)
    return paths


def send(settings, path: Path, title: str, client=None) -> None:
    from ..publish.telegram import _client
    c = _client(settings, client)
    with open(path, "rb") as fh:
        c.call("sendDocument", files={"document": (path.name, fh)}, chat_id=settings.telegram_approver_chat_id,
               caption=f"🖼 New thumbnail: {title}\nYouTube Studio → video → Thumbnail → Upload file.")
