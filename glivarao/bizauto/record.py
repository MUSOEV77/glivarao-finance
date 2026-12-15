"""Record the REAL n8n demo with a headless browser (1920x1080). Every step is time-stamped so the editor can cut
the right moment for each narration line; a screenshot is kept per step (thumbnails, fallbacks).

Selectors are text-based on purpose (n8n's markup changes between versions): a step that cannot be done is logged
and skipped, never faked. After recording, frames are OCR-checked for anything that looks like an API key."""
from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from pathlib import Path

from .n8n_demo import WORKFLOW_ID

log = logging.getLogger(__name__)
BASE = "http://127.0.0.1:5678"
KEY_PAT = re.compile(r"sk-or-[A-Za-z0-9-]{6,}|Bearer\s+sk-", re.I)


class Recorder:
    def __init__(self, page, out: Path):
        self.page, self.out, self.t0 = page, out, time.monotonic()
        self.steps: list[dict] = []
        (out / "shots").mkdir(parents=True, exist_ok=True)

    def mark(self, step: str, note: str = "", ok: bool = True) -> None:
        t = round(time.monotonic() - self.t0, 2)
        shot = self.out / "shots" / f"{len(self.steps):02d}_{step}.png"
        try:
            self.page.screenshot(path=str(shot))
        except Exception:  # noqa: BLE001
            shot = None
        self.steps.append({"step": step, "t": t, "ok": ok, "note": note, "shot": shot.name if shot else ""})
        log.info("rec %6.1fs %-14s %s %s", t, step, "ok" if ok else "SKIPPED", note)

    SLOW = 1.7          # ~3 minutes of real screen in total (the demo section is 3-4 minutes)

    def dwell(self, sec: float) -> None:
        self.page.wait_for_timeout(int(sec * self.SLOW * 1000))

    def glide(self, x: float, y: float, steps: int = 40) -> None:
        self.page.mouse.move(x, y, steps=steps)            # visible, smooth pointer movement

    def dismiss(self) -> None:
        for label in ("Got it", "Skip", "Close", "Dismiss", "Not now", "Maybe later", "OK"):
            try:
                b = self.page.get_by_role("button", name=label, exact=True)
                if b.count() and b.first.is_visible():
                    b.first.click(timeout=1500)
                    self.dwell(0.4)
            except Exception:  # noqa: BLE001
                pass
        self.page.keyboard.press("Escape")

    def try_(self, step: str, fn, note: str = "") -> bool:
        try:
            fn()
            self.mark(step, note)
            return True
        except Exception as exc:  # noqa: BLE001
            self.mark(step, f"{type(exc).__name__}: {str(exc)[:120]}", ok=False)
            return False

    # -- n8n -------------------------------------------------------------------------------------------------
    def node_center(self, name: str) -> tuple[float, float] | None:
        loc = self.page.get_by_text(name, exact=True)
        if not loc.count():
            return None
        box = loc.first.bounding_box()
        return (box["x"] + box["width"] / 2, box["y"] - 40) if box else None   # the node sits above its label

    def open_node(self, name: str) -> None:
        c = self.node_center(name)
        if not c:
            raise RuntimeError(f"node {name!r} not on canvas")
        self.glide(*c)
        self.dwell(0.6)
        self.page.mouse.dblclick(*c)
        self.dwell(1.5)


def login(rec: Recorder, email: str, password: str) -> None:
    p = rec.page
    p.goto(f"{BASE}/signin", wait_until="domcontentloaded")
    p.wait_for_timeout(2500)
    if p.locator("input[type=email], input[name=email], input[name=emailOrLdapLoginId]").count():
        p.locator("input[type=email], input[name=email], input[name=emailOrLdapLoginId]").first.fill(email)
        p.locator("input[type=password]").first.fill(password)
        p.keyboard.press("Enter")
        p.wait_for_timeout(4000)


