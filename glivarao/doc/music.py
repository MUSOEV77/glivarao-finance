"""Original background music, generated note by note (no samples, no licences, no Content ID claims).

The earlier bed was a 49 Hz drone: real, but below what phone speakers can play, so on a phone the videos
sounded music-less. This makes actual music in the range phones reproduce (roughly 150 Hz to 4 kHz):
  - a warm pad playing a minor chord progression (detuned saw voices, soft low-pass, simple reverb)
  - a plucked arpeggio on eighth notes, a bass line, a soft kick (and hats for the tense style)
  - automatic ducking: the music dips under the narrator and rises in the pauses
Every video gets its own key, tempo, progression and arrangement from its style, so tracks don't repeat.
"""
from __future__ import annotations

import numpy as np

SR = 24_000
PROGRESSIONS = {                                   # scale degrees (semitones from the key root) of minor chords
    "low": [(0, 3, 7), (8, 12, 15), (3, 7, 10), (10, 14, 17)],      # i  VI  III VII  (documentary, sombre)
    "mid": [(0, 3, 7), (5, 8, 12), (8, 12, 15), (7, 11, 14)],       # i  iv  VI  V    (story, building)
    "pulse": [(0, 3, 7), (0, 3, 7), (8, 12, 15), (7, 10, 14)],      # i  i   VI  v    (tense, investigative)
}
TEMPO = {"low": 72, "mid": 84, "pulse": 100}


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _lowpass(x: np.ndarray, cutoff: float) -> np.ndarray:
    """Gentle FFT low-pass (smooth roll-off, no ringing)."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    spec *= 1 / (1 + (f / cutoff) ** 4)
    return np.fft.irfft(spec, n=len(x)).astype(np.float32)


def _saw(freq: float, n: int, phase: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return (2 * ((t * freq + phase) % 1.0) - 1).astype(np.float32)


def _reverb(x: np.ndarray, mix: float = 0.3) -> np.ndarray:
    """Three feedback delays (a cheap room), applied block by block so it stays fast on long videos."""
    out = x.copy()
    for ms, g in ((47, 0.45), (71, 0.38), (113, 0.32)):
        d = int(SR * ms / 1000); y = x.copy()
        for i in range(d, len(y), d):
            y[i:i + d] += g * y[i - d:i][: len(y[i:i + d])]
        out += mix * y / 3
    return out


def _env(n: int, a: float, r: float) -> np.ndarray:
    e = np.ones(n, np.float32)
    na, nr = min(n, int(a * SR)), min(n, int(r * SR))
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def compose(seconds: float, style: str = "low", key: int = 57, seed: int = 0, tense: bool = False) -> np.ndarray:
    """A loopable track of the requested length. key: MIDI root (57 = A3)."""
    rng = np.random.default_rng(seed)
    bpm = TEMPO[style] + int(rng.integers(-4, 5))
    beat = 60 / bpm
    bar = 4 * beat
    prog = PROGRESSIONS[style]
    n = int(seconds * SR) + SR
    pad = np.zeros(n, np.float32); arp = np.zeros(n, np.float32)
    bass = np.zeros(n, np.float32); drums = np.zeros(n, np.float32)
    bars = int(np.ceil(seconds / bar)) + 1
    pattern = rng.permutation([0, 1, 2, 1, 2, 0, 2, 1])               # arpeggio order, different per video
    for b in range(bars):
        chord = prog[b % len(prog)]
        s0 = int(b * bar * SR); L = int(bar * SR)
        if s0 >= n:
            break
        L = min(L, n - s0)
        # pad: each chord note, three detuned saws, soft attack and release
        for deg in chord:
            f = _hz(key + deg)
            v = sum(_saw(f * (1 + det), L, rng.random()) for det in (-0.004, 0.0, 0.005)) / 3
            pad[s0:s0 + L] += v * _env(L, 0.6, 0.5) * 0.22
        # bass: root an octave down on beats 1 and 3
        for k in (0, 2):
            p0 = s0 + int(k * beat * SR); pl = min(int(beat * 1.8 * SR), n - p0)
            if pl > 0:
                t = np.arange(pl) / SR; f = _hz(key - 12 + chord[0])
                bass[p0:p0 + pl] += (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 2.2) * 0.5
        # arpeggio: plucked eighth notes an octave up (enters after the first 2 bars)
        if b >= 2:
            for k in range(8):
                p0 = s0 + int(k * beat / 2 * SR); pl = min(int(0.45 * SR), n - p0)
                if pl <= 0:
                    continue
                t = np.arange(pl) / SR
                f = _hz(key + 12 + chord[pattern[k] % 3])
                tone = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(6 * np.pi * f * t)
                arp[p0:p0 + pl] += tone * np.exp(-t * 7) * (0.22 if k % 2 == 0 else 0.15)
        # drums: soft kick on 1 and 3 from bar 4; hats on eighths for the tense style
        if b >= 4:
            for k in (0, 2):
                p0 = s0 + int(k * beat * SR); pl = min(int(0.3 * SR), n - p0)
                if pl > 0:
                    t = np.arange(pl) / SR
                    drums[p0:p0 + pl] += np.sin(2 * np.pi * (55 + 90 * np.exp(-t * 30)) * t) * np.exp(-t * 12) * 0.55
            if tense:
                for k in range(8):
                    p0 = s0 + int(k * beat / 2 * SR); pl = min(int(0.04 * SR), n - p0)
                    if pl > 0:
                        drums[p0:p0 + pl] += rng.normal(0, 1, pl).astype(np.float32) * np.exp(-np.arange(pl) / SR * 120) * (0.10 if k % 2 else 0.06)
    pad = _reverb(_lowpass(pad, 1400), 0.35)
    arp = _reverb(_lowpass(arp, 3200), 0.25)
    hats = drums - _lowpass(drums, 5000)
    track = pad * 0.9 + arp * 0.7          # owner: no kick drum / pulsing bass ("like a disco"), only pad + arp
    track = track[: int(seconds * SR)]
    fade = min(len(track) // 4, int(2.5 * SR))
    if fade:
        track[:fade] *= np.linspace(0, 1, fade); track[-fade:] *= np.linspace(1, 0, fade)
    peak = float(np.abs(track).max()) or 1.0
    return (track / peak * 0.9).astype(np.float32)


def duck(music: np.ndarray, voice: np.ndarray, low: float = 0.32, high: float = 0.6) -> np.ndarray:
    """Music under the voice at ONE steady level. No swell in the pauses between sentences (with orchestral
    pieces that swell sounded like a drum hit, 'like a tandoor'), and no bass below ~140 Hz (timpani and
    double basses boomed under the voice). Only a 1.5 s fade-in and a 2 s fade-out."""
    n = min(len(music), len(voice))
    m = music[:n].astype(np.float32)
    try:
        from scipy.signal import butter, sosfiltfilt
        m = sosfiltfilt(butter(4, 140, "highpass", fs=SR, output="sos"), m).astype(np.float32)
    except Exception:
        pass
    # tame loud orchestral hits: slow peak limiter (gain follows a 0.8 s RMS, never jumps)
    win = int(0.1 * SR); pad = (-n) % win
    rms = np.sqrt(np.pad(m * m, (0, pad)).reshape(-1, win).mean(axis=1) + 1e-9)
    target = float(np.median(rms)) or 1e-3
    g = np.minimum(1.0, (target * 1.4) / rms)
    k = 8; g = np.convolve(np.pad(g, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
    g = np.interp(np.arange(n), (np.arange(len(g)) + 0.5) * win, g).astype(np.float32)
    env = np.ones(n, np.float32)
    fi, fo = min(int(1.5 * SR), n // 3), min(int(2.0 * SR), n // 3)
    env[:fi] = np.linspace(0, 1, fi); env[n - fo:] = np.linspace(1, 0, fo)
    return m * g * env * low


# Free public-domain recordings on Wikimedia Commons (Musopen and others): moody piano for the documentaries.
# (query, words the file title must contain). Picked per video; the generated track is the fallback.
PD_PIECES = {   # ORCHESTRA only, energetic or hopeful (owner: no piano at all, no "funeral" music)
    "boardroom": [("Grieg In the Hall of the Mountain King", ["mountain king", "hall of the mountain"]),
                  ("Beethoven Symphony No. 5 Allegro con brio", ["allegro con brio"]),
                  ("Vivaldi Four Seasons Winter", ["winter", "inverno"]),
                  ("Mussorgsky Night on Bald Mountain", ["bald mountain"]),
                  ("Rossini William Tell Overture", ["william tell", "guillaume tell"]),
                  ("Dvorak New World Symphony Allegro con fuoco", ["new world", "con fuoco"]),
                  ("Wagner Ride of the Valkyries", ["valkyrie", "walkürenritt", "walkurenritt"]),
                  ("Brahms Hungarian Dance No. 5", ["hungarian dance"]),
                  ("Holst The Planets Mars", ["mars"]),
                  ("Vivaldi Four Seasons Summer Presto", ["summer", "estate"])],
    "shield": [("Mussorgsky Night on Bald Mountain", ["bald mountain"]),
               ("Grieg In the Hall of the Mountain King", ["mountain king", "hall of the mountain"]),
               ("Vivaldi Four Seasons Winter", ["winter", "inverno"])],
    "money": [("Mozart Eine kleine Nachtmusik", ["kleine nachtmusik"]),
              ("Vivaldi Four Seasons Spring", ["spring", "primavera"]),
              ("Bach Brandenburg Concerto No. 3", ["brandenburg"]),
              ("Handel Water Music Hornpipe", ["water music"]),
              ("Strauss Radetzky March", ["radetzky"]),
              ("Mozart Marriage of Figaro Overture", ["figaro"]),
              ("Rossini Barber of Seville Overture", ["barber of seville", "barbiere"]),
              ("Vivaldi Four Seasons Autumn", ["autumn", "autunno"])],
    "stories": [("Grieg Peer Gynt Morning Mood", ["morning", "morgenstemning"]), ("Pachelbel Canon in D", ["canon", "kanon"]),
                ("Elgar Nimrod Enigma Variations", ["nimrod", "enigma"]),
                ("Bach Air on the G String", ["air on", "air from", "orchestral suite no. 3"]),
                ("Holst The Planets Jupiter", ["jupiter"]),
                ("Dvorak New World Symphony Largo", ["largo"]),
                ("Massenet Thais Meditation", ["méditation", "meditation"]),
                ("Vivaldi Four Seasons Spring Largo", ["spring", "primavera"])],
}

NO_PIANO = r"pdp-|\bhmv\b|shellac|78 ?rpm|gramophone|phonograph|edison|victor record|columbia record|acoustic recording|cylinder|piano|klavier|clavier|pianoforte|harpsichord|cembalo|pianola|four hands|4 hands|liszt|transcri|arr\.|arrangement|organ|guitar|accordion|synth|8-bit|chiptune|midi"


def _decode(path) -> np.ndarray | None:
    import subprocess
    try:
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
                              "-f", "f32le", "-"], capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return None
    x = np.frombuffer(raw, np.float32).copy()
    return x if len(x) >= SR * 30 else None


def _fit(x: np.ndarray, seconds: float) -> np.ndarray:
    """Loop with a crossfade to the video length, even out the level (piano is very dynamic), fade in/out."""
    n = int(seconds * SR); xf = int(2 * SR)
    out = x.copy()
    while len(out) < n:
        ramp = np.linspace(0, 1, xf, dtype=np.float32)
        out[-xf:] = out[-xf:] * (1 - ramp) + x[:xf] * ramp
        out = np.concatenate([out, x[xf:]])
    out = out[:n]
    win = int(0.4 * SR); pad = (-len(out)) % win                       # slow level-evener (soft compressor)
    env = np.sqrt(np.pad(out ** 2, (0, pad)).reshape(-1, win).mean(axis=1)) + 1e-4
    env = np.convolve(env, np.ones(5) / 5, mode="same")
    gain = np.clip(0.12 / env, 0.5, 4.0)
    out = out * np.repeat(gain, win)[: len(out)]
    fade = min(n // 4, int(2.5 * SR))
    if fade:
        out[:fade] *= np.linspace(0, 1, fade); out[-fade:] *= np.linspace(1, 0, fade)
    peak = float(np.abs(out).max()) or 1.0
    return (out / peak * 0.9).astype(np.float32)


def from_commons(settings, channel: str, seconds: float, slug: str) -> tuple[np.ndarray, str] | None:
    """A public-domain recording for this video (different piece for neighbouring videos). None if offline."""
    import hashlib
    from pathlib import Path

    from .commons import fetch_audio

    pieces = PD_PIECES.get(channel) or []
    if not pieces:
        return None
    import json
    start = int(hashlib.sha1(slug.encode()).hexdigest()[:8], 16) % len(pieces)
    cache = Path(settings.db_path).with_name("music_cache")
    log = Path(settings.db_path).with_name("music_used.json")
    used = json.loads(log.read_text()) if log.exists() else {}
    mine = used.setdefault(channel, {})
    mine.pop(slug, None)                                               # a re-render picks again, as the newest video
    recent = list(mine.values())[-min(3, len(pieces) - 1):]           # never the same piece as the last 3 videos
    for i in range(len(pieces)):
        q, must = pieces[(start + i) % len(pieces)]
        hit = fetch_audio(q, must, cache, avoid=NO_PIANO)
        if not hit:
            continue
        name = hit["title"].removeprefix("File:")
        if name in recent:                                             # same piece as a recent video: skip it
            continue
        x = _decode(hit["path"])
        if x is not None:
            mine[slug] = name
            log.write_text(json.dumps(used, indent=1))
            return _fit(x, seconds), name
    return None                                                        # -> generated music, so it still differs


def library_dir(settings, channel: str):
    from pathlib import Path
    return Path(settings.db_path).with_name("music") / channel


def from_library(settings, channel: str, seconds: float, slug: str) -> tuple[np.ndarray, str] | None:
    """A track the owner added (YouTube Audio Library), chosen per video so neighbours differ; looped with a
    crossfade if the video is longer than the track. None if the library is empty or the file can't be read."""
    import hashlib
    import subprocess

    d = library_dir(settings, channel)
    tracks = sorted(p for p in d.glob("*") if p.is_file()) if d.exists() else []
    if not tracks:
        return None
    pick = tracks[int(hashlib.sha1(slug.encode()).hexdigest()[:8], 16) % len(tracks)]
    try:
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(pick), "-ac", "1", "-ar", str(SR),
                              "-f", "f32le", "-"], capture_output=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        return None
    x = np.frombuffer(raw, np.float32).copy()
    if len(x) < SR * 5:
        return None
    return _fit(x, seconds), pick.name


__all__ = ["compose", "duck", "from_library", "from_commons", "library_dir"]
