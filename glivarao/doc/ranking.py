"""Ranking videos ("Big Mac price in 20 countries"): bars rise one by one, cheapest first, the #1 last.

No voice and no AI images: every frame is drawn here, so a video costs ~$0 (only the music is fetched).
Story format (JSON in doc/stories/):
  {"channel": "money", "slug": "...", "format": "ranking", "orient": "long" | "short",
   "title": "...", "description": "...", "label": "PRICE OF ONE BIG MAC (US$)",
   "intro": ["What does a Big Mac", "cost around the world?"], "outro": "Where does your country rank?",
   "prefix": "$", "decimals": 2, "highlight": "United States",
   "items": [{"name": "Switzerland", "code": "CH", "value": 9.04}, ...],
   "source_line": "Source: The Economist Big Mac Index, July 2026", "sources": [...], "hashtags": [...]}
"""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import music
from .short import CHANNELS, FPS, SR, ease, font

GOLD = (242, 169, 59)
INK = (236, 240, 236)
DIM = (150, 165, 155)


def _sizes(orient: str) -> tuple[int, int]:
    return (1920, 1080) if orient == "long" else (1080, 1920)


def timeline(story: dict) -> dict:
    """When each thing happens (seconds)."""
    long = story.get("orient", "long") == "long"
    n = len(story["items"])
    intro = 3.2 if long else 2.2
    per = story.get("per_item") or ((110 - intro) / n if long else min(2.6, 30 / n))   # long ~2 min, Short ~35 s
    per = max(1.6, min(6.0, per))
    t_end = intro + per * n
    outro = 6.0 if long else 4.0
    return {"intro": intro, "per": per, "reveal_end": t_end, "total": t_end + outro, "outro": outro}


def _background(w: int, h: int, bg: tuple) -> Image.Image:
    y = np.linspace(0, 1, h)[:, None, None]
    top = np.array(bg, float) * 1.6 + 6
    bot = np.array(bg, float) * 0.6
    arr = (top * (1 - y) + bot * y) * np.ones((1, w, 1))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(img, "RGBA")
    step = 90 if w > h else 80
    for x in range(0, w, step):
        d.line([(x, 0), (x, h)], fill=(255, 255, 255, 7))
    for yy in range(0, h, step):
        d.line([(0, yy), (w, yy)], fill=(255, 255, 255, 7))
    return img


def _fmt(v: float, story: dict) -> str:
    dec = story.get("decimals", 2)
    return f"{story.get('prefix', '$')}{v:,.{dec}f}{story.get('suffix', '')}"


