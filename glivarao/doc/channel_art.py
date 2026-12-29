"""Channel banner (2560x1440, text inside YouTube's 1546x423 safe area) and avatar for GLIVARAO Stories.

Our own character, not a copy of any other channel: a small person in an oversized mustard-yellow hoodie with
big expressive eyes, drawn in a warm hand-drawn style. Art from the budget-capped Gemini image client; the words
are drawn by our code. Nothing is uploaded: the files go to Telegram for the owner.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import short

BW, BH = 2560, 1440
SAFE = (507, 508, 2053, 931)          # x0, y0, x1, y1 of the area visible on every device
ACCENT = (242, 169, 59)

CHARACTER = (
    "Original character for GLIVARAO Stories: a small young person in an oversized mustard-yellow hoodie with the "
    "hood up, dark jeans, white sneakers; a soft round face with big expressive dark eyes, simple thick eyebrows, a "
    "small nose and a tiny mouth; no hair visible. Warm hand-drawn 2D animation style with clean confident lines, "
    "soft cel shading and gentle film grain. Palette: deep night blue and slate with warm lamp-orange light. "
    "Not a bald white round-headed figure, no logos, no text, no real people. ")

BANNER = (CHARACTER +
          "Wide cinematic scene at dawn: a long winding road climbs a quiet hill toward a single warm light at the "
          "top; city lights fade in the valley behind. The character stands small on the RIGHT third of the frame, "
          "at mid-height, looking up the road, hands in hoodie pocket. The LEFT and CENTER of the frame are calm sky "
          "and soft hills with nothing important in them (space for a title). Wide 16:9, no words anywhere.")

AVATAR = (CHARACTER +
          "Close-up portrait for a YouTube channel icon: the character's face and shoulders centered, looking "
          "slightly up with a quiet determined expression, hood framing the face, warm rim light, plain deep-blue "
          "background. Simple and readable at very small size. No words.")


def _banner(art: Image.Image) -> Image.Image:
    img = art.convert("RGB").resize((BW, BH), Image.LANCZOS)
    x0, y0, x1, y1 = SAFE
    shade = Image.new("L", (BW, BH), 0)
    ImageDraw.Draw(shade).rectangle([x0 - 80, y0 - 40, x0 + 980, y1 + 40], fill=150)
    shade = shade.filter(ImageFilter.GaussianBlur(90))
    img = Image.composite(Image.new("RGB", (BW, BH), (8, 12, 24)), img, shade)
    d = ImageDraw.Draw(img)
    f1 = short.font("InterDisplay-Black.otf", 120)
    f2 = short.font("InterDisplay-Black.otf", 64)
    f3 = short.font("InterDisplay-Black.otf", 40)
    d.text((x0 + 30, y0 + 60), "GLIVARAO", font=f2, fill=ACCENT)
    d.text((x0 + 24, y0 + 130), "STORIES", font=f1, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
    d.text((x0 + 30, y0 + 285), "Short animated films about getting back up.", font=f3, fill=(235, 235, 240))
    d.text((x0 + 30, y0 + 340), "Your second wind starts here.", font=f3, fill=ACCENT)
    return img


def make(settings) -> list[Path]:
    from ..art.gemini_image import GeminiImage
    gi = GeminiImage(dataclasses.replace(settings, allow_paid_apis=True))
    out = Path(settings.output_dir) / "doc" / "stories" / "channel"
    out.mkdir(parents=True, exist_ok=True)
    banner = out / "banner_2560x1440.jpg"
    _banner(gi.generate(BANNER, size="2K", aspect="16:9")).save(banner, "JPEG", quality=92)
    avatar = out / "avatar_800.png"
    gi.generate(AVATAR, size="1K", aspect="1:1").resize((800, 800), Image.LANCZOS).save(avatar, "PNG")
    return [banner, avatar]


def send(settings, path: Path, caption: str, client=None) -> None:
    from ..publish.telegram import _client
    c = _client(settings, client)
    with open(path, "rb") as fh:
        c.call("sendDocument", files={"document": (path.name, fh)}, chat_id=settings.telegram_approver_chat_id,
               caption=caption)
