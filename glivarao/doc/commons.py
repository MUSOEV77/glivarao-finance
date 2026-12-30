"""Free, keyless images for the documentary channels: Wikimedia Commons (public domain and CC BY / CC BY-SA only).

Every image keeps its credit line (author, license, page) for the video description. Images flagged with
personality rights (identifiable people) and anything NC/ND are skipped, so no real faces end up in a video.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path

import requests

API = "https://commons.wikimedia.org/w/api.php"
UA = "GLIVARAO-doc/1.0 (faceless documentary renderer; https://www.youtube.com/@GlivaraoBoardroom)"
OK_LICENSE = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[ -]by(-sa)?[ -]?\d)", re.I)
BAD_LICENSE = re.compile(r"\b(nc|nd)\b|non-?commercial|no ?deriv|fair use", re.I)
BAD_TITLE = re.compile(r"portrait|headshot|selfie|logo|\.svg$|\.gif$|\.tif", re.I)
# Real, recognisable people must never appear (channel rule). Commons' personality-rights tag is often missing on
# public-domain press photos, so also reject titles that name well-known business figures or describe a person.
PEOPLE = re.compile(r"\b(steve jobs|jobs and|wozniak|bill gates|gates and|zuckerberg|musk|bezos|george eastman|"
                    r"sasson|antioco|hastings|randolph|ellison|buffett|ceo|chairman|founder|president|senator|"
                    r"speaking|speech|interview|keynote|press conference|meets|with his|with her|"
                    r"man|woman|people|crowd|family|child|girl|boy)\b", re.I)


def _plain(s: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def usable(info: dict, title: str = "") -> tuple[bool, str]:
    """(ok, reason). Free license, no personality-rights flag, not a logo/portrait, big enough, a photo."""
    meta = info.get("extmetadata") or {}
    lic = _plain((meta.get("LicenseShortName") or {}).get("value", ""))
    restr = _plain((meta.get("Restrictions") or {}).get("value", ""))
    if not lic or not OK_LICENSE.search(lic) or BAD_LICENSE.search(lic):
        return False, f"license {lic or '?'}"
    if "personality" in restr.lower():
        return False, "identifiable people"
    if BAD_TITLE.search(title):
        return False, "portrait/logo/format"
    if PEOPLE.search(title.replace("_", " ")):
        return False, "shows a person"
    if info.get("mime") not in ("image/jpeg", "image/png"):
        return False, f"mime {info.get('mime')}"
    if min(info.get("width", 0), info.get("height", 0)) < 700:
        return False, "too small"
    return True, lic


def credit(info: dict, title: str) -> str:
    meta = info.get("extmetadata") or {}
    artist = _plain((meta.get("Artist") or {}).get("value", "")) or "Unknown author"
    lic = _plain((meta.get("LicenseShortName") or {}).get("value", ""))
    name = title.removeprefix("File:")
    return f"\"{name}\" by {artist[:80]}, {lic}, via Wikimedia Commons ({info.get('descriptionurl', '')})"


def search(query: str, session=None, limit: int = 25) -> list[dict]:
    http = session or requests.Session()
    r = http.get(API, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": limit,
        "gsrsearch": f"{query} filetype:bitmap", "prop": "imageinfo",
        "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 2000}, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    pages = (r.json().get("query") or {}).get("pages") or {}
    out = []
    for p in sorted(pages.values(), key=lambda p: p.get("index", 0)):
        info = (p.get("imageinfo") or [{}])[0]
        ok, why = usable(info, p.get("title", ""))
        if ok:
            out.append({"title": p["title"], "url": info.get("thumburl") or info["url"], "license": why,
                        "credit": credit(info, p["title"]), "w": info["width"], "h": info["height"]})
    return out


def fetch(queries: list[str], cache: Path, avoid: set[str] | None = None, session=None,
          must: list[str] | None = None) -> dict | None:
    """First usable image for the first query that finds one; downloaded once into the cache.
    must: the file title has to contain one of these words, so a "Kodak Park" scene never shows some other
    building that only matched the search loosely. No match: no image (the scene shows its graphic background)."""
    http = session or requests.Session()
    cache.mkdir(parents=True, exist_ok=True)
    avoid = avoid or set()
    for q in queries:
        try:
            hits = [h for h in search(q, http) if h["title"] not in avoid
                    and (not must or any(w.lower() in h["title"].lower() for w in must))]
        except requests.RequestException:
            continue
        for h in hits[:4]:
            path = cache / (hashlib.sha1(h["url"].encode()).hexdigest()[:16] + ".jpg")
            if not path.exists():
                try:
                    r = http.get(h["url"], headers={"User-Agent": UA}, timeout=60)
                    r.raise_for_status()
                    path.write_bytes(r.content)
                except requests.RequestException:
                    continue
            meta = dict(h, path=str(path), query=q)
            (path.with_suffix(".json")).write_text(json.dumps(meta, indent=1))
            return meta
    return None


PD_LICENSE = re.compile(r"^(public domain|pd\b|pd-|cc0)", re.I)


STEM_WORDS = re.compile(r"backing|basses|\bbass\b|cello part|violin part|\bpart\b|stem|karaoke|"
                        r"minus one|accompaniment only|metronome|click track|ringtone|excerpt|midi", re.I)


def fetch_audio(query: str, must: list[str], cache: Path, min_seconds: float = 90, session=None,
                avoid: str | None = None) -> dict | None:
    """A public-domain / CC0 music recording from Wikimedia Commons (e.g. Musopen's free classical recordings).
    Only PD/CC0 (no attribution needed, no licence conditions); title must contain one of `must`."""
    http = session or requests.Session()
    cache.mkdir(parents=True, exist_ok=True)
    try:
        r = http.get(API, params={
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
            "gsrsearch": f"{query} filetype:audio", "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime"}, headers={"User-Agent": UA}, timeout=30)
        r.raise_for_status()
    except requests.RequestException:
        return None
    pages = (r.json().get("query") or {}).get("pages") or {}
    for p in sorted(pages.values(), key=lambda p: p.get("index", 0)):
        info = (p.get("imageinfo") or [{}])[0]; title = p.get("title", "")
        meta = info.get("extmetadata") or {}
        lic = _plain((meta.get("LicenseShortName") or {}).get("value", ""))
        mime = str(info.get("mime", ""))
        if not (PD_LICENSE.search(lic) and (mime.startswith("audio/") or mime == "application/ogg")):
            continue
        if must and not any(w.lower() in title.lower() for w in must):
            continue
        if avoid and re.search(avoid, title + " " + _plain((meta.get("ImageDescription") or {}).get("value", ""))[:400], re.I):
            continue                                                  # e.g. a piano version of an orchestral piece
        if STEM_WORDS.search(title):                                  # a single part / karaoke stem (e.g. "backing
            continue                                                  # track basses"), not the whole piece
        if info.get("duration") is not None and float(info["duration"]) < min_seconds:
            continue                                                  # (decoder also rejects anything under 30 s)
        path = cache / (hashlib.sha1(info["url"].encode()).hexdigest()[:16] + Path(info["url"]).suffix.lower())
        if not path.exists():
            try:
                d = http.get(info["url"], headers={"User-Agent": UA}, timeout=120); d.raise_for_status()
                path.write_bytes(d.content)
            except requests.RequestException:
                continue
        return {"title": title, "path": str(path), "license": lic, "credit": credit(info, title)}
    return None


__all__ = ["search", "fetch", "fetch_audio", "usable", "credit"]
