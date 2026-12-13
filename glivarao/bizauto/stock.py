"""Free stock footage from Pexels (Pexels licence: free to use, no attribution required; we credit anyway).
Needs PEXELS_API_KEY (free account). Picks a landscape HD clip, never the same clip twice in one video."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import requests

log = logging.getLogger(__name__)
API = "https://api.pexels.com/videos/search"


class StockUnavailable(RuntimeError):
    pass


def _best_file(video: dict) -> dict | None:
    files = [f for f in video.get("video_files", []) if f.get("width") and f.get("height")
             and f["width"] >= f["height"] and f.get("file_type") == "video/mp4"]
    hd = [f for f in files if 1280 <= f["width"] <= 2560]
    pool = hd or files
    return min(pool, key=lambda f: abs(f["width"] - 1920)) if pool else None


def fetch(query: str, dst_dir: Path, used: set[int], min_sec: float = 4.0, api_key: str | None = None,
          session=None) -> dict:
    """Download one clip for `query` into dst_dir. Returns {path, id, url, author, duration}."""
    key = api_key if api_key is not None else os.environ.get("PEXELS_API_KEY", "")
    if not key:
        raise StockUnavailable("PEXELS_API_KEY is not set (free key: pexels.com/api; sudo bash "
                               "deploy/set-key.sh PEXELS_API_KEY)")
    http = session or requests.Session()
    dst_dir.mkdir(parents=True, exist_ok=True)
    cache = dst_dir / "pexels_index.json"
    idx = json.loads(cache.read_text()) if cache.exists() else {}
    for page in (1, 2):
        r = http.get(API, params={"query": query, "orientation": "landscape", "size": "medium", "per_page": 15,
                                  "page": page}, headers={"Authorization": key}, timeout=30)
        if r.status_code != 200:
            raise StockUnavailable(f"Pexels HTTP {r.status_code}")
        for v in r.json().get("videos", []):
            if v["id"] in used or v.get("duration", 0) < min_sec:
                continue
            f = _best_file(v)
            if not f:
                continue
            path = dst_dir / f"pexels_{v['id']}.mp4"
            if not path.exists():
                with http.get(f["link"], stream=True, timeout=120) as dl:
                    dl.raise_for_status()
                    with open(path, "wb") as fh:
                        for chunk in dl.iter_content(1 << 20):
                            fh.write(chunk)
            used.add(v["id"])
            meta = {"path": str(path), "id": v["id"], "url": v.get("url", ""),
                    "author": (v.get("user") or {}).get("name", ""), "duration": v.get("duration", 0),
                    "query": query}
            idx[str(v["id"])] = meta
            cache.write_text(json.dumps(idx, indent=2))
            return meta
    raise StockUnavailable(f"no usable Pexels clip for {query!r}")