class Painter:
    def __init__(self, story: dict):
        self.s = story
        self.long = story.get("orient", "long") == "long"
        self.W, self.H = _sizes(story.get("orient", "long"))
        ch = CHANNELS.get(story["channel"], CHANNELS["money"])
        self.accent = tuple(ch["accent"])
        self.bg = _background(self.W, self.H, ch["bg"])
        self.items = sorted(story["items"], key=lambda it: it["value"])        # cheapest first, #1 last
        self.vmax = max(it["value"] for it in self.items)
        self.tl = timeline(story)
        L = self.long
        self.base_y = int(self.H * (0.78 if L else 0.70))
        self.top_y = int(self.H * (0.22 if L else 0.24))
        self.bw_follow = 150 if L else 190
        self.gap_follow = 46 if L else 54
        self.f_val = font("InterDisplay-Black.otf", 46 if L else 58)
        self.f_rank = font("Inter-Bold.otf", 26 if L else 32)
        self.f_name = font("Inter-SemiBold.otf", 28 if L else 34)
        self.f_code = font("Inter-ExtraBold.otf", 26 if L else 32)
        self.f_label = font("Inter-ExtraBold.otf", 40 if L else 46)
        self.f_small = font("Inter-Medium.otf", 24 if L else 30)
        self.f_big = font("InterDisplay-Black.otf", 96 if L else 104)
        self.f_mid = font("Inter-ExtraBold.otf", 54 if L else 62)

    # layout: bar i sits at x = i*(bw+gap) in "world" space; the camera slides so the newest bar stays in view
    def _layout(self, t: float) -> tuple[float, float, float]:
        n = len(self.items)
        tl = self.tl
        k = (t - tl["intro"]) / tl["per"]                                         # how many bars are out
        bw, gap = self.bw_follow, self.gap_follow
        span = bw + gap
        target = max(0.0, k * span - self.W * 0.62)
        fit_bw = (self.W * 0.92) / n * 0.72
        fit_gap = (self.W * 0.92) / n * 0.28
        z = ease((t - tl["reveal_end"] - 0.6) / 1.4) if t > tl["reveal_end"] + 0.6 else 0.0   # outro: zoom out to all
        bw = bw + (fit_bw - bw) * z
        gap = gap + (fit_gap - gap) * z
        cx = target * (1 - z) - (self.W * 0.04) * z
        return bw, gap, cx

    def _bar(self, d, x0, bw, h, color, it, rank, grow, zoomed):
        y1 = self.base_y
        y0 = y1 - h * grow
        r = int(min(18, bw * 0.15))
        d.rounded_rectangle([x0, y0, x0 + bw, y1], radius=r, fill=color + (255,))
        d.rounded_rectangle([x0, y0, x0 + bw * 0.32, y1], radius=r, fill=(255, 255, 255, 28))   # soft shine
        if zoomed < 0.5 or bw > 60:
            v = it["value"] * ease(grow)
            f = self.f_val if bw > 90 else self.f_rank
            d.text((x0 + bw / 2, y0 - 14), _fmt(v, self.s), font=f, fill=INK, anchor="md",
                   stroke_width=3, stroke_fill=(0, 0, 0))
            if bw > 90:
                d.text((x0 + bw / 2, y0 - 14 - f.size - 6), f"#{rank}", font=self.f_rank, fill=DIM, anchor="md")
        # the country under the bar: a 2-letter badge and the name
        cy = y1 + (22 if self.long else 26)
        fc = self.f_code if bw > 60 else self.f_small
        tw = d.textlength(it["code"], font=fc)
        pad = 12 if bw > 60 else 6
        d.rounded_rectangle([x0 + bw / 2 - tw / 2 - pad, cy, x0 + bw / 2 + tw / 2 + pad, cy + fc.size + 14],
                            radius=10, fill=(255, 255, 255, 30), outline=color + (255,), width=2)
        d.text((x0 + bw / 2, cy + 7 + fc.size / 2), it["code"], font=fc, fill=INK, anchor="mm")
        if bw > 90:
            words = it["name"].split()
            lines = [" ".join(words)] if d.textlength(it["name"], font=self.f_name) < bw + 40 else \
                [" ".join(words[: max(1, len(words) // 2)]), " ".join(words[max(1, len(words) // 2):])]
            for j, ln in enumerate(lines):
                d.text((x0 + bw / 2, cy + fc.size + 30 + j * (self.f_name.size + 4)), ln, font=self.f_name,
                       fill=INK, anchor="ma")

    def frame(self, t: float) -> Image.Image:
        img = self.bg.copy()
        d = ImageDraw.Draw(img, "RGBA")
        tl, n = self.tl, len(self.items)
        bw, gap, cx = self._layout(t)
        zoomed = ease((t - tl["reveal_end"] - 0.6) / 1.4) if t > tl["reveal_end"] + 0.6 else 0.0
        hmax = self.base_y - self.top_y
        d.line([(0, self.base_y), (self.W, self.base_y)], fill=(255, 255, 255, 60), width=3)
        for i, it in enumerate(self.items):
            t0 = tl["intro"] + i * tl["per"]
            if t < t0:
                break
            grow = ease((t - t0) / min(0.9, tl["per"] * 0.5))
            x0 = 60 + i * (bw + gap) - cx
            if x0 > self.W or x0 + bw < 0:
                continue
            rank = n - i
            color = GOLD if (it["name"] == self.s.get("highlight") or rank == 1) else self.accent
            self._bar(d, x0, bw, hmax * it["value"] / self.vmax, color, it, rank, grow, zoomed)
        # header
        d.text((self.W / 2, int(self.H * (0.07 if self.long else 0.10))), self.s["label"], font=self.f_label,
               fill=INK, anchor="mm")
        d.text((self.W / 2, self.H - (34 if self.long else 120)), self.s.get("source_line", ""), font=self.f_small,
               fill=DIM, anchor="mm")
        # intro card
        if t < tl["intro"] + 0.4:
            a = 1.0 - ease((t - tl["intro"] + 0.2) / 0.6) if t > tl["intro"] - 0.2 else ease(t / 0.35)
            over = Image.new("RGBA", img.size, (0, 0, 0, int(200 * a)))
            img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
            d = ImageDraw.Draw(img, "RGBA")
            for j, ln in enumerate(self.s.get("intro", [])):
                d.text((self.W / 2, self.H * 0.44 + j * (self.f_big.size + 18)), ln, font=self.f_big if j == 0 else self.f_mid,
                       fill=(255, 255, 255, int(255 * a)), anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0, int(255 * a)))
        # #1 banner and outro question
        t1 = tl["intro"] + (n - 1) * tl["per"]
        if t > t1 + 0.9 and zoomed < 0.2:
            a = ease((t - t1 - 0.9) / 0.4)
            top = self.items[-1]
            txt = f"#1  {top['name'].upper()}  {_fmt(top['value'], self.s)}"
            d.rounded_rectangle([self.W / 2 - d.textlength(txt, font=self.f_mid) / 2 - 30, self.top_y - 150,
                                 self.W / 2 + d.textlength(txt, font=self.f_mid) / 2 + 30, self.top_y - 60],
                                radius=18, fill=GOLD + (int(235 * a),))
            d.text((self.W / 2, self.top_y - 105), txt, font=self.f_mid, fill=(20, 20, 20, int(255 * a)), anchor="mm")
        if zoomed > 0.6 and self.s.get("outro") and not getattr(self, "_thumb", False):
            a = ease((zoomed - 0.6) / 0.4)
            d.text((self.W / 2, self.top_y - 100), self.s["outro"], font=self.f_mid, fill=(255, 255, 255, int(255 * a)),
                   anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0, int(255 * a)))
        # fade in/out
        if t < 0.3 or t > tl["total"] - 0.5:
            k = min(1.0, t / 0.3) if t < 0.3 else max(0.0, (tl["total"] - t) / 0.5)
            img = Image.blend(Image.new("RGB", img.size, (0, 0, 0)), img, k)
        return img

    def thumbnail(self) -> Image.Image:
        """A free thumbnail: the whole chart on the right, the two extremes in huge type on the left."""
        self._thumb = True
        t = self.tl["total"] - 1.2          # chart fully zoomed out, outro text not shown yet
        img = self.frame(t).resize((1280, 720))
        d0 = ImageDraw.Draw(img)
        d0.rectangle([0, 0, 1280, 64], fill=(8, 14, 11))                  # hide the small header
        g = np.linspace(1, 0, 700)[None, :, None]
        shade = Image.fromarray((np.ones((720, 700, 1)) * g * 255).astype(np.uint8)[:, :, 0], "L")
        img.paste(Image.new("RGB", (700, 720), (6, 12, 9)), (0, 0), shade)
        d = ImageDraw.Draw(img, "RGBA")
        lo, hi = self.items[0], self.items[-1]
        big, lab = font("InterDisplay-Black.otf", 140), font("Inter-ExtraBold.otf", 50)
        top = font("Inter-ExtraBold.otf", 46)
        d.text((56, 40), self.s.get("thumb_top", "SAME BIG MAC."), font=top, fill=INK)
        d.text((50, 110), _fmt(hi["value"], self.s), font=big, fill=GOLD, stroke_width=5, stroke_fill=(0, 0, 0))
        d.text((58, 270), hi["name"].upper(), font=lab, fill=INK)
        d.text((50, 380), _fmt(lo["value"], self.s), font=big, fill=self.accent, stroke_width=5, stroke_fill=(0, 0, 0))
        d.text((58, 540), lo["name"].upper(), font=lab, fill=INK)
        return img

def _write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def build(settings, story: dict, offline: bool = False) -> dict:
    out = Path(settings.output_dir) / "doc" / story["channel"] / story["slug"]
    out.mkdir(parents=True, exist_ok=True)
    p = Painter(story)
    total = p.tl["total"]
    silent = out / "silent.mp4"
    ff = subprocess.Popen(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{p.W}x{p.H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "20", "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    for k in range(int(total * FPS)):
        ff.stdin.write(p.frame(k / FPS).tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg failed while drawing the ranking video")
    # music only: a public-domain orchestral recording, or the generated bed when none is found / offline
    hit = None if offline else music.from_commons(settings, story["channel"], total, story["slug"])
    track = hit[0] if hit else music.compose(total, style="low", seed=len(story["slug"]))
    n = int(total * SR)
    track = np.pad(track, (0, max(0, n - len(track))))[:n]
    mix = music.duck(track.astype(np.float32), np.zeros(n, np.float32)) * (0.85 / 0.32)
    wav = out / "music.wav"
    _write_wav(wav, mix)
    path = out / f"{story['slug']}.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(wav),
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=20", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-shortest", str(path)], check=True)
    silent.unlink(missing_ok=True); wav.unlink(missing_ok=True)
    thumb = None
    if story.get("orient", "long") == "long":
        thumb = out / "thumbnail_1.jpg"
        p.thumbnail().save(thumb, "JPEG", quality=92)
    long = story.get("orient", "long") == "long"
    desc = [story.get("description", story["title"]), "", "Sources:"] + [f"- {s}" for s in story.get("sources", [])]
    if hit:
        desc += ["", f"Music: {hit[1]} (public domain recording, via Wikimedia Commons)"]
    desc += ["", "No narration. Data checked against the sources above; chart made with AI assistance."]
    desc += ["", " ".join(story.get("hashtags", [])) + ("" if long else " #shorts")]
    (out / "description.txt").write_text("\n".join(desc))
    return {"path": str(path), "title": story["title"], "channel": story["channel"], "credits": [],
            "missing_images": [], "seconds": round(total, 1), "description": str(out / "description.txt"),
            "style": None, "format": "long" if long else "short", "silent": True, "srt": None,
            "thumb": str(thumb) if thumb else None}
