"""Max's outfit of the video: same Max (face, glasses, hair, coin pin, proportions), a different sweater color in
each video so the channel doesn't look identical every time. Free: the saved pose cutouts are recolored in code
(no new image generation); the AI scene prompts name the same color; the vector doodle Max uses it too.

The color is fixed per video (from its job id), so the thumbnail, cover and every scene match."""
from __future__ import annotations

import zlib
import numpy as np
from PIL import Image

OUTFITS = (                                   # (name used in prompts, RGB)
    ("deep green", (31, 138, 76)),
    ("navy blue", (36, 62, 122)),
    ("burgundy red", (142, 32, 48)),
    ("mustard yellow", (212, 158, 32)),
    ("royal purple", (96, 56, 150)),
    ("teal", (18, 126, 128)),
    ("charcoal grey", (72, 74, 80)),
    ("burnt orange", (204, 96, 32)),
)
_STATE = {"i": 0}                            # process-wide (render worker threads see it too)


def for_job(job_id: str) -> int:
    return zlib.crc32((job_id or "").encode()) % len(OUTFITS)


def use(job_id: str) -> int:
    """Set the outfit for the video being made now (thumbnail, cover and scenes all read it)."""
    i = for_job(job_id)
    _STATE["i"] = i
    return i


def current() -> tuple[str, tuple[int, int, int]]:
    return OUTFITS[_STATE["i"]]


def is_default() -> bool:
    return _STATE["i"] == 0


def darker(rgb, f: float = 0.72) -> tuple[int, int, int]:
    return tuple(int(c * f) for c in rgb)


def recolor(img: Image.Image, idx: int | None = None) -> Image.Image:
    """The green sweater pixels of a Max cutout turned into the outfit color (shading kept)."""
    i = _STATE["i"] if idx is None else idx
    if i == 0:
        return img
    rgba = np.asarray(img.convert("RGBA"), dtype=np.float32)
    rgb = rgba[..., :3] / 255.0
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn + 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    hue = np.where(mx == g, 60 * ((b - r) / d) + 120, np.where(mx == r, 60 * (((g - b) / d) % 6), 60 * ((r - g) / d) + 240))
    sat = d / (mx + 1e-6)
    mask = (hue > 95) & (hue < 185) & (sat > 0.28) & (mx > 0.12) & (rgba[..., 3] > 0)
    if not mask.any():
        return img
    shade = (mx / max(float(np.percentile(mx[mask], 90)), 1e-3)).clip(0.25, 1.15)   # keep the cel shading
    target = np.array(OUTFITS[i][1], dtype=np.float32)
    out = rgba.copy()
    out[..., :3][mask] = (target[None, :] * shade[mask][:, None]).clip(0, 255)
    return Image.fromarray(out.astype(np.uint8), "RGBA")


def prompt_note() -> str:
    """Added to every AI scene prompt with Max when the outfit is not the default green."""
    if is_default():
        return ""
    name = current()[0]
    return (f" IMPORTANT: in this video Max wears a {name} crew-neck sweater instead of the green one (same gold coin "
            f"pin, same face, glasses, hair, trousers, shoes and proportions as the reference sheet).")


__all__ = ["OUTFITS", "use", "current", "recolor", "prompt_note", "for_job", "is_default", "darker"]
