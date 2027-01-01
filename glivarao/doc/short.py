"""Documentary-style vertical Shorts for GLIVARAO Boardroom and GLIVARAO Shield.

The look of the big faceless channels: real archive photos with slow camera moves, colour grade, film grain and
vignette; newspaper-style headline cards; animated numbers and charts; realistic phone screens for scams; bold
word-group captions; a narrator voice (Gemini TTS: Charon for Boardroom, Sadaltager for Shield); an original
ambient bed. Images come from Wikimedia Commons (free licenses only, credits kept). Nothing is uploaded.

    python -m glivarao doc-short --story kodak_short          # render + send to Telegram for review
    python -m glivarao doc-short --story kodak_short --dry-voice --no-telegram   # silent timing test
"""
from __future__ import annotations

import logging
import hashlib
import json
import math
import random
import re
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .style import OPTIONS, PAPER, TEMP

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "assets" / "fonts"
STORIES = Path(__file__).with_name("stories")
W, H, FPS = 1080, 1920, 30
SR = 24_000

# Layouts for the two canvases. Painters read L[...] so the same scenes render as a vertical Short or a 16:9 long.
LAYOUTS = {
    "short": {"W": 1080, "H": 1920, "captions": True, "brand_y": 120, "brand_size": 40, "brand_x": 70,
              "photo_chip_y": 300, "head_y": 560, "head_scale": 1.0,
              "stat_kick_y": 520, "stat_y": 860, "stat_small_y": 1040, "stat_big": 210, "stat_small": 66,
              "left_x": 80, "left_top": 560, "left_bottom": 1100, "left_kick_y": 600, "left_num_y": 760, "left_small_y": 930,
              "chart": (110, 970, 1180, 560), "chart_chip_y": 400, "chart_val_y": 1330,
              "phone_scale": 0.78, "phone_y": 215, "end_y": (820, 950, 1080), "glow": (30, 120, 240, 340)},
    "long": {"W": 1920, "H": 1080, "captions": False, "brand_y": 46, "brand_size": 30, "brand_x": 60,
             "photo_chip_y": 640, "head_y": 120, "head_scale": 1.0,   # big word at ~810 px: inside the 1080 frame
             "stat_kick_y": 290, "stat_y": 520, "stat_small_y": 700, "stat_big": 230, "stat_small": 66,
             "left_x": 300, "left_top": 300, "left_bottom": 780, "left_kick_y": 330, "left_num_y": 500, "left_small_y": 640,
             "chart": (300, 1620, 840, 260), "chart_chip_y": 130, "chart_val_y": 990,
             "phone_scale": 0.6, "phone_y": 70, "end_y": (420, 550, 690), "glow": (90, 40, 390, 230)},
}
L = dict(LAYOUTS["short"])
SETTINGS = None          # set by build(): lets render() find the owner's music library
OFFLINE = False
MUSIC_USED: dict[str, str] = {}


def use_canvas(kind: str) -> None:
    """Switch every painter to the vertical Short or the 16:9 long layout."""
    global W, H
    L.clear(); L.update(LAYOUTS[kind])
    W, H = L["W"], L["H"]

CHANNELS = {
    "boardroom": {"name": "GLIVARAO", "sub": "BOARDROOM", "voice": "Charon",
                  "direction": "Say like a gripping, serious documentary narrator",
                  "short_direction": "Say confidently and briskly, like a top business YouTuber",
                  "accent": (205, 44, 54), "bg": (10, 14, 24), "tint": (1.04, 1.0, 0.92), "sat": 0.72},
    "shield": {"name": "GLIVARAO", "sub": "SHIELD", "voice": "Sadaltager",
               "direction": "Say like a calm, trustworthy security expert",
               "accent": (255, 196, 0), "bg": (14, 14, 17), "tint": (0.96, 1.0, 1.06), "sat": 0.8},
    "money": {"name": "GLIVARAO", "sub": "MONEY", "voice": "Sadaltager",
              "direction": "Say like a warm, confident personal finance expert",
              "short_direction": "Say warmly and briskly, like a confident finance YouTuber",
              "accent": (46, 204, 128), "bg": (10, 18, 15), "tint": (0.98, 1.03, 0.98), "sat": 0.8},
    "stories": {"name": "GLIVARAO", "sub": "STORIES", "voice": "Enceladus",
                "direction": "Say like a quiet, intimate storyteller, warm and emotional",
                "short_direction": "Say like an intimate storyteller, warm and clear",
                "wpm": 150, "gap": (0.18, 0.4),
                "accent": (242, 169, 59), "bg": (10, 14, 26), "tint": (1.02, 1.0, 0.96), "sat": 0.9},
}
# Each video's own colour world (background + accent), so a channel page is not a wall of the same navy and red.
# The GLIVARAO name bar keeps the channel colour.
PALETTES = {
    "boardroom": [((10, 14, 24), (205, 44, 54)), ((8, 22, 18), (226, 178, 60)), ((20, 18, 16), (240, 124, 44)),
                  ((8, 16, 36), (70, 180, 235)), ((24, 10, 14), (236, 228, 214))],
    "shield": [((14, 14, 17), (255, 196, 0)), ((10, 14, 26), (255, 196, 0)), ((16, 10, 10), (238, 62, 52)),
               ((8, 18, 14), (70, 220, 130)), ((8, 14, 22), (60, 200, 235))],
    "money": [((10, 18, 15), (46, 204, 128)), ((12, 14, 24), (46, 204, 128)), ((8, 20, 14), (120, 230, 90)),
              ((10, 16, 20), (60, 220, 150)), ((14, 16, 12), (46, 204, 128))],      # always money-green
    "stories": [((10, 14, 26), (242, 169, 59))] * 5,                                  # always night blue + mustard
}
WHITE = (242, 242, 238)
RED = (228, 48, 56)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


# ---------------------------------------------------------------------------------------------- timing / captions
@dataclass
class Scene:
    say: str
    visual: dict
    audio: np.ndarray = field(default_factory=lambda: np.zeros(1, np.float32))
    spans: list = field(default_factory=list)          # [(sentence, start, end)] seconds within the scene
    image: dict | None = None

    @property
    def dur(self) -> float:
        return max(1.6, len(self.audio) / SR)


def chunks(sentence: str, start: float, end: float, max_words: int = 3) -> list[tuple[str, float, float]]:
    """Split a sentence into 1-3 word caption groups, timed by character length inside the sentence span."""
    words = sentence.split()
    groups, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.,:;!?]$", w):
            groups.append(" ".join(cur)); cur = []
    if cur:
        groups.append(" ".join(cur))
    total = sum(len(g) + 1 for g in groups) or 1
    out, t = [], start
    for g in groups:
        d = (end - start) * (len(g) + 1) / total
        out.append((g, t, t + d)); t += d
    return out


def dry_narration(text: str) -> tuple[np.ndarray, list]:
    """Silent stand-in with realistic timing (2.6 words/s) for render tests without a voice."""
    from ..tts.kokoro import split_sentences
    sents = split_sentences(text)
    spans, t = [], 0.15
    for s in sents:
        d = len(s.split()) / 2.6 + 0.25
        spans.append((s, t, t + d)); t += d
    return np.zeros(int((t + 0.35) * SR), np.float32), spans