def run_demo(rec: Recorder) -> None:
    """~3 minutes of real screen: canvas tour, each node's settings, a live run, each result."""
    p = rec.page
    p.goto(f"{BASE}/workflow/{WORKFLOW_ID}", wait_until="domcontentloaded")
    p.wait_for_timeout(5000)
    rec.dismiss()
    p.keyboard.press("Shift+1")             # zoom to fit (n8n shortcut); harmless if unknown
    rec.dwell(2)
    rec.mark("canvas", "whole workflow, before the run")
    for name in ("When clicking 'Execute workflow'", "New customer emails (samples)", "AI: sort + draft reply",
                 "Read the AI answer", "Score vs answer key"):
        c = rec.node_center(name)
        if c:
            rec.glide(*c, steps=60)
            rec.dwell(1.6)
    rec.mark("canvas_tour", "pointer moves across the 4 steps")

    if rec.try_("open_samples", lambda: rec.open_node("New customer emails (samples)"),
                "the 3 sample emails (code)"):
        rec.dwell(9)
        p.mouse.wheel(0, 400)
        rec.dwell(5)
        rec.dismiss()
        rec.dwell(1.5)
    if rec.try_("open_ai_node", lambda: rec.open_node("AI: sort + draft reply"),
                "request to Claude through OpenRouter; credential by name only"):
        rec.dwell(10)
        p.mouse.wheel(0, 500)
        rec.dwell(8)
        rec.dismiss()
        rec.dwell(1.5)

    def run():
        b = p.get_by_role("button", name=re.compile(r"(Execute|Test) workflow", re.I))
        if not b.count():
            b = p.get_by_text(re.compile(r"(Execute|Test) workflow", re.I))
        box = b.first.bounding_box()
        if box:
            rec.glide(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            rec.dwell(0.8)
        b.first.click(timeout=5000)
    if rec.try_("run_start", run, "live run starts"):
        done = False
        for _ in range(90):
            rec.dwell(1)
            if p.get_by_text(re.compile(r"executed successfully|Workflow executed|Execution finished", re.I)).count():
                done = True
                break
        rec.dwell(3)
        rec.mark("run_done", "finished" if done else "no success message seen within 90 s", ok=done)

    if rec.try_("open_score", lambda: rec.open_node("Score vs answer key"),
                "the score: correct categories, human flags, total cost"):
        rec.dwell(10)
        rec.dismiss()
        rec.dwell(1.5)
    if rec.try_("open_result", lambda: rec.open_node("Read the AI answer"), "the AI's answers, one row per email"):
        rec.dwell(4)
        for label in ("JSON", "Table"):
            try:
                t = p.get_by_text(label, exact=True)
                if t.count():
                    t.last.click(timeout=2000)
                    rec.dwell(1)
                    break
            except Exception:  # noqa: BLE001
                pass
        rec.dwell(8)
        for _ in range(8):
            p.mouse.wheel(0, 350)
            rec.dwell(4)
        rec.mark("result_scrolled", "all three answers")
        try:
            (rec.out / "result_panel.txt").write_text(p.locator("body").inner_text()[:20000])
        except Exception:  # noqa: BLE001
            pass
        rec.dismiss()
        rec.dwell(2)
    p.keyboard.press("Shift+1")
    rec.dwell(4)
    rec.mark("end", "workflow after the run")


def _unflatten(text: str):
    """n8n stores execution data with 'flatted' (string references into one array)."""
    arr = json.loads(text)
    memo: dict[int, object] = {}

    def rev(i: int):
        if i in memo:
            return memo[i]
        v = arr[i]
        if isinstance(v, dict):
            out: dict = {}
            memo[i] = out
            for k, x in v.items():
                out[k] = rev(int(x)) if isinstance(x, str) and x.isdigit() else x
            return out
        if isinstance(v, list):
            out_l: list = []
            memo[i] = out_l
            out_l.extend(rev(int(x)) if isinstance(x, str) and x.isdigit() else x for x in v)
            return out_l
        return v
    return rev(0)


def fetch_results(page) -> list[dict]:
    """The real output of the last run, read from n8n (best effort; [] if this n8n version answers differently)."""
    try:
        r = page.request.get(f"{BASE}/rest/executions?filter=" + json.dumps({"workflowId": WORKFLOW_ID}) + "&limit=1")
        body = r.json()
        rows = body.get("data", {}).get("results") or body.get("data") or []
        ex_id = rows[0]["id"]
        d = page.request.get(f"{BASE}/rest/executions/{ex_id}").json().get("data", {})
        data = d.get("data")
        data = _unflatten(data) if isinstance(data, str) else data
        rd = data["resultData"]["runData"]
        rows = [it["json"] for it in rd["Read the AI answer"][-1]["data"]["main"][0]]
        try:
            rows.append({"SCORE": rd["Score vs answer key"][-1]["data"]["main"][0][0]["json"]})
        except (KeyError, IndexError):
            pass
        return rows
    except Exception as exc:  # noqa: BLE001
        log.warning("could not read the run's results from n8n: %s", type(exc).__name__)
        return []


def key_leak_check(video: Path, workdir: Path) -> str:
    """OCR one frame every 2 s; '' if clean, else the problem. No tesseract -> a warning, not a pass."""
    if subprocess.run(["which", "tesseract"], capture_output=True).returncode:
        return "warning: tesseract not installed, frames not OCR-checked for keys"
    fr = workdir / "ocr"
    fr.mkdir(exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", "fps=0.5", str(fr / "f%03d.png")],
                   check=True)
    for f in sorted(fr.glob("f*.png")):
        txt = subprocess.run(["tesseract", str(f), "-", "--psm", "11"], capture_output=True, text=True).stdout
        if KEY_PAT.search(txt):
            return f"API-key-like text visible in frame {f.name}"
    return ""


def record(out: Path, secrets: Path) -> dict:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    owner = json.loads(secrets.read_text())
    raw_dir = out / "raw"
    with sync_playwright() as pw:
        import os

        browser = pw.chromium.launch(args=["--force-device-scale-factor=1", "--hide-scrollbars"],
                                     executable_path=os.environ.get("BIZ_CHROME") or None)
        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1,
                                  record_video_dir=str(raw_dir), record_video_size={"width": 1920, "height": 1080},
                                  color_scheme="light", locale="en-US", timezone_id="America/New_York")
        page = ctx.new_page()
        page_born = time.monotonic()         # the raw video starts here
        rec = Recorder(page, out)
        login(rec, owner["email"], owner["password"])
        rec.t0 = time.monotonic()            # the clip's own clock starts after the sign-in
        lead = None
        try:
            lead = page.video.path() if page.video else None
            run_demo(rec)
        finally:
            results = fetch_results(page)
            ctx.close()
            browser.close()
    raw = Path(lead) if lead else next(raw_dir.glob("*.webm"))
    # trim the sign-in: the step clock starts at rec.t0; the raw video started at page creation
    login_offset = max(0.0, rec.t0 - page_born - 0.3)
    mp4 = out / "screen.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{login_offset:.2f}", "-i", str(raw), "-r", "30",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-an", str(mp4)],
                   check=True)
    leak = key_leak_check(mp4, out)
    info = {"video": mp4.name, "steps": rec.steps, "results": results, "leak_check": leak or "clean",
            "duration": _duration(mp4)}
    (out / "recording.json").write_text(json.dumps(info, indent=2))
    if leak and not leak.startswith("warning"):
        mp4.rename(out / "screen.BLOCKED.mp4")
        raise RuntimeError(f"recording blocked: {leak}")
    return info


def _duration(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)
