"""Documentary editor: one clip per storyboard scene (stock / real screen / concept diagram / title / stat), cut to
the exact length of its narration, then joined with the voice. Long video: 1920x1080 30 fps + an .srt for YouTube's
captions. Shorts: 1080x1920 cut from the clean master with big burned captions. Thumbnails: 1280x720."""
from __future__ import annotations

import json
import math
import subprocess
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
BG = (12, 17, 28)
PANEL = (22, 30, 46)
INK = (240, 244, 250)
MUTED = (150, 162, 182)
ACCENT = (45, 212, 191)
WARN = (251, 146, 60)
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def probe_duration(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=f) <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def backdrop(w: int = W, h: int = H) -> Image.Image:
    """Dark studio gradient with a soft accent glow (drawn once per size)."""
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    base = np.array(BG, np.float32)
    glow = np.exp(-(((x - 0.82) / 0.35) ** 2 + ((y - 0.15) / 0.45) ** 2))[..., None] * np.array([10, 40, 40])
    img = np.clip(base + glow + (y[..., None] * 8), 0, 255).astype(np.uint8)
    return Image.fromarray(np.broadcast_to(img, (h, w, 3)).copy())


# -- scene clips -----------------------------------------------------------------------------------------------
def lower_third(text: str, dst: Path) -> Path:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(46)
    tw = d.textlength(text, font=f)
    x0, y0 = 96, H - 210
    d.rounded_rectangle((x0, y0, x0 + tw + 64, y0 + 86), 14, fill=(10, 14, 24, 215))
    d.rectangle((x0, y0, x0 + 8, y0 + 86), fill=ACCENT + (255,))
    d.text((x0 + 36, y0 + 43), text, font=f, fill=INK + (255,), anchor="lm")
    img.save(dst)
    return dst


def _camera_vf(camera: str, d: float) -> str:
    if camera == "slow_push":
        return (f"scale=w='2112*(1+0.07*t/{d:.3f})':h=-2:eval=frame,crop={W}:{H}")
    if camera in ("pan_left", "pan_right"):
        x = f"(iw-{W})*t/{d:.3f}" if camera == "pan_right" else f"(iw-{W})*(1-t/{d:.3f})"
        return f"scale=2208:-2,crop={W}:{H}:x='{x}':y='(ih-{H})/2'"
    return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"


def stock_clip(src: Path, d: float, camera: str, text: str, dst: Path) -> Path:
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},"
          f"{_camera_vf(camera, d)},eq=contrast=1.06:saturation=0.86:brightness=-0.03,vignette=PI/5,"
          f"fade=in:st=0:d=0.25")
    if text:
        lt = lower_third(text, dst.with_suffix(".lt.png"))
        ff("-stream_loop", "-1", "-i", str(src), "-loop", "1", "-i", str(lt), "-t", f"{d:.3f}",
           "-filter_complex", f"[0:v]{vf}[v];[1:v]format=rgba,fade=in:st=0.4:d=0.4:alpha=1[t];"
                              f"[v][t]overlay=0:0:shortest=1", "-an", *ENC, str(dst))
    else:
        ff("-stream_loop", "-1", "-i", str(src), "-t", f"{d:.3f}", "-vf", vf, "-an", *ENC, str(dst))
    return dst


def screen_clip(src: Path, start: float, d: float, camera: str, text: str, dst: Path, frame_bg: Path) -> Path:
    """The real recording as a framed window on the studio backdrop (subtle push-in on request)."""
    sw, sh = 1728, 972
    push = f",scale=w='{sw}*(1+0.05*t/{d:.3f})':h=-2:eval=frame,crop={sw}:{sh}" if camera == "slow_push" else ""
    chain = (f"[0:v]trim=start={start:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={d:.3f},"
             f"trim=duration={d:.3f},scale={sw}:{sh}{push}[s];"
             f"[1:v][s]overlay=(W-w)/2:(H-h)/2-12:shortest=1,fps={FPS},fade=in:st=0:d=0.2[v]")
    inputs = ["-i", str(src), "-loop", "1", "-t", f"{d:.3f}", "-i", str(frame_bg)]
    if text:
        lt = lower_third(text, dst.with_suffix(".lt.png"))
        inputs += ["-loop", "1", "-t", f"{d:.3f}", "-i", str(lt)]
        chain += ";[2:v]format=rgba,fade=in:st=0.4:d=0.4:alpha=1[t];[v][t]overlay=0:0[v2]"
        out = "[v2]"
    else:
        out = "[v]"
    ff(*inputs, "-filter_complex", chain, "-map", out, "-t", f"{d:.3f}", "-an", *ENC, str(dst))
    return dst


