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


__all__ = ["search", "fetch", "usable", "credit"]