# ---------------------------------------------------------------------------------------------- look: shared layers
class Look:
    def __init__(self, ch: dict, st: dict | None = None, seed: int = 7):
        self.ch = ch
        self.st = st = st or {k: v[0] for k, v in OPTIONS.items()}
        rng = np.random.default_rng(seed)
        amp = min(float(st["grain"]), 4.5) * (0.0 if not L["captions"] else 1.0)   # no grain in longs: keeps files small
        self.grain = [rng.normal(0, amp, (H // 2, W // 2, 1)).astype(np.float32) for _ in range(6)]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
        self.vignette = np.clip(1.08 - st["vignette"] * r ** 2, 0.36, 1.0)[..., None].astype(np.float32)
        self.f_cap = font("InterDisplay-Black.otf", 84)
        self.f_chip = font("Inter-Bold.otf", 34)
        self._caps: dict[str, Image.Image] = {}
        self.brand = self._brand()

    def follow_tag(self) -> Image.Image:
        if not hasattr(self, "_follow"):
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            f = font("Inter-ExtraBold.otf", 38); t = "FOLLOW FOR MORE"
            tw = d.textlength(t, font=f)
            acc = self.ch["accent"]; fg = (14, 14, 17) if sum(acc) > 500 else WHITE
            d.rounded_rectangle([W / 2 - tw / 2 - 30, 1760, W / 2 + tw / 2 + 30, 1830], radius=35, fill=(*acc, 240))
            d.text((W / 2, 1795), t, font=f, fill=fg, anchor="mm")
            self._follow = lay
        return self._follow

    def hook(self, lines: list[str], top: bool = False, upto: int = 2) -> Image.Image:
        """Big opening text for the first ~2 s of a Short: says in one glance why to stay (sound-off viewers too).
        `upto`=1 draws only the first line (the second slams in a beat later)."""
        if not hasattr(self, "_hooks"):
            self._hooks = {}
        if upto not in self._hooks:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            acc = self.ch["accent"]; dark = sum(acc) > 500
            fit = []
            for line in lines[:2]:
                up = line.upper(); f = font("InterDisplay-Black.otf", 112 if top else 132)
                while d.textlength(up, font=f) > W - 230:
                    f = font("InterDisplay-Black.otf", f.size - 4)
                fit.append((up, f))
            y = H - 370 if top else int(H * 0.34)            # top mode: under the phone, where captions sit later
            for i, (up, f) in enumerate(fit):
                tw = d.textlength(up, font=f); hh = f.size
                if i >= upto:
                    break
                if i == 1:
                    d.rounded_rectangle([W / 2 - tw / 2 - 34, y - hh * 0.62, W / 2 + tw / 2 + 34, y + hh * 0.62],
                                        radius=18, fill=(*acc, 250))
                    d.text((W / 2, y), up, font=f, fill=(14, 14, 17) if dark else WHITE, anchor="mm")
                else:
                    d.text((W / 2, y), up, font=f, fill=WHITE, anchor="mm", stroke_width=10, stroke_fill=(0, 0, 0))
                if i + 1 < len(fit):
                    y += int(hh * 0.62 + fit[i + 1][1].size * 0.62 + 34)
            self._hooks[upto] = lay
        return self._hooks[upto]

    def _brand(self) -> Image.Image:
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        f1, f2 = font("InterDisplay-Black.otf", L["brand_size"]), font("Inter-Bold.otf", L["brand_size"])
        w1 = d.textlength(self.ch["name"] + " ", font=f1); w2 = d.textlength(self.ch["sub"], font=f2)
        x = W / 2 - (w1 + w2) / 2 if (self.st["brand"] == "center" and L["captions"]) else L["brand_x"]
        by = L["brand_y"]
        for dx, dy, c in ((2, 2, (0, 0, 0, 160)), (0, 0, None)):
            d.text((x + dx, by + dy), self.ch["name"], font=f1, fill=c or (*WHITE, 230))
            d.text((x + w1 + dx, by + dy), self.ch["sub"], font=f2, fill=c or (*self.ch.get("brand_accent", self.ch["accent"]), 240))
        return lay

    def caption(self, text: str, active: int = -1) -> Image.Image:
        """Three caption styles: bold stroke, text on a box, or karaoke (the spoken word lights up)."""
        style = self.st["caption"]
        key = (text, active if style == "karaoke" else -1)
        if key not in self._caps:
            up = text.upper()
            f = self.f_cap if style != "karaoke" else font("InterDisplay-Black.otf", 76)
            d0 = ImageDraw.Draw(Image.new("RGB", (1, 1)))
            while d0.textlength(up, font=f) > W - 140:
                f = font("InterDisplay-Black.otf", f.size - 4)
            lay = Image.new("RGBA", (W, 200), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
            has_num = bool(re.search(r"\d|\$|BILLION|MILLION|NEVER|BANKRUPT", up))
            acc = self.ch["accent"]
            if style == "box":
                tw = d.textlength(up, font=f)
                dark = sum(acc) > 500
                d.rounded_rectangle([W / 2 - tw / 2 - 30, 40, W / 2 + tw / 2 + 30, 162], radius=14,
                                    fill=(*acc, 245) if has_num else (12, 12, 14, 225))
                d.text((W / 2, 100), up, font=f, fill=(14, 14, 17) if (has_num and dark) else WHITE, anchor="mm")
            elif style == "karaoke":
                words = up.split()
                x = W / 2 - d.textlength(up, font=f) / 2
                for i, w in enumerate(words):
                    col = acc if i == active else WHITE
                    d.text((x, 100), w, font=f, fill=col, anchor="lm", stroke_width=8, stroke_fill=(0, 0, 0))
                    x += d.textlength(w + " ", font=f)
            else:
                col = acc if has_num else WHITE
                d.text((W / 2, 100), up, font=f, fill=col, anchor="mm", stroke_width=9, stroke_fill=(0, 0, 0))
            self._caps[key] = lay
        return self._caps[key]

    def finish(self, img: Image.Image, frame_no: int) -> np.ndarray:
        a = np.asarray(img, dtype=np.float32)
        g = self.grain[(frame_no // 4) % len(self.grain)]          # grain changes 7-8 times a second: film look, sane file size
        g = np.repeat(np.repeat(g, 2, axis=0), 2, axis=1)
        return np.clip(a * self.vignette + g, 0, 255).astype(np.uint8)


def grade(img: Image.Image, ch: dict, st: dict | None = None) -> Image.Image:
    """Documentary grade: lower saturation, channel tint plus this video's temperature, a little contrast."""
    st = st or {"sat": ch["sat"], "temp": "neutral"}
    img = ImageOps.autocontrast(img.convert("RGB"), cutoff=1)
    grey = ImageOps.grayscale(img).convert("RGB")
    img = Image.blend(grey, img, st["sat"])
    a = np.asarray(img, dtype=np.float32) * np.array(ch["tint"], np.float32) * np.array(TEMP[st["temp"]], np.float32)
    a = (a - 128) * 1.08 + 122
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------------------------------------- scene painters
class Painter:
    """Returns a function t -> RGB frame (without captions/brand/grain) for one scene."""

    def __init__(self, look: Look):
        self.look, self.ch = look, look.ch

    def __call__(self, sc: Scene, k: int):
        v = sc.visual
        self.cur = sc                                              # lets _dark() use this scene's AI art
        return getattr(self, "p_" + v["type"])(sc, v, k)

    # dark textured background shared by the graphic scenes
    def _dark(self, seed: int) -> Image.Image:
        cur = getattr(self, "cur", None)
        if cur is not None and cur.image and cur.image.get("ai") and Path(cur.image["path"]).exists():
            src = Image.open(cur.image["path"]).convert("RGB")      # number/text over the scene's cartoon
            sc_ = max(W / src.width, H / src.height)
            src = src.resize((int(src.width * sc_) + 1, int(src.height * sc_) + 1), Image.LANCZOS)
            src = src.crop(((src.width - W) // 2, (src.height - H) // 2, (src.width - W) // 2 + W, (src.height - H) // 2 + H))
            return Image.blend(src, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
        rng = random.Random(seed)
        img = Image.new("RGB", (W // 4, H // 4), self.ch["bg"]); d = ImageDraw.Draw(img)
        for _ in range(26):                                        # soft bokeh blobs
            x, y, r = rng.uniform(0, W / 4), rng.uniform(0, H / 4), rng.uniform(8, 40)
            c = tuple(min(255, int(b + rng.uniform(8, 26))) for b in self.ch["bg"])
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
        img = img.filter(ImageFilter.GaussianBlur(14)).resize((W, H), Image.BICUBIC)
        kind = self.look.st.get("bg", "bokeh")
        if kind != "bokeh":
            img = Image.new("RGB", (W, H), self.ch["bg"])
        if kind == "grid":
            d2 = ImageDraw.Draw(img)
            for x in range(0, W, 72):
                d2.line([x, 0, x, H], fill=tuple(c + 9 for c in self.ch["bg"]), width=2)
            for y in range(0, H, 72):
                d2.line([0, y, W, y], fill=tuple(c + 9 for c in self.ch["bg"]), width=2)
        glow = Image.new("L", (W // 4, H // 4), 0)
        ImageDraw.Draw(glow).ellipse(list(L["glow"]), fill=170 if kind == "glow" else 120)
        glow = glow.filter(ImageFilter.GaussianBlur(40)).resize((W, H))
        acc = tuple(int(c * 0.45) for c in self.ch["accent"])
        return Image.composite(Image.new("RGB", (W, H), acc), img, glow)

    def _chip(self, d: ImageDraw.ImageDraw, text: str, y: int, alpha: float = 1.0):
        f = self.look.f_chip
        tw = d.textlength(text, font=f)
        x0 = W / 2 - tw / 2 - 26
        d.rounded_rectangle([x0, y, x0 + tw + 52, y + 62], radius=8, fill=(*self.ch["accent"], int(235 * alpha)))
        fg = (14, 14, 17) if sum(self.ch["accent"]) > 500 else WHITE
        d.text((W / 2, y + 31), text, font=f, fill=(*fg, int(255 * alpha)), anchor="mm")

    # -- archive photo with a slow camera move
    def p_photo(self, sc: Scene, v: dict, k: int):
        if sc.image and sc.image.get("ai") and Path(sc.image["path"]).exists():
            src = Image.open(sc.image["path"]).convert("RGB")         # AI art keeps its own colours
        elif sc.image and Path(sc.image["path"]).exists():
            src = grade(Image.open(sc.image["path"]), self.ch, self.look.st)
        else:                                                      # placeholder (offline test)
            src = self._dark(k).filter(ImageFilter.GaussianBlur(2))
        scale = max(W / src.width, H / src.height) * 1.16
        big = src.resize((int(src.width * scale), int(src.height * scale)), Image.LANCZOS)
        bigs = [big]
        for fp in (sc.image or {}).get("frames", [])[1:]:
            if Path(fp).exists():
                im = Image.open(fp).convert("RGB").resize(src.size, Image.LANCZOS)
                bigs.append(im.resize(big.size, Image.LANCZOS))
        rng = random.Random(k)
        mv = self.look.st["moves"]
        zoom_in = (k % 2 == 0) if mv == "in-out" else (k % 2 == 1)
        dx = rng.choice((-1, 1)) * (1.0 if mv == "pan" else 0.5)
        zamt = 0.03 if getattr(self, "silent", False) else (0.05 if mv == "pan" else 0.10)   # silent: a slow drift
        dur = sc.dur
        chip = v.get("chip")

        def frame(t):
            p = ease(t / dur) * 0.85 + 0.15 * (t / dur)
            z = 1.0 + zamt * (p if zoom_in else 1 - p)
            cw, chh = big.width / (1.16 * z) * 1.0, big.height / (1.16 * z)
            cw, chh = min(cw, big.width), min(chh, big.height)
            cx = big.width / 2 + dx * (big.width - cw) * (p - 0.5)
            cy = big.height / 2
            box = (cx - cw / 2, cy - chh / 2, cx + cw / 2, cy + chh / 2)
            hold = SILENT_HOLD if getattr(self, "silent", False) else (OPEN_POSE_HOLD if (k == 0 and t < OPEN_SEC) else POSE_HOLD)
            src_big = bigs[int(t / hold) % len(bigs)] if len(bigs) > 1 else big
            img = src_big.resize((W, H), Image.BILINEAR, box=box)
            if chip and t > 0.25:
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                self._chip(ImageDraw.Draw(lay), chip, L["photo_chip_y"], ease((t - 0.25) / 0.3))
                img.paste(lay, (0, 0), lay)
            if v.get("big") and not (k == 0 and getattr(self, "hook_first", False)):
                img.paste(band, (0, 0), band)                       # (Short opener: the hook says it, not twice)
                self._overlay_text(img, v, t)
            return img
        if v.get("big"):                                            # number/words over the moving cartoon
            band = Image.new("RGBA", (W, H), (0, 0, 0, 0)); bd = ImageDraw.Draw(band)
            y0, y1 = (L["photo_chip_y"] - 120, L["photo_chip_y"] + 420)
            for y in range(max(0, y0), min(H, y1)):
                a = 1 - abs((y - (y0 + y1) / 2) / ((y1 - y0) / 2))
                bd.line([(0, y), (W, y)], fill=(0, 0, 0, int(170 * min(1, a * 1.6))))
        return frame

    def _overlay_text(self, img: Image.Image, v: dict, t: float):
        d = ImageDraw.Draw(img, "RGBA")
        y = L["photo_chip_y"]
        if v.get("kicker"):
            self._chip(d, v["kicker"], y, ease(t / 0.3))
        big = v["big"]; m = re.match(r"([^\d]*)(\d[\d.,]*)(.*)", big)
        p = ease(t / 0.9)
        if m and v.get("count", True):
            num = float(m.group(2).replace(",", "")); dec = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
            big = f"{m.group(1)}{num * p:{',' if ',' in m.group(2) else ''}.{dec}f}{m.group(3)}"
        size = 170
        f = font("InterDisplay-Black.otf", size)
        while d.textlength(big, font=f) > W - 90 and size > 60:
            size -= 8; f = font("InterDisplay-Black.otf", size)
        d.text((W / 2, y + 170), big, font=f, fill=self.ch["accent"], anchor="mm", stroke_width=7, stroke_fill=(0, 0, 0))
        if v.get("small"):
            fs = font("Inter-Bold.otf", 50)
            d.text((W / 2, y + 290), v["small"], font=fs, fill=(*WHITE, int(255 * ease(t / 0.4))), anchor="mm",
                   stroke_width=4, stroke_fill=(0, 0, 0))

    # -- newspaper-style headline card (no real masthead: date + headline + standfirst on paper)
    def p_headline(self, sc: Scene, v: dict, k: int):
        bg = self._dark(k + 100)
        pw, ph = 900, 760
        paper = Image.new("RGB", (pw, ph), PAPER[self.look.st["paper"]])
        rng = np.random.default_rng(k)
        noise = rng.normal(0, 9, (ph, pw, 1))
        pa = np.clip(np.asarray(paper, np.float32) + noise, 0, 255).astype(np.uint8)
        paper = Image.fromarray(pa); d = ImageDraw.Draw(paper)
        d.rectangle([40, 40, pw - 40, 46], fill=(30, 30, 30))
        d.text((40, 64), v.get("date", ""), font=font("Inter-Bold.otf", 30), fill=(60, 56, 50))
        d.rectangle([40, 112, pw - 40, 114], fill=(30, 30, 30))
        fh = font("Caladea-Bold.ttf", 92)
        lines = _wrap(d, v["head"], fh, pw - 80)
        y = 140
        for ln in lines:
            d.text((40, y), ln, font=fh, fill=(18, 18, 18)); y += 100
        fs = font("Caladea-Italic.ttf", 36)
        for ln in _wrap(d, v.get("sub", ""), fs, pw - 80):
            d.text((40, y + 14), ln, font=fs, fill=(70, 66, 60)); y += 46
        y += 50
        rr = random.Random(k)
        while y < ph - 50:                                         # body text as grey rules, unreadable
            for col in (0, 1):
                x0 = 40 + col * (pw - 80) / 2 + (12 if col else 0)
                d.rectangle([x0, y, x0 + (pw - 80) / 2 - 24 - rr.uniform(0, 60), y + 10], fill=(150, 145, 135))
            y += 26
        tilt = self.look.st["tilt"]
        paper = paper.rotate(tilt, expand=True, resample=Image.BICUBIC, fillcolor=(0, 0, 0))
        mask = Image.new("L", (pw, ph), 255).rotate(tilt, expand=True, resample=Image.BICUBIC)
        shadow = Image.new("RGBA", paper.size, (0, 0, 0, 0))
        shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(18)).point(lambda a: int(a * 0.7)))
        dur = sc.dur

        def frame(t):
            img = bg.copy()
            s = 0.96 + 0.07 * (t / dur)
            drop = (1 - ease(t / 0.35)) * 120
            pz = paper.resize((int(paper.width * s), int(paper.height * s)), Image.BILINEAR)
            mz = mask.resize(pz.size, Image.BILINEAR)
            sz = shadow.resize(pz.size, Image.BILINEAR)
            x, y = (W - pz.width) // 2, int(L["head_y"] - drop)
            img.paste(sz, (x + 18, y + 26), sz)
            img.paste(pz, (x, y), mz)
            return img
        return frame

    # -- one big number
    def p_stat(self, sc: Scene, v: dict, k: int):
        bg = self._dark(k + 200)
        big = v["big"]; m = re.match(r"([^\d]*)(\d[\d.,]*)(.*)", big)
        fb, fs = font("InterDisplay-Black.otf", L["stat_big"]), font("InterDisplay-Black.otf", L["stat_small"])
        dur = sc.dur

        def frame(t):
            img = bg.copy(); d = ImageDraw.Draw(img, "RGBA")
            left = v.get("layout", self.look.st.get("layout")) == "left"
            if left:
                kf = self.look.f_chip; kt = v.get("kicker", "")
                a0 = int(255 * ease(t / 0.3))
                lx = L["left_x"]
                d.rectangle([lx, L["left_top"], lx + 12, L["left_bottom"]], fill=(*self.ch["accent"], a0))
                d.text((lx + 40, L["left_kick_y"]), kt, font=kf, fill=(*WHITE, a0))
            else:
                self._chip(d, v.get("kicker", ""), L["stat_kick_y"], ease(t / 0.3))
            p = ease(t / 0.9)
            if m and v.get("count", True):
                num = float(m.group(2).replace(",", "")); dec = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
                shown = f"{m.group(1)}{num * p:{',' if ',' in m.group(2) else ''}.{dec}f}{m.group(3)}"
            else:
                shown = big
            sz = (1.0 + 0.04 * (t / dur)) * v.get("scale", 1.0)
            f = font("InterDisplay-Black.otf", int(fb.size * sz))
            while d.textlength(shown, font=f) > W - (2 * L["left_x"] + 60 if left else 80):
                f = font("InterDisplay-Black.otf", f.size - 8)
            if left:
                d.text((L["left_x"] + 36, L["left_num_y"]), shown, font=f, fill=self.ch["accent"], anchor="lm", stroke_width=6, stroke_fill=(0, 0, 0))
            else:
                d.text((W / 2, L["stat_y"]), shown, font=f, fill=self.ch["accent"], anchor="mm", stroke_width=6, stroke_fill=(0, 0, 0))
            if t > 1.0:
                a = int(255 * ease((t - 1.0) / 0.3))
                small = v.get("small", "")
                if left:
                    for i, ln in enumerate(_wrap(d, small, fs, W - 2 * L["left_x"] - 80)):
                        d.text((L["left_x"] + 40, L["left_small_y"] + i * 78), ln, font=fs, fill=(*WHITE, a))
                else:
                    d.text((W / 2, L["stat_small_y"]), small, font=fs, fill=(*WHITE, a), anchor="mm")
            return img
        return frame

    p_rule = p_stat

    # -- line chart that draws itself; the fall is red
    def p_chart(self, sc: Scene, v: dict, k: int):
        bg = self._dark(k + 300)
        pts = v["points"]; xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        x0, x1, y0, y1 = L["chart"]
        lo, hi = 0, max(ys) * 1.15
        P = [(x0 + (x - xs[0]) / (xs[-1] - xs[0]) * (x1 - x0), y0 - (y - lo) / (hi - lo) * (y0 - y1)) for x, y in pts]
        peak = -1 if v.get("bad") == "rise" else ys.index(max(ys))      # "rise": growth is the bad news (losses)
        fl, fv = font("Inter-Bold.otf", 34), font("InterDisplay-Black.otf", 64)
        dur = sc.dur

        def frame(t):
            img = bg.copy(); d = ImageDraw.Draw(img, "RGBA")
            self._chip(d, v.get("label", ""), L["chart_chip_y"], ease(t / 0.3))
            for gy in range(5):
                yy = y0 - gy * (y0 - y1) / 4
                d.line([x0, yy, x1, yy], fill=(255, 255, 255, 28), width=2)
            for (x, _), yr in zip(P, xs):
                d.text((x, y0 + 40), str(yr), font=fl, fill=(*WHITE, 170), anchor="mm")
            if self.look.st.get("chart") == "bars":
                bw = (x1 - x0) / len(P) * 0.55
                for i, ((x, y), val) in enumerate(zip(P, ys)):
                    g = ease((t - i * 0.25) / 0.5)
                    if g <= 0:
                        continue
                    top = y0 - (y0 - y) * g
                    col = (90, 130, 200) if i <= peak else self.ch["accent"]
                    d.rectangle([x - bw / 2, top, x + bw / 2, y0], fill=col)
                    if g > 0.9:
                        d.text((x, top - 40), f"{val:g}", font=fl, fill=WHITE, anchor="mm")
                return img
            p = ease(t / max(1.2, dur * 0.7)) * (len(P) - 1)
            n = int(p)
            seg = P[:n + 1]
            if n < len(P) - 1:
                a, b = P[n], P[n + 1]; f = p - n
                seg = seg + [(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)]
            for i in range(len(seg) - 1):
                col = (90, 130, 200) if i < peak else self.ch["accent"]
                d.line([seg[i], seg[i + 1]], fill=col, width=14, joint="curve")
            if seg:
                x, y = seg[-1]
                d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=WHITE)
                cur = ys[0] + (ys[min(len(ys) - 1, n + 1)] - ys[n]) * (p - n) if n < len(ys) - 1 else ys[-1]
                if n < len(ys) - 1:
                    cur = ys[n] + (ys[n + 1] - ys[n]) * (p - n)
                d.text((W / 2, L["chart_val_y"]), f"{v.get('prefix', '$')}{format(cur, v.get('fmt', ',.1f'))}{v.get('suffix', 'B')}", font=fv, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
            return img
        return frame

    # -- realistic phone screens (Shield)
    def _phone(self) -> tuple[Image.Image, Image.Image, tuple]:
        pw, ph = 760, 1560
        ph_img = Image.new("RGBA", (pw, ph), (0, 0, 0, 0)); d = ImageDraw.Draw(ph_img)
        d.rounded_rectangle([0, 0, pw, ph], radius=110, fill=(18, 18, 20), outline=(92, 92, 100), width=8)
        d.rounded_rectangle([22, 22, pw - 22, ph - 22], radius=92, fill=(0, 0, 0))
        screen = (40, 40, pw - 40, ph - 40)
        mask = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mask).rounded_rectangle(screen, radius=78, fill=255)
        return ph_img, mask, screen

    def _status(self, d, sx0, sy0, sx1):
        f = font("Inter-SemiBold.otf", 30)
        d.text((sx0 + 70, sy0 + 34), "9:41", font=f, fill=WHITE)
        d.rounded_rectangle([sx0 + (sx1 - sx0) / 2 - 95, sy0 + 22, sx0 + (sx1 - sx0) / 2 + 95, sy0 + 74], radius=26, fill=(0, 0, 0))
        bx = sx1 - 120
        for i in range(4):
            d.rectangle([bx - 70 + i * 12, sy0 + 58 - i * 6, bx - 62 + i * 12, sy0 + 62], fill=WHITE)
        d.rounded_rectangle([bx, sy0 + 38, bx + 50, sy0 + 62], radius=6, outline=WHITE, width=3)
        d.rectangle([bx + 5, sy0 + 43, bx + 38, sy0 + 57], fill=WHITE)

    def _phone_scene(self, sc: Scene, k: int, paint):
        bg = self._dark(k + 400)
        ph_img, mask, (sx0, sy0, sx1, sy1) = self._phone()
        dur = sc.dur

        def frame(t):
            screen = Image.new("RGB", ph_img.size, (0, 0, 0))
            paint(ImageDraw.Draw(screen, "RGBA"), screen, t, (sx0, sy0, sx1, sy1))
            self._status(ImageDraw.Draw(screen), sx0, sy0, sx1)
            phone = ph_img.copy(); phone.paste(screen, (0, 0), mask)
            s = L["phone_scale"] * (1.0 + 0.04 * (t / dur))
            pz = phone.resize((int(phone.width * s), int(phone.height * s)), Image.BILINEAR)
            img = bg.copy()
            rise = (1 - ease(t / 0.4)) * 80 if k == 0 else 0
            img.paste(pz, ((W - pz.width) // 2, int(L["phone_y"] + rise)), pz)
            return img
        return frame

    def _ring(self, d, box, t, start=0.9):
        if t < start:
            return
        p = ease((t - start) / 0.35)
        x0, y0, x1, y1 = box
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2 + 30, (y1 - y0) / 2 + 26
        d.arc([cx - rx, cy - ry, cx + rx, cy + ry], -90, -90 + 360 * p, fill=RED, width=10)

    def p_phone_call(self, sc: Scene, v: dict, k: int):
        fn, fs = font("Inter-SemiBold.otf", 64), font("Inter-Medium.otf", 34)
        fb = font("Inter-Medium.otf", 34)

        def paint(d, screen, t, box):
            sx0, sy0, sx1, sy1 = box; cx = (sx0 + sx1) / 2
            top = Image.new("RGB", (1, 2)); top.putpixel((0, 0), (52, 56, 70)); top.putpixel((0, 1), (14, 14, 18))
            screen.paste(top.resize((sx1 - sx0, sy1 - sy0), Image.BICUBIC), (sx0, sy0))
            d.ellipse([cx - 90, sy0 + 210, cx + 90, sy0 + 390], fill=(110, 112, 124))
            _avatar(d, cx, sy0 + 300, 90, v["caller"])
            d.text((cx, sy0 + 470), v["caller"], font=fn, fill=WHITE, anchor="mm")
            sub = v.get("sub", "")
            if "{t}" in sub:
                sub = sub.replace("{t}", f"{int(t) + 3:02d}")
            d.text((cx, sy0 + 530), sub, font=fs, fill=(190, 190, 196), anchor="mm")
            if v.get("ring") == "caller":
                tw = d.textlength(v["caller"], font=fn)
                self._ring(d, (cx - tw / 2, sy0 + 430, cx + tw / 2, sy0 + 510), t)
            if v.get("active"):
                for i, lab in enumerate(("mute", "keypad", "speaker", "add", "video", "contacts")):
                    x = cx + (i % 3 - 1) * 200; y = sy0 + 820 + (i // 3) * 220
                    d.ellipse([x - 70, y - 70, x + 70, y + 70], fill=(60, 62, 70))
                    d.text((x, y + 100), lab, font=font("Inter-Medium.otf", 26), fill=(200, 200, 205), anchor="mm")
                d.ellipse([cx - 75, sy1 - 260, cx + 75, sy1 - 110], fill=(235, 64, 64))
            else:
                for x, col in ((cx - 200, (235, 64, 64)), (cx + 200, (52, 199, 89))):
                    pulse = 1 + 0.05 * math.sin(t * 8)
                    r = 75 * pulse
                    d.ellipse([x - r, sy1 - 260 - r + 75, x + r, sy1 - 110 + r - 75], fill=col)
            if v.get("bubble") and t > 0.5:
                a = ease((t - 0.5) / 0.3)
                lines = _wrap(d, v["bubble"], fb, sx1 - sx0 - 160)
                by = sy0 + 600
                bh = 40 + 46 * len(lines)
                d.rounded_rectangle([sx0 + 50, by, sx1 - 50, by + bh], radius=28, fill=(255, 255, 255, int(235 * a)))
                for i, ln in enumerate(lines):
                    d.text((sx0 + 80, by + 22 + i * 46), ln, font=fb, fill=(20, 20, 24, int(255 * a)))
        return self._phone_scene(sc, k, paint)

    def p_phone_sms(self, sc: Scene, v: dict, k: int):
        fb, fh = font("Inter-Medium.otf", 38), font("Inter-SemiBold.otf", 34)

        def paint(d, screen, t, box):
            sx0, sy0, sx1, sy1 = box; cx = (sx0 + sx1) / 2
            d.rectangle([sx0, sy0, sx1, sy1], fill=(0, 0, 0))
            d.rectangle([sx0, sy0, sx1, sy0 + 300], fill=(22, 22, 24))
            d.ellipse([cx - 55, sy0 + 110, cx + 55, sy0 + 220], fill=(120, 122, 134))
            _avatar(d, cx, sy0 + 165, 55, v["from"])
            d.text((cx, sy0 + 260), v["from"] + " ›", font=fh, fill=WHITE, anchor="mm")
            d.text((cx, sy0 + 350), "Text Message · Today 9:41 AM", font=font("Inter-Medium.otf", 26), fill=(150, 150, 156), anchor="mm")
            bx0, by0 = sx0 + 40, sy0 + 400
            if t < 0.55:                                           # typing dots
                d.rounded_rectangle([bx0, by0, bx0 + 150, by0 + 84], radius=40, fill=(58, 58, 62))
                for i in range(3):
                    on = int(t * 6) % 3 == i
                    d.ellipse([bx0 + 34 + i * 34, by0 + 32, bx0 + 54 + i * 34, by0 + 52], fill=(200, 200, 204) if on else (120, 120, 124))
                return
            lines = _wrap(d, v["text"], fb, sx1 - sx0 - 170)
            bh = 44 + 52 * len(lines)
            d.rounded_rectangle([bx0, by0, sx1 - 90, by0 + bh], radius=40, fill=(58, 58, 62))
            ring_box = None
            target = v.get("ring_words", "")
            for i, ln in enumerate(lines):
                y = by0 + 24 + i * 52
                d.text((bx0 + 34, y), ln, font=fb, fill=WHITE)
                if target and target.split()[0] in ln and ring_box is None:
                    x = bx0 + 34 + d.textlength(ln[:ln.index(target.split()[0])], font=fb)
                    rest = ln[ln.index(target.split()[0]):]
                    ring_box = (x, y, x + d.textlength(rest[:len(target)], font=fb), y + 46)
            if ring_box:
                self._ring(d, ring_box, t, 1.1)
        return self._phone_scene(sc, k, paint)

    def p_art(self, sc: Scene, v: dict, k: int):
        return self.p_photo(sc, v, k)

    def p_phone_lock(self, sc: Scene, v: dict, k: int):
        """A phone lock screen; a message notification drops in at frame one (the scroll-stopper)."""
        fbig, fdate = font("Inter-SemiBold.otf", 190), font("Inter-Medium.otf", 40)
        fapp, ftitle, fbody = font("Inter-SemiBold.otf", 28), font("Inter-Bold.otf", 36), font("Inter-Medium.otf", 34)

        def paint(d, screen, t, box):
            sx0, sy0, sx1, sy1 = box; cx = (sx0 + sx1) / 2
            g = Image.new("RGB", (1, 3)); g.putpixel((0, 0), (40, 52, 110)); g.putpixel((0, 1), (86, 44, 110)); g.putpixel((0, 2), (18, 14, 30))
            screen.paste(g.resize((sx1 - sx0, sy1 - sy0), Image.BICUBIC), (sx0, sy0))
            d.text((cx, sy0 + 190), v.get("date", "Wednesday, December 24"), font=fdate, fill=(235, 235, 245), anchor="mm")
            d.text((cx, sy0 + 330), "9:41", font=fbig, fill=(245, 245, 250), anchor="mm")
            p = ease(min(1.0, max(0.0, (t - 0.05) / 0.28)))           # slide down + fade in
            nx0, nx1 = sx0 + 28, sx1 - 28
            lines = _wrap(d, v["text"], fbody, nx1 - nx0 - 60)[:4]
            nh = 140 + 44 * len(lines)
            ny = sy0 + 470 - (1 - p) * 220
            a = int(235 * p)
            d.rounded_rectangle([nx0, ny, nx1, ny + nh], radius=40, fill=(245, 245, 248, a))
            d.rounded_rectangle([nx0 + 26, ny + 26, nx0 + 76, ny + 76], radius=12, fill=(52, 199, 89, int(255 * p)))
            d.ellipse([nx0 + 36, ny + 36, nx0 + 66, ny + 62], fill=(255, 255, 255, int(255 * p)))
            d.text((nx0 + 92, ny + 51), "MESSAGES", font=fapp, fill=(110, 110, 118, int(255 * p)), anchor="lm")
            d.text((nx1 - 30, ny + 51), "now", font=fapp, fill=(110, 110, 118, int(255 * p)), anchor="rm")
            d.text((nx0 + 30, ny + 92), v["from"], font=ftitle, fill=(20, 20, 24, int(255 * p)))
            ring_box = None; target = v.get("ring_words", "")
            for i, ln in enumerate(lines):
                y = ny + 140 + i * 44
                d.text((nx0 + 30, y), ln, font=fbody, fill=(30, 30, 34, int(255 * p)))
                if target and target.split()[0] in ln and ring_box is None:
                    x = nx0 + 30 + d.textlength(ln[:ln.index(target.split()[0])], font=fbody)
                    rest = ln[ln.index(target.split()[0]):]
                    ring_box = (x, y, x + d.textlength(rest[:len(target)], font=fbody), y + 40)
            if ring_box:
                self._ring(d, ring_box, t, 0.9)
        return self._phone_scene(sc, k, paint)

    # -- end card
    def p_end(self, sc: Scene, v: dict, k: int):
        bg = self._dark(k + 500)
        f1, f2 = font("InterDisplay-Black.otf", 120), font("Inter-Bold.otf", 40)

        def frame(t):
            img = bg.copy(); d = ImageDraw.Draw(img, "RGBA")
            a = ease(t / 0.4)
            y1, y2, y3 = L["end_y"]
            d.text((W / 2, y1), self.ch["name"], font=f1, fill=(*WHITE, int(255 * a)), anchor="mm")
            d.text((W / 2, y2), self.ch["sub"], font=f1, fill=(*self.ch["accent"], int(255 * a)), anchor="mm")
            if t > 0.6:
                self._chip(d, v.get("line", ""), y3, ease((t - 0.6) / 0.3))
            return img
        return frame


def _avatar(d, cx: float, cy: float, r: float, name: str) -> None:
    """Contact picture: the first letter for a named contact, a silhouette for a bare number."""
    ch = name.strip()[:1]
    if ch.isalpha():
        d.text((cx, cy), ch.upper(), font=font("Inter-SemiBold.otf", int(r * 1.0)), fill=WHITE, anchor="mm")
        return
    d.ellipse([cx - r * 0.32, cy - r * 0.6, cx + r * 0.32, cy + 0.04 * r], fill=(225, 225, 230))
    d.chord([cx - r * 0.62, cy + r * 0.12, cx + r * 0.62, cy + r * 1.3], 180, 360, fill=(225, 225, 230))


def _wrap(d, text: str, f, width: float) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        nxt = (cur + " " + w).strip()
        if d.textlength(nxt, font=f) <= width:
            cur = nxt
        else:
            if cur:
                out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out


def transition(img: Image.Image, kind: str, local: float) -> Image.Image:
    p = local / 0.16
    if kind == "flash":
        return Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), 0.5 * (1 - p))
    if kind == "whip":
        off = int((1 - ease(p)) * W * 0.35)
        out = Image.new("RGB", (W, H)); out.paste(img.filter(ImageFilter.GaussianBlur(10 * (1 - p))), (off, 0))
        return out
    if kind == "punch":
        z = 1 + 0.12 * (1 - ease(p))
        bw, bh = W / z, H / z
        return img.resize((W, H), Image.BILINEAR, box=((W - bw) / 2, (H - bh) / 2, (W + bw) / 2, (H + bh) / 2))
    return Image.blend(Image.new("RGB", (W, H)), img, 0.35 + 0.65 * min(1.0, local / 0.1))


# ---------------------------------------------------------------------------------------------- audio
def _band_noise(L: int, lo: float, hi: float, rng) -> np.ndarray:
    """White noise kept between lo and hi Hz (FFT mask): audible on phone speakers, unlike sub-bass."""
    spec = np.fft.rfft(rng.normal(0, 1, L))
    f = np.fft.rfftfreq(L, 1 / SR)
    spec[(f < lo) | (f > hi)] = 0
    x = np.fft.irfft(spec, L)
    return x / (np.abs(x).max() or 1.0)


OPEN_SEC, HOOK_LINE2, OPEN_POSE_HOLD = 2.0, 0.38, 0.26   # Shorts' first 2 s: snap zoom, 2nd hook line, faster poses


def opening_move(img: Image.Image, tt: float) -> Image.Image:
    """First 2 s of a Short: snap zoom-in on frame 0 (1.22 -> 1.0 in 0.3 s), a short shake on each hook line,
    a second small punch at 1.1 s, then a slow push. Pure camera work on the same picture."""
    if tt < 0.3:
        z = 1.0 + 0.22 * (1 - ease(tt / 0.3))
    elif 1.1 <= tt < 1.35:
        z = 1.0 + 0.07 * (1 - (tt - 1.1) / 0.25)
    else:
        z = 1.0 + 0.03 * (tt / OPEN_SEC)
    sx = sy = 0.0
    for a in (0.0, HOOK_LINE2):                                    # shake: 0.18 s, decaying
        u = tt - a
        if 0 <= u < 0.18:
            amp = 14 * (1 - u / 0.18)
            sx += amp * math.sin(u * 95); sy += amp * math.cos(u * 77)
    if sx or sy:
        z = max(z, 1.04)                                           # room to shake inside the picture
    if z <= 1.001:
        return img
    bw, bh = W / z, H / z
    ox = (W - bw) / 2 + sx; oy = (H - bh) / 2 + sy
    ox = min(max(ox, 0), W - bw) if z > 1 else ox; oy = min(max(oy, 0), H - bh) if z > 1 else oy
    return img.resize((W, H), Image.BILINEAR, box=(ox, oy, ox + bw, oy + bh))


def sfx(seconds: float, cuts: list[float], hook: bool, ding_at: float | None = None) -> np.ndarray:
    """Original sound effects for Shorts (no samples, no licensing): an impact on the opening hook and a rising
    swoosh into every cut, voiced in the 300-6000 Hz band so a phone speaker actually plays them."""
    n = int(seconds * SR); out = np.zeros(n, np.float32); rng = np.random.default_rng(11)
    if hook:                                                     # impact: click + mid thump + short noise tail
        L = int(0.5 * SR); t = np.arange(L) / SR
        thump = np.sin(2 * np.pi * (180 * np.exp(-t * 9) + 90) * t) * np.exp(-t * 9)
        burst = _band_noise(L, 300, 5000, rng) * np.exp(-t * 22)
        out[:L] += (0.55 * thump + 0.35 * burst).astype(np.float32)
        i = int(HOOK_LINE2 * SR)                                   # second, lighter hit as hook line 2 slams in
        if i + L <= n:
            out[i:i + L] += (0.38 * thump + 0.28 * burst).astype(np.float32)
    if ding_at is not None:                                      # message chime: two bright partials, quick decay
        i = int(ding_at * SR); L = int(0.6 * SR); t = np.arange(L) / SR
        tone = np.sin(2 * np.pi * 1318.5 * t) * np.exp(-t * 7) + 0.6 * np.sin(2 * np.pi * 1760 * t) * np.exp(-t * 9) * (t > 0.09)
        out[i:i + L] += (0.35 * tone[: max(0, min(L, n - i))]).astype(np.float32)
    for c in cuts[1:]:                                           # swoosh: band rises 600->5000 Hz, peaks on the cut
        L = int(0.32 * SR); i = int(c * SR) - int(0.24 * SR)
        if i < 0 or i + L > n:
            continue
        parts = 8; seg = L // parts; w = np.zeros(L)
        for k in range(parts):
            lo = 600 * (8 ** (k / parts)); x = _band_noise(seg * 2, lo, lo * 1.8, rng)
            a = k * seg; b = min(L, a + seg * 2)
            w[a:b] += (x[: b - a] * np.hanning(seg * 2)[: b - a])
        env = np.concatenate([np.linspace(0, 1, int(L * 0.75)) ** 2, np.linspace(1, 0, L - int(L * 0.75))])
        out[i:i + L] += (0.32 * w * env).astype(np.float32)
    return out


def ambient(seconds: float, kind: str, cuts: list[float], bed_style: str = "low") -> np.ndarray:
    """Original bed: a low drone with a slow pulse, a soft whoosh on every cut (no samples, no licensing)."""
    n = int(seconds * SR); t = np.arange(n) / SR
    base = {"low": 49.0, "mid": 58.3, "pulse": 65.4}[bed_style] * (1.0 if kind == "boardroom" else 1.12)
    bed = (0.10 * np.sin(2 * np.pi * base * t) + 0.05 * np.sin(2 * np.pi * base * 1.5 * t)
           + 0.035 * np.sin(2 * np.pi * base * 2.01 * t)) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.08 * t))
    beat = 60 / ({"low": 66, "mid": 78, "pulse": 96}[bed_style] + (14 if kind == "shield" else 0))
    for s in np.arange(0, seconds, beat):                         # heartbeat-like pulse
        i = int(s * SR); L = min(n - i, int(0.25 * SR))
        if L > 0:
            tt = np.arange(L) / SR
            bed[i:i + L] += 0.16 * np.sin(2 * np.pi * 52 * tt) * np.exp(-tt * 16)
    rng = np.random.default_rng(3)
    for c in cuts[1:]:                                             # whoosh: filtered noise swell
        i = int(c * SR) - int(0.25 * SR); L = int(0.45 * SR)
        if i < 0 or i + L > n:
            continue
        noise = np.convolve(rng.normal(0, 1, L), np.ones(40) / 40, mode="same")
        env = np.sin(np.linspace(0, np.pi, L)) ** 2
        bed[i:i + L] += 0.18 * noise * env
    fade = int(1.2 * SR)
    bed[-fade:] *= np.linspace(1, 0, fade)
    return bed.astype(np.float32)


def write_wav(path: Path, audio: np.ndarray) -> None:
    a = np.clip(audio, -1, 1)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------------------------------------- main build
def load_story(name: str) -> dict:
    p = Path(name) if name.endswith(".json") else STORIES / f"{name}.json"
    return json.loads(p.read_text())


HOOK_SEC = 1.9                                   # how long a Short's opening text stays on screen
PACE_WPM = {"short": 175, "long": 162}          # Shorts: fast and tight (15-20 s); longs: documentary pace
SHORT_PACE_MAX = 1.25   # Shorts may speed a slow take up this far (pitch preserved)
SHORT_TARGET_SEC, SHORT_FIT_MAX = 15.5, 1.24     # final squeeze so every Short is ~15 s
OUTRO = re.compile(r"\s*follow glivarao \w+[^.]*\.?\s*$", re.I)


def retention_cut(story: dict) -> dict:
    """Shorts lose viewers at a spoken 'Follow us' ending, which also kills the loop back to the start.
    Drop an end scene that only says 'Follow ...', and strip that sentence from the last line otherwise;
    a small FOLLOW tag is drawn on screen instead (render)."""
    if story.get("format") == "long":
        return story
    out = []
    for sc in story["scenes"]:
        if sc["visual"]["type"] == "end":
            say = OUTRO.sub("", sc["say"]).strip()
            if not say:
                continue
            sc = dict(sc, say=say)
        elif sc is story["scenes"][-1] or sc is story["scenes"][-2]:
            say = OUTRO.sub("", sc["say"]).strip()
            sc = dict(sc, say=say or sc["say"])
        out.append(sc)
    return dict(story, scenes=out)


def narrate(story: dict, settings, dry: bool) -> list[Scene]:
    scenes = [Scene(s["say"], s["visual"]) for s in retention_cut(story)["scenes"]]
    if story.get("silent"):                       # no voice: words typed on screen, music carries the feeling
        long = story.get("format") == "long"
        for sc in scenes:
            w = len(sc.say.split())
            sec = sc.visual.get("sec") or (min(10.0, max(6.0, 4.5 + 0.45 * w)) if long else min(5.5, max(3.0, 2.2 + 0.3 * w)))
            sc.audio, sc.spans = np.zeros(int(sec * SR), np.float32), []
        return scenes
    if dry:
        for sc in scenes:
            sc.audio, sc.spans = dry_narration(sc.say)
        return scenes
    from ..tts.gemini_tts import GeminiTTSNarrator, SpendLedger
    ch = CHANNELS[story["channel"]]
    direction = ch["direction"] if story.get("format") == "long" else ch.get("short_direction", ch["direction"])
    n = GeminiTTSNarrator(settings.gemini_api_key, model=settings.gemini_tts_model, voice=ch["voice"],
                          direction=direction, price_per_m_audio=settings.gemini_tts_price,
                          tokens_per_sec=settings.gemini_tts_tokens_per_sec,
                          monthly_budget_usd=settings.tts_monthly_budget_usd,
                          cache_dir=Path(settings.tts_cache_dir),
                          ledger=SpendLedger(Path(settings.tts_spend_ledger_path)),
                          retries=settings.gemini_tts_retries, backoff_sec=settings.gemini_tts_backoff_sec,
                          target_wpm=ch.get("wpm", PACE_WPM["long" if story.get("format") == "long" else "short"]))
    n.min_sane_wpm = 62          # short punchy sentences with dramatic pauses; pace() still brings them to target
    long = story.get("format") == "long"
    if not long:
        n.pace_max = SHORT_PACE_MAX
        n.max_pause = 0.12       # cut Gemini's long pauses between short sentences (still >=120 ms for caption timing)
    n.check_budget(n.uncached_estimate_usd([s.say for s in scenes]))
    first_lead = 0.12 if story.get("format") == "long" else 0.0      # Shorts: voice from the very first frame
    for i, sc in enumerate(scenes):
        gap_in, gap_out = ch.get("gap", (0.12, 0.28)) if long else (0.04, 0.12)   # Shorts: almost no air
        nar = n.narrate(sc.say, lead_in=first_lead if i == 0 else gap_in, tail=gap_out)
        sc.audio = nar.audio.astype(np.float32)
        sc.spans = [(s.text, s.start, s.end) for s in nar.sentences]
    if not long:                                                   # Shorts must land at ~15 s, whatever the voice
        total = sum(len(sc.audio) for sc in scenes) / SR
        if total > SHORT_TARGET_SEC:
            from ..tts.gemini_tts import apply_tempo
            f = min(SHORT_FIT_MAX, total / SHORT_TARGET_SEC)
            for sc in scenes:
                sc.audio = apply_tempo(sc.audio, f, SR).astype(np.float32)
                sc.spans = [(t, a / f, b / f) for t, a, b in sc.spans]
            log.info("Short fit: %.1f s -> %.1f s (x%.2f)", total, sum(len(x.audio) for x in scenes) / SR, f)
        wpm = [i.get("wpm_after") for i in n.pace_log]
        print(f"voice {story['slug']}: {total:.1f} s raw, spoken wpm per scene {wpm}", flush=True)
    return scenes


ART_STYLE = {   # GLIVARAO house styles: our own look, not a copy of another channel's
    "boardroom": ("GLIVARAO Boardroom house style: premium editorial documentary illustration (adult, sophisticated, "
                  "never childish), confident ink linework, painterly texture and hard cinematic shadows. Palette: deep navy and charcoal with warm cream highlights and one strong "
                  "crimson accent. Characters are original faceless figures with smooth oval heads (no facial "
                  "features except simple expressive eyebrows), dark suits and a crimson tie; body language tells the "
                  "emotion. EVERY figure, young or old, is faceless the same way; glasses may float on the blank face. "
                  "Dramatic low or high camera angles, film-poster composition. "),
    "shield": ("GLIVARAO Shield house style: bold flat graphic-novel illustration, thick ink outlines, night scenes "
               "lit by glowing phone and computer screens. Palette: near-black blue with electric teal glow and one "
               "warning-red accent. Characters are original faceless figures with smooth oval heads and simple "
               "expressive eyebrows. Tense thriller composition. "),
    "money": ("GLIVARAO Money house style: premium editorial documentary illustration (adult, sophisticated, never "
              "childish), confident ink linework, painterly texture, cinematic light. Palette: dark "
              "forest green and charcoal with cream highlights and one bright money-green accent. Characters are "
              "original faceless figures with smooth oval heads and simple expressive eyebrows. "),
    "stories": ("GLIVARAO Stories house style: an emotional hand-drawn 2D animated short film for teens and adults, "
                "clean confident lines, soft cel shading, gentle film grain, cinematic framing. Palette: deep night "
                "blue and slate with warm lamp-orange light. The main character is ALWAYS the same young man from the "
                "attached reference picture: about 20 years old, short messy dark hair, light stubble, big expressive "
                "dark eyes, an oversized mustard-yellow hoodie (hood up or down), dark jeans, white sneakers. His face "
                "shows strong, readable emotion (tired, ashamed, lonely, hopeful). Other people are simple and "
                "secondary. "),
}
ART_STYLE["stories_min"] = (
    "GLIVARAO Stories minimal style: a quiet, minimalist 2D animated short film. Near-black background, lots of "
    "empty dark space, simple clean hand-drawn white and light-grey line art with flat muted fills, one soft light "
    "source (a lamp, a window or a phone screen). Few props, no clutter, no detailed backgrounds. Wide static "
    "camera; the main character is small to medium in the frame. The main character is ALWAYS the same young man "
    "from the attached reference picture, drawn in this simple style: short messy dark hair, the oversized "
    "mustard-yellow hoodie (the only warm colour in the picture), dark jeans. His inner doubt, when it appears, is "
    "a tall thin grey shadow figure made of loose scribbled pencil lines with two small pale-blue glowing dots for "
    "eyes, standing behind or beside him. ")
SILENT_HOLD = 1.5                        # silent films: each pose stays longer (calm, not jittery)


WARDROBES = {   # one look per video (stable inside the video, different between videos)
    "boardroom": ["charcoal three-piece suits with crimson ties", "navy double-breasted suits with crimson pocket squares",
                  "camel overcoats over dark suits with crimson scarves", "grey tweed jackets with crimson knit ties",
                  "black turtlenecks and blazers with a crimson lapel pin", "rolled-up white shirt sleeves, suspenders and crimson ties",
                  "1970s brown suits with wide lapels and crimson ties", "olive field jackets over shirts with crimson ties"],
    "shield": ["dark hoodies and jeans", "rain jackets in deep teal", "office cardigans and lanyards",
               "leather jackets and caps", "winter parkas and knit beanies", "plain grey work uniforms"],
    "money": ["denim jackets and white T-shirts", "cozy knit sweaters in warm colors", "smart-casual blazers over polo shirts",
              "work scrubs and sneakers", "flannel shirts and jeans", "puffer vests over hoodies",
              "office shirts with loosened ties", "track jackets and baseball caps"],
    "stories": ["his mustard-yellow hoodie, dark jeans and white sneakers"],
}
LIGHTS = ["warm golden-hour light", "cool blue night light with neon accents", "soft overcast daylight",
          "dramatic low sunlight with long shadows", "moody lamplight interiors", "crisp bright morning light"]


def wardrobe(channel: str, slug: str, override: str | None = None) -> str:
    """The clothing and light for this video: picked from the slug, so each video has its own look.
    A story can set 'wardrobe' itself (period pieces: 1889 Kyoto, 1976 garage...)."""
    import hashlib
    if channel == "stories":                     # one hero, one look, light set by each scene (film = its Shorts)
        return "He wears his mustard-yellow hoodie, dark jeans and white sneakers in every scene. "
    h = int(hashlib.md5(slug.encode()).hexdigest(), 16)
    w = WARDROBES.get(channel, WARDROBES["boardroom"])
    return (f"In this video the characters wear {override or w[h % len(w)]}; lighting: {LIGHTS[(h // 7) % len(LIGHTS)]}. "
            "Keep these clothes the same in every scene of this video. ")


ART_RULES = ("Not photorealistic. No real or famous people, no celebrities, no logos, no watermarks; no numbers "
             "or words anywhere unless the scene asks for them (then only a short plain sign). Scene: ")


ART_CAP_LONG, ART_CAP_SHORT = 30, 6      # AI scenes per video (cost: ~$0.034 per image at 1K)
LONG_MOTION_SCENES = 6                   # longs: animated poses for the first 6 art scenes
ART_FRAMES = 2                           # Shorts: 2 poses per character scene (was 3; owner asked to cut cost)
POSE_HOLD = 0.42                         # seconds each pose stays on screen
MOVE_EDIT = ("Edit this picture into the NEXT animation frame, a moment later. Keep exactly the same art style, "
             "place, camera, background, colours and the same characters with the same clothes. Only the faceless "
             "figures move: clearly change their arms, hands, heads and body poses to continue the action. No text.")


MOVE_EDIT_FACES = ("Edit this picture into the NEXT animation frame, a moment later. Keep exactly the same art "
                   "style, place, camera, background, colours, and the same young man with the same face, hair and "
                   "mustard-yellow hoodie. Only he moves a little: change his head angle, eyes, eyebrows, mouth, "
                   "hands or body pose to continue the moment, with natural emotion. No text.")


def art_maker(settings, long: bool, channel: str = "boardroom", slug: str = "", dress: str | None = None,
              style: str | None = None):
    """A function prompt -> image path (AI cartoon), or None when AI art is off or unavailable."""
    if not (getattr(settings, "doc_art", False) and settings.gemini_api_key):
        return None
    import dataclasses
    from ..art.gemini_image import GeminiImage, ImageUnavailable
    try:
        gi = GeminiImage(dataclasses.replace(settings, allow_paid_apis=True))
    except ImageUnavailable as exc:
        log.warning("AI art off: %s", exc); return None
    aspect = "16:9" if long else "9:16"
    hero = Path(settings.output_dir) / "doc" / "stories" / "channel" / "avatar_800.png"
    refs = [hero.read_bytes()] if channel == "stories" and hero.exists() else []   # same face in every scene
    move = MOVE_EDIT_FACES if channel == "stories" else MOVE_EDIT

    def full_prompt(prompt: str, film_slug: str | None = None) -> str:
        base = ART_STYLE.get(f"{channel}_{style}") if style else None
        return (base or ART_STYLE.get(channel, ART_STYLE["boardroom"])) + wardrobe(channel, film_slug or slug, dress) + ART_RULES + prompt

    def film_frame(match) -> bytes | None:
        """Stories Shorts: the first frame of the same moment in the film (16:9), so the Short matches it."""
        try:
            film_slug, idx = match
            v = load_story(film_slug)["scenes"][int(idx)]["visual"]
            path = gi._cache_path(full_prompt(v["prompt"], film_slug), settings.image_scene_size, "16:9", refs)
            return path.read_bytes() if path.exists() else None
        except Exception as exc:                     # no film yet: the Short is drawn from its own prompt
            log.warning("film frame for %s not found: %s", match, exc); return None

    def make(prompt: str, match=None) -> str | None:
        full = full_prompt(prompt)
        extra = film_frame(match) if match else None
        rr = refs + ([extra] if extra else [])
        if extra:
            full += (" The second attached picture is the same moment from our film: recompose it as a vertical "
                     "9:16 shot with the same place, lighting, colours and clothes, and the young man looking "
                     "exactly like in the first reference picture.")
        try:
            gi.generate(full, size=settings.image_scene_size, aspect=aspect, refs=rr)
        except ImageUnavailable as exc:
            log.warning("AI art failed: %s", exc); return None
        return str(gi._cache_path(full, settings.image_scene_size, aspect, rr))

    def frames(prompt: str, n: int = ART_FRAMES, match=None) -> list[str]:
        """Limited animation: the scene, then n-1 'next moment' edits of it (same place, new poses)."""
        first = make(prompt, match)
        if not first:
            return []
        out = [first]
        for i in range(1, n):
            rr = [Path(out[-1]).read_bytes()] + refs          # stories: the hero's face stays the reference
            edit = move + f" (step {i})"
            try:
                gi.generate(edit, size=settings.image_scene_size, aspect=aspect, refs=rr)
            except ImageUnavailable as exc:
                log.warning("AI motion frame failed: %s", exc); break
            out.append(str(gi._cache_path(edit, settings.image_scene_size, aspect, rr)))
        return out
    make.frames = frames
    make.motion_all = channel == "stories"          # films: every scene moves (longs: only the opening, cost)
    return make


def attach_images(scenes: list[Scene], cache: Path, offline: bool, art=None) -> list[str]:
    credits, used = [], set()
    if offline:
        return credits
    from .commons import fetch
    if art:                                                # AI art on: photo scenes become house-style art too
        cap = ART_CAP_LONG if len(scenes) > 20 else ART_CAP_SHORT
        have = sum(1 for sc in scenes if sc.visual["type"] == "art")
        for sc in scenes:
            if have >= cap:
                break
            if sc.visual["type"] == "photo":
                sc.visual = dict(sc.visual, type="art", prompt=sc.visual.get("prompt") or (
                    "Illustrate this moment of the story; show every person only as a faceless figure: " + sc.say))
                have += 1
    if art:                                                # text/number scenes get a cartoon behind them too
        for sc in scenes:
            if have >= cap:
                break
            if sc.visual["type"] in ("stat", "rule") and not sc.image:
                v = sc.visual
                sc.visual = {"type": "art", "big": v.get("big"), "kicker": v.get("kicker"), "small": v.get("small"),
                             "count": v["type"] == "stat", "orig": v,
                             "prompt": v.get("art") or ("Illustrate this moment with faceless figures acting it "
                                                        "out; keep the upper third simple for big text: " + sc.say)}
                have += 1
    moving = 0
    for sc in scenes:
        if sc.visual["type"] == "art":
            fr = []
            # Shorts: every character scene moves; longs: the opening scenes move (the first 30 s decide retention)
            if art and hasattr(art, "frames") and (len(scenes) <= 20 or moving < LONG_MOTION_SCENES
                                                   or getattr(art, "motion_all", False)):
                fr = art.frames(sc.visual["prompt"], n=3 if moving == 0 else ART_FRAMES,   # the hook scene moves most
                               match=sc.visual.get("match")); moving += 1
            m = sc.visual.get("match")
            path = fr[0] if fr else ((art(sc.visual["prompt"], m) if m else art(sc.visual["prompt"])) if art else None)
            if path:
                sc.image = {"path": path, "ai": True, "title": path, "frames": fr or [path]}
            elif sc.visual.get("orig"):                    # no AI art: the number card it came from
                sc.visual = sc.visual["orig"]; continue
            elif sc.visual.get("queries"):                 # no AI art: fall back to a free photo search
                sc.visual = dict(sc.visual, type="photo")
            else:
                sc.visual = text_card(sc.say, sc.visual.get("chip"))
                continue
        if sc.visual["type"] == "photo":
            v = sc.visual; must = v.get("must")
            sc.image = fetch(v["queries"], cache, avoid=used, must=must)
            if not sc.image and must:              # second try: plainer searches; still never an image used before
                sc.image = fetch([" ".join(must)] + [w for w in must], cache, avoid=used, must=must)
            if sc.image:
                used.add(sc.image["title"]); credits.append(sc.image["credit"])
            else:                                  # never an empty dark frame: turn the scene into a text card
                sc.visual = text_card(sc.say, v.get("chip"))
    return credits


def text_card(say: str, chip: str | None) -> dict:
    """A designed card from the narration, for a photo scene with no usable free image."""
    words = re.sub(r"[^\w$%'’.,\- ]", "", say).split()
    first = re.split(r"(?<=[.!?])\s", say)[0].replace(",", "").split()
    big = (chip or " ".join(first[:3])).upper()
    small = " ".join(first[3:10] if not chip else first[:7]).upper().strip(" ,.")
    return {"type": "rule", "kicker": "", "big": big[:28], "small": small[:44] or " ".join(words[:5]).upper()}


def render(story: dict, scenes: list[Scene], out_dir: Path, st: dict | None = None) -> Path:
    long = story.get("format") == "long"
    use_canvas("long" if long else "short")
    ch = dict(CHANNELS[story["channel"]]); ch["brand_accent"] = ch["accent"]
    if st:
        ch["bg"], ch["accent"] = PALETTES[story["channel"]][int(st.get("palette", 0)) % 5]
    look = Look(ch, st); paint = Painter(look); st = look.st
    paint.hook_first = (not long) and story.get("hook_mode") == "top" and bool(story.get("hook"))
    silent = paint.silent = bool(story.get("silent"))
    out_dir.mkdir(parents=True, exist_ok=True)
    starts, t = [], 0.0
    for sc in scenes:
        starts.append(t); t += sc.dur
    total = t
    caps = []
    for sc, s0 in zip(scenes, starts):
        for sent, a, b in sc.spans:
            caps += [(g, s0 + x, s0 + y) for g, x, y in chunks(sent, a, b)]
    silent = out_dir / "video.mp4"
    ff = subprocess.Popen(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "22" if long else "19", "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    frames = int(math.ceil(total * FPS))
    painters = [paint(sc, k) for k, sc in enumerate(scenes)]
    hook = None if long else story.get("hook")
    hook_top = story.get("hook_mode") == "top"
    si, ci = 0, 0
    for f in range(frames):
        tt = f / FPS
        while si < len(scenes) - 1 and tt >= starts[si + 1]:
            si += 1
        local = tt - starts[si]
        img = painters[si](local)
        dur_si = scenes[si].dur
        beat, min_shot = (5.5, 6.0) if long else (2.2, 3.0)        # Shorts: a new angle every ~2 s holds the eye
        if not silent and dur_si > min_shot and scenes[si].visual["type"] != "end" and not (hook and tt < HOOK_SEC):
            seg = int(local // max(beat * 0.75, dur_si / math.ceil(dur_si / beat)))
            if seg % 2 == 1:
                z = 1.12; bw, bh = W / z, H / z
                ox = (W - bw) * (0.25 if (si + seg) % 4 == 1 else 0.75)
                oy = (H - bh) * 0.45
                img = img.resize((W, H), Image.BILINEAR, box=(ox, oy, ox + bw, oy + bh))
        if silent:                                                 # slow fade from / to black on every scene
            k_in = min(1.0, local / 0.6) if (si > 0 or long) else 1.0
            k_out = min(1.0, (dur_si - local) / 0.45)
            if scenes[si].say:
                img = typed(img, scenes[si].say, scenes[si].visual.get("voice", "me"), local, long)
            kk = max(0.0, min(k_in, k_out))
            if kk < 1.0:
                img = Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, kk)
        elif si > 0 and local < 0.16:                              # this video's transition on each cut
            img = transition(img, st["transition"], local)
        if hook and tt < OPEN_SEC and not silent:                  # first 2 s: the camera moves, never sits still
            img = opening_move(img, tt)
        hook_end = min(starts[1], 3.2) if (hook_top and len(starts) > 1) else HOOK_SEC
        hooking = bool(hook) and tt < hook_end
        if hooking:                                                # opening text: slam the words in
            k = 1.0 if tt < hook_end - 0.2 else (hook_end - tt) / 0.2
            if not hook_top:                                       # centred hook: dim the picture behind it
                img = Image.blend(img, Image.new("RGB", (W, H), (0, 0, 0)), 0.7 * k)
            second = tt >= HOOK_LINE2 or len(hook) < 2
            lay = look.hook(hook, top=hook_top, upto=2 if second else 1)
            pop = tt if tt < HOOK_LINE2 else tt - HOOK_LINE2        # each line slams in: big -> normal in 0.14 s
            if pop < 0.14:
                z = 1.18 - 0.18 * (pop / 0.14); bw, bh = W / z, H / z
                lay = lay.resize((W, H), Image.BILINEAR, box=((W - bw) / 2, (H - bh) / 2, (W + bw) / 2, (H + bh) / 2))
            if k < 1.0:
                lay = lay.copy(); lay.putalpha(lay.getchannel("A").point(lambda v: int(v * k)))
            img.paste(lay, (0, 0), lay)
        if not hooking and not silent:                             # no logo bar on the opening frames
            img.paste(look.brand, (0, 0), look.brand)
        if L["captions"] and tt > total - 1.5:
            fl = look.follow_tag()
            img.paste(fl, (0, 0), fl)
        while ci < len(caps) - 1 and tt >= caps[ci][2]:
            ci += 1
        cap = caps[ci] if caps and caps[ci][1] <= tt < caps[ci][2] else None
        if L["captions"] and cap and scenes[si].visual["type"] != "end" and not hooking:
            g, a, b = cap
            words = g.split(); frac = (tt - a) / max(1e-6, b - a)
            lay = look.caption(g, min(len(words) - 1, int(frac * len(words))))
            img.paste(lay, (0, st["cap_y"]), lay)
        ff.stdin.write(look.finish(img, f).tobytes())
    ff.stdin.close(); ff.wait()
    def _clip(a, n):                      # each scene's voice: exact length, soft 8 ms edges (a hard cut = 'tak')
        a = (a[:n] if len(a) >= n else np.pad(a, (0, n - len(a)))).astype(np.float32).copy()
        k = min(int(0.008 * SR), n // 4)
        if k > 1:
            a[:k] *= np.linspace(0, 1, k); a[-k:] *= np.linspace(1, 0, k)
        return a
    voice = np.concatenate([_clip(sc.audio, int(sc.dur * SR)) for sc in scenes])
    # owner: no whoosh on cuts, no heartbeat drone, no impacts on any channel; only voice + music
    bed = np.zeros(len(voice), np.float32)
    from .music import compose, duck, from_commons, from_library
    seed = int(hashlib.sha1(story["slug"].encode()).hexdigest()[:8], 16)
    key = 52 + seed % 9                                              # each video in its own key (E3 to C4)
    lib = None
    if SETTINGS:                                                       # owner's tracks, then public-domain piano
        lib = from_library(SETTINGS, story["channel"], len(voice) / SR, story["slug"])
        if lib:
            lib = (lib[0], "")                                          # YouTube Audio Library: no credit line needed
        else:
            lib = None if OFFLINE else from_commons(SETTINGS, story["channel"], len(voice) / SR, story["slug"])
    music = lib[0] if lib else compose(len(voice) / SR, st["bed"], key=key, seed=seed, tense=story["channel"] == "shield")
    MUSIC_USED[story["slug"]] = lib[1] if lib else "generated"
    music = music[: len(voice)] if len(music) >= len(voice) else np.pad(music, (0, len(voice) - len(music)))  # rounding can differ by a sample
    bed = bed[: len(voice)] if len(bed) >= len(voice) else np.pad(bed, (0, len(voice) - len(bed)))
    mix = voice * 0.95 + duck(music, voice) * 0.5 + bed * 0.3      # music steady ~17 dB under speech
    if story.get("silent"):                                         # no voice: the music is the soundtrack
        mix = duck(music, voice) * (0.85 / 0.32)
    ding = 0.2 if (not long and scenes and scenes[0].visual["type"] == "phone_lock") else None
    if ding is not None:                                         # only the message chime of a lock-screen opener
        fx = sfx(len(voice) / SR, [], hook=False, ding_at=ding)
        fx = fx[: len(voice)] if len(fx) >= len(voice) else np.pad(fx, (0, len(voice) - len(fx)))
        mix = mix + fx * 0.45
    wav = out_dir / "mix.wav"; write_wav(wav, mix / max(1.0, float(np.abs(mix).max()) / 0.95))
    final = out_dir / f"{story['slug']}.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(wav),
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=20", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-shortest", str(final)], check=True)
    silent.unlink(missing_ok=True); wav.unlink(missing_ok=True)
    if long:
        _write_srt(out_dir / f"{story['slug']}.srt", scenes, starts)
    return final


def typed(img: Image.Image, text: str, voice: str, local: float, long: bool) -> Image.Image:
    """Silent films: the words appear letter by letter. 'me' = his thoughts (white, low);
    'doubt' = the shadow's whisper (pale blue, high); 'other' = someone else (warm)."""
    n = max(0, int((local - 0.55) * 24))
    if n <= 0:
        return img
    shown = text[:n]
    img = img.copy(); d = ImageDraw.Draw(img, "RGBA")
    f = font("Inter-Medium.otf", 54 if long else 62)
    col = {"doubt": (150, 195, 255), "other": (242, 169, 59)}.get(voice, (236, 236, 236))
    lines = _wrap(d, shown, f, W * (0.62 if long else 0.84))
    lh = (58 if long else 76)
    y0 = (H * 0.16) if voice == "doubt" else (H * (0.80 if long else 0.74) - lh * (len(lines) - 1))
    for i, ln in enumerate(lines):
        d.text((W / 2, y0 + i * lh), ln, font=f, fill=col, anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
    return img


def _ts(t: float, sep: str = ",") -> str:
    h, rem = divmod(t, 3600); m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int((s % 1) * 1000):03d}"


def _write_srt(path: Path, scenes: list[Scene], starts: list[float]) -> None:
    """Subtitles for YouTube (uploaded as a file, not burned in): one cue per sentence, split if long."""
    cues = []
    for sc, s0 in zip(scenes, starts):
        spans = sc.spans or ([(sc.say, 0.55, sc.dur - 0.3)] if sc.say else [])   # silent film: the typed words
        for sent, a, b in spans:
            for g, x, y in chunks(sent, a, b, max_words=12):
                cues.append((s0 + x, s0 + y, g))
    path.write_text("\n".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{g}\n" for i, (a, b, g) in enumerate(cues, 1)))


def chapters(story: dict, scenes: list[Scene]) -> list[str]:
    """YouTube chapters from scenes marked with "chapter" (first must be 0:00, each at least 10 s)."""
    out, t, last = [], 0.0, -99.0
    for raw, sc in zip(story["scenes"], scenes):
        if raw.get("chapter") and (t - last >= 10 or not out):
            m, s_ = divmod(int(0 if not out else t), 60)
            out.append(f"{m}:{s_:02d} {raw['chapter']}"); last = t
        t += sc.dur
    return out if len(out) >= 3 else []


def build(settings, story_name: str, dry_voice: bool = False, offline: bool = False) -> dict:
    global SETTINGS, OFFLINE
    SETTINGS, OFFLINE = settings, offline
    raw = load_story(story_name)
    if raw.get("format") == "ranking":                 # bar-ranking video: drawn in code, no voice, no AI images
        from .ranking import build as build_ranking
        return build_ranking(settings, raw, offline)
    story = retention_cut(raw)
    out_dir = Path(settings.output_dir) / "doc" / story["channel"] / story["slug"]
    scenes = narrate(story, settings, dry_voice)
    art = None if offline else art_maker(settings, story.get("format") == "long", story["channel"], story["slug"],
                                    story.get("wardrobe"), story.get("style"))
    credits = attach_images(scenes, Path(settings.db_path).with_name("commons_cache"), offline, art)
    if story.get("format") != "long" and scenes:
        scenes[0].visual = dict(scenes[0].visual, count=False)
    if art and story.get("format") != "long":
        plain = [sc.say[:30] for sc in scenes if sc.visual["type"] not in ("art", "end", "phone_lock", "phone_sms",
                                                                         "phone_call") and not sc.image]
        if plain:
            raise RuntimeError("AI art missing (no plain Shorts are made): " + "; ".join(plain))
    from .style import pick
    st = pick(story["channel"], story["slug"], Path(settings.db_path).with_name("doc_styles.json"))
    path = render(story, scenes, out_dir, st)
    long = story.get("format") == "long"
    desc = [story.get("description", story["title"].replace(" #shorts", ""))]
    if long and chapters(story, scenes):
        desc += ["", "Chapters:"] + chapters(story, scenes)
    desc += ["", "Sources:"] + [f"- {s}" for s in story["sources"]]
    if credits:
        desc += ["", "Images (Wikimedia Commons, free licenses):"] + [f"- {c}" for c in credits]
    if MUSIC_USED.get(story["slug"], "generated") not in ("generated", ""):
        desc += ["", f"Music: {MUSIC_USED[story['slug']]} (public domain recording, via Wikimedia Commons)"]
    desc += ["", "No narration. Story and animation made with AI assistance." if story.get("silent") else
             "Narration: AI voice. Script researched and written with AI assistance and checked against the sources above."]
    desc += ["", "#shorts"] if not long else ["", " ".join(story.get("hashtags", []))]
    (out_dir / "description.txt").write_text("\n".join(desc))
    return {"path": str(path), "title": story["title"], "channel": story["channel"], "credits": credits,
            "missing_images": [s.visual.get("queries", [""])[0] for s in scenes if s.visual["type"] == "photo" and not s.image],
            "seconds": round(sum(s.dur for s in scenes), 1), "description": str(out_dir / "description.txt"),
            "style": st, "format": "long" if long else "short", "silent": bool(story.get("silent")),
            "srt": str(out_dir / f"{story['slug']}.srt") if long else None}


def preview(src: Path, max_mb: float) -> Path:
    """A smaller copy that fits the bot's upload limit, for watching in Telegram."""
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                                capture_output=True, text=True, check=True).stdout.strip() or 1)
    kbps = max(250, int(max_mb * 8 * 1024 * 0.92 / secs) - 64)
    out = src.with_name(src.stem + "_preview.mp4")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-vf", "scale=-2:540",
                    "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k",
                    "-bufsize", f"{kbps * 2}k", "-c:a", "aac", "-b:a", "64k", str(out)], check=True)
    return out


def send(settings, res: dict, client=None) -> None:
    from ..publish.telegram import _client
    c = _client(settings, client)
    ch = CHANNELS[res["channel"]]
    chat = settings.telegram_approver_chat_id
    kind = "long video" if res.get("format") == "long" else "Short"
    mins = f"{res['seconds'] / 60:.1f} min" if res.get("format") == "long" else f"{res['seconds']} s"
    cap = (f"🎬 {ch['name']} {ch['sub'].title()}: {kind} ({mins})\n{res['title']}\n"
           f"{'No voice (silent film).' if res.get('silent') else 'Voice: ' + ch['voice'] + '.'} Review only, nothing is uploaded.")
    path = Path(res["path"]); limit = settings.telegram_max_upload_mb - 1
    size = path.stat().st_size / 1024 / 1024
    if size <= limit:
        with open(path, "rb") as fh:
            c.call("sendVideo", files={"video": (path.name, fh)}, chat_id=chat, caption=cap[:1024], supports_streaming=True)
        if res.get("format") == "long":
            with open(path, "rb") as fh:
                c.call("sendDocument", files={"document": (path.name, fh)}, chat_id=chat,
                       caption="Full-quality file for upload (save it: ⋮ → Save to Downloads).")
    else:
        pv = preview(path, limit)
        with open(pv, "rb") as fh:
            c.call("sendVideo", files={"video": (pv.name, fh)}, chat_id=chat, supports_streaming=True,
                   caption=(cap + f"\n\nPreview (540p). The full file is {size:.0f} MB, above this bot's "
                            f"{settings.telegram_max_upload_mb} MB limit; it stays on the server at {path}.")[:1024])
    if res.get("srt") and Path(res["srt"]).exists() and Path(res["srt"]).stat().st_size > 0:
        with open(res["srt"], "rb") as fh:
            c.call("sendDocument", files={"document": (Path(res["srt"]).name, fh)}, chat_id=chat,
                   caption="Subtitles (English). YouTube Studio → Subtitles → Upload file → With timing.")
    if res.get("thumb") and Path(res["thumb"]).exists():
        with open(res["thumb"], "rb") as fh:
            c.call("sendPhoto", files={"photo": (Path(res["thumb"]).name, fh)}, chat_id=chat, caption="Thumbnail")
    c.call("sendMessage", chat_id=settings.telegram_approver_chat_id,
           text=("Description for upload:\n\n" + Path(res["description"]).read_text())[:4000])


__all__ = ["build", "send", "chunks", "chapters", "use_canvas", "CHANNELS", "load_story"]