def screen_frame_bg(dst: Path) -> Path:
    img = backdrop()
    d = ImageDraw.Draw(img, "RGBA")
    sw, sh = 1728, 972
    x0, y0 = (W - sw) // 2, (H - sh) // 2 - 12
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x0 - 6, y0 + 10, x0 + sw + 6, y0 + sh + 22), 18, fill=(0, 0, 0, 170))
    img = Image.alpha_composite(img.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.text((x0, y0 + sh + 34), "REAL SCREEN RECORDING  ·  n8n self-hosted", font=font(24, False), fill=MUTED)
    img.convert("RGB").save(dst)
    return dst


def _pipe_frames(frames, d: float, dst: Path) -> Path:
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-t", f"{d:.3f}", "-an", *ENC, str(dst)], stdin=subprocess.PIPE)
    for fr in frames:
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("ffmpeg failed on a generated scene")
    return dst


def diagram_clip(nodes: list[str], d: float, text: str, dst: Path) -> Path:
    """Concept diagram (labelled as such): boxes appear left to right, a pulse travels the arrows."""
    nodes = [n for n in nodes if n.strip()][:5] or ["Input", "AI", "Output"]
    base = backdrop()
    bd = ImageDraw.Draw(base)
    if text:
        bd.text((W // 2, 170), text, font=font(58), fill=INK, anchor="mm")
    bd.text((W - 60, H - 50), "CONCEPT DIAGRAM", font=font(22, False), fill=MUTED, anchor="rm")
    n = len(nodes)
    bw, bh = (380, 190) if n <= 4 else (310, 170)
    gap = (W - 240 - bw * n) / max(1, n - 1)
    boxes = [(120 + i * (bw + gap), H // 2 - bh // 2 + 30) for i in range(n)]
    f = font(36 if n <= 4 else 30)
    reveal = min(0.55 * d, 0.9 * n)
    frames_n = int(math.ceil(d * FPS))

    def frame(i: int):
        t = i / FPS
        img = base.copy()
        dr = ImageDraw.Draw(img)
        for k, (x, y) in enumerate(boxes):
            a = max(0.0, min(1.0, (t - k * reveal / n) / 0.35))
            if a <= 0:
                continue
            if k:
                px = boxes[k - 1][0] + bw
                dr.line((px + 12, y + bh / 2, px + 12 + (x - px - 24) * a, y + bh / 2), fill=ACCENT, width=5)
                if a >= 1:
                    dr.polygon([(x - 12, y + bh / 2), (x - 30, y + bh / 2 - 11), (x - 30, y + bh / 2 + 11)],
                               fill=ACCENT)
            col = tuple(int(PANEL[c] * a + BG[c] * (1 - a)) for c in range(3))
            off = int((1 - a) * 24)
            dr.rounded_rectangle((x, y + off, x + bw, y + bh + off), 20, fill=col,
                                 outline=tuple(int(ACCENT[c] * a) for c in range(3)), width=3)
            lines = wrap(dr, nodes[k], f, bw - 40)[:3]
            for j, ln in enumerate(lines):
                dr.text((x + bw / 2, y + off + bh / 2 + (j - (len(lines) - 1) / 2) * 44), ln, font=f,
                        fill=tuple(int(INK[c] * a + BG[c] * (1 - a)) for c in range(3)), anchor="mm")
        if t > reveal + 0.3 and n > 1:                    # pulse dot travelling the chain
            u = ((t - reveal) % 2.4) / 2.4 * (n - 1)
            k = int(u)
            fr = u - k
            x0 = boxes[k][0] + bw + 12
            x1 = boxes[k + 1][0] - 12
            cx, cy = x0 + (x1 - x0) * fr, boxes[k][1] + bh / 2
            dr.ellipse((cx - 11, cy - 11, cx + 11, cy + 11), fill=(255, 255, 255))
        return np.asarray(img)
    return _pipe_frames((frame(i) for i in range(frames_n)), d, dst)


def card_png(kind: str, text: str, sub: str, dst: Path, foot: str = "") -> Path:
    img = backdrop()
    d = ImageDraw.Draw(img)
    if kind == "stat":
        f = font(150)
        d.text((W // 2, H // 2 - 70), text, font=f, fill=ACCENT, anchor="mm")
        for j, ln in enumerate(wrap(d, sub, font(48, False), 1400)[:3]):
            d.text((W // 2, H // 2 + 80 + j * 62), ln, font=font(48, False), fill=INK, anchor="mm")
        if foot:
            d.text((W // 2, H - 90), foot, font=font(28, False), fill=MUTED, anchor="mm")
    else:
        lines = wrap(d, text, font(96), 1500)[:3]
        for j, ln in enumerate(lines):
            d.text((W // 2, H // 2 + (j - (len(lines) - 1) / 2) * 116), ln, font=font(96), fill=INK, anchor="mm")
        yb = H // 2 + (len(lines) / 2) * 116 + 20
        d.rectangle((W // 2 - 90, yb, W // 2 + 90, yb + 8), fill=ACCENT)
        if sub:
            d.text((W // 2, yb + 70), sub, font=font(38, False), fill=MUTED, anchor="mm")
    img.save(dst)
    return dst


def card_clip(png: Path, d: float, dst: Path) -> Path:
    ff("-loop", "1", "-i", str(png), "-t", f"{d:.3f}", "-vf",
       f"scale=w='{W}*(1+0.03*t/{d:.3f})':h=-2:eval=frame,crop={W}:{H},fps={FPS},fade=in:st=0:d=0.35",
       "-an", *ENC, str(dst))
    return dst


# -- audio / subtitles ---------------------------------------------------------------------------------------
def write_wav(audio: np.ndarray, sr: int, dst: Path) -> Path:
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return dst


def _ts(t: float, sep: str = ",") -> str:
    h, rem = divmod(max(0.0, t), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int(round((s - int(s)) * 1000)):03d}"


def chunk_caption(text: str, max_words: int) -> list[str]:
    w = text.split()
    return [" ".join(w[i:i + max_words]) for i in range(0, len(w), max_words)] or [text]


def srt(cues: list[tuple[float, float, str]]) -> str:
    return "\n".join(f"{i}\n{_ts(a)} --> {_ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1))


def ass(cues: list[tuple[float, float, str]], w: int, h: int, size: int, margin_v: int) -> str:
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\n\n[V4+ Styles]\nFormat: Name, Fontname, "
            "Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, "
            "Encoding\nStyle: C,DejaVu Sans,%d,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,"
            "0,2,60,60,%d,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, "
            "Text\n") % (w, h, size, margin_v)

    def t(x):
        return _ts(x, ".")[:-1]
    return head + "".join(f"Dialogue: 0,{t(a)},{t(b)},C,,0,0,0,,{x}\n" for a, b, x in cues)


# -- thumbnails ----------------------------------------------------------------------------------------------
def thumbnail(text: str, uses: str, shot: Path | None, dst: Path, stat_line: str = "") -> Path:
    tw, th = 1280, 720
    img = backdrop(tw, th).convert("RGBA")
    if shot and shot.exists():
        s = Image.open(shot).convert("RGB")
        s = s.crop((int(s.width * 0.12), int(s.height * 0.18), int(s.width * 0.88), int(s.height * 0.78)))
        if uses == "screenshot":
            k = max(tw / s.width, th / s.height)            # cover the whole thumbnail
            s = s.resize((int(s.width * k) + 1, int(s.height * k) + 1))
            img.paste(s.crop(((s.width - tw) // 2, (s.height - th) // 2, (s.width - tw) // 2 + tw,
                              (s.height - th) // 2 + th)), (0, 0))
            grad = Image.new("L", (tw, th))
            gd = ImageDraw.Draw(grad)
            for x in range(tw):
                gd.line((x, 0, x, th), fill=int(235 * max(0.0, 1 - x / (tw * 0.75))))
            img = Image.composite(Image.new("RGBA", (tw, th), BG + (255,)), img, grad)
        else:
            s = s.resize((560, int(560 * s.height / s.width)))
            card = Image.new("RGBA", (s.width + 16, s.height + 16), ACCENT + (255,))
            card.paste(s, (8, 8))
            card = card.rotate(-4, expand=True, resample=Image.BICUBIC)
            img.alpha_composite(card, (tw - card.width - 40, (th - card.height) // 2))
    d = ImageDraw.Draw(img)
    words = text.upper()
    size = 120
    while size > 60:
        lines = wrap(d, words, font(size), 640 if uses == "stat" else 700)
        if len(lines) <= 3:
            break
        size -= 8
    y = th / 2 - (len(lines) - 1) * size * 0.55
    for j, ln in enumerate(lines):
        d.text((60, y + j * size * 1.08), ln, font=font(size), fill=INK if j < len(lines) - 1 else ACCENT,
               anchor="lm", stroke_width=4, stroke_fill=(0, 0, 0))
    if stat_line:
        d.text((60, th - 60), stat_line, font=font(30, False), fill=MUTED, anchor="lm")
    img.convert("RGB").save(dst, quality=92)
    return dst


@dataclass
class Timeline:
    scenes: list[dict] = field(default_factory=list)      # n, start, dur, clip, cues(rel)

    def span(self, ns: list[int]) -> tuple[float, float]:
        sel = [s for s in self.scenes if s["n"] in ns]
        return sel[0]["start"], sel[-1]["start"] + sel[-1]["dur"]


def concat(clips: list[Path], audio: Path, dst: Path, workdir: Path) -> Path:
    lst = workdir / "concat.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    ff("-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio), "-map", "0:v", "-map", "1:a",
       "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
       "-shortest", "-movflags", "+faststart", str(dst))
    return dst


def short_own(clips: list[Path], wav: Path, cues: list[tuple[float, float, str]], hook: str, dst: Path,
              workdir: Path) -> Path:
    """An independent Short: its own voice over re-used scene visuals (looped if the voice runs longer)."""
    d = min(probe_duration(wav), 59.0)
    lst = workdir / f"{dst.stem}_v.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    visual = workdir / f"{dst.stem}_visual.mp4"
    ff("-stream_loop", "-1", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav), "-t", f"{d:.3f}",
       "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", str(visual))
    return short_clip(visual, 0.0, d, cues, hook, dst, workdir)


def short_clip(master: Path, start: float, end: float, cues: list[tuple[float, float, str]], hook: str,
               dst: Path, workdir: Path) -> Path:
    d = min(end - start, 59.0)
    a = workdir / f"{dst.stem}.ass"
    a.write_text(ass([(max(0, x - start), min(d, y - start), t) for x, y, t in cues if y > start and x < start + d],
                     1080, 1920, 74, 520))
    hook_png = workdir / f"{dst.stem}_hook.png"
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    lines = wrap(dr, hook.upper(), font(92), 960)[:3]
    for j, ln in enumerate(lines):
        dr.text((540, 330 + j * 104), ln, font=font(92), fill=INK, anchor="mm", stroke_width=6,
                stroke_fill=(0, 0, 0))
    img.save(hook_png)
    fc = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
          "gblur=sigma=28,eq=brightness=-0.18[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2-60[v];"
          f"[1:v]format=rgba,fade=out:st=2.2:d=0.4:alpha=1[h];[v][h]overlay=0:0:enable='lte(t,2.6)'[v2];"
          f"[v2]ass='{a}'[out]")
    ff("-ss", f"{start:.3f}", "-t", f"{d:.3f}", "-i", str(master), "-loop", "1", "-t", f"{d:.3f}", "-i",
       str(hook_png), "-filter_complex", fc, "-map", "[out]", "-map", "0:a", *ENC, "-c:a", "aac", "-b:a", "160k",
       "-movflags", "+faststart", str(dst))
    return dst


def save_json(obj, p: Path) -> Path:
    p.write_text(json.dumps(obj, indent=2, default=str))
    return p
