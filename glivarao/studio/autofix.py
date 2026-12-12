"""Fix small, mechanical check failures in code instead of rejecting a paid draft (no writer/LLM call).

Each day the same few rules rejected otherwise good drafts: an opener like "You may be ..." (not a hook), an
absolute word ("everyone", "guaranteed", "and you lose"), a time word ("this month"), a Short a few words too
long, a thumbnail text that doesn't share a word with the first line, or one hypothetical example sentence with no
source. These are the same edits the owner made by hand with `edit-draft`. `autofix` applies them and returns the
new script plus a list of what changed; the caller re-runs every check and keeps the fix only if it helps.
Facts and numbers are never changed: only hedging, the opener's form, time words and example sentences."""
from __future__ import annotations

import re

from ..models import Script

# ---------------------------------------------------------------- time-bound words -> evergreen
TIME_FIX = [
    (r"\bearlier today\b", "recently"),
    (r"\b(?:this|next) month\b", "soon"),
    (r"\b(?:this|next) week\b", "soon"),
    (r"\btonight\b", "soon"),
    (r"\btomorrow\b", "soon"),
    (r"\btoday\b(?!'s)", "now"),
]

# ---------------------------------------------------------------- absolute claims -> literally true
ABS_FIX = [
    (r"\b(?:is not|isn't|are not|aren't) (?:right|best|the answer|a fit) for (?:everyone|everybody)\b",
     "may not fit every situation"),
    (r"\b(?:everyone|everybody)\b", "many people"),
    (r"\b(?:nobody|no one)\b", "few people"),
    (r"\b(?:all americans|every american)\b", "many Americans"),
    (r"\bmost (people|americans|borrowers|households|families|cardholders|consumers|workers|renters|homeowners|"
     r"buyers|savers|drivers)\b", r"many \1"),
    (r"\bguarantee(d|s)?\b", "promised"),
    (r"\b(?:definitely|certainly|for sure)\b", "likely"),
    (r"\bno matter what\b", "in many cases"),
    (r"\bwithout exception\b", "in most cases"),
    (r"\byou will\b(?! (?:learn|know|see|find|get to|hear|understand))", "you could"),
    (r"\byou'll\b(?! (?:learn|know|see|find|get to|hear|understand))", "you could"),
    (r"\band you (start|lose|pay|owe|go|end up|get)\b", r"and you could \1"),
    (r"\byou(?:'re| are) always\b", "you're often"),
    (r"\byou(?:'re| are) never\b", "you're rarely"),
]

# ---------------------------------------------------------------- opener -> a question (a hook)
OPENER_FIX = [   # (pattern, [question, warning, mistake]): the form rotates so Shorts don't all open "Do you ...?"
    (re.compile(r"^You (?:may|might|could) be (.+?)[.!]$", re.I),
     [r"Are you \1?", r"Careful if you're \1.", r"Big mistake: you're \1."]),
    (re.compile(r"^You(?:'re| are) (.+?)[.!]$", re.I),
     [r"Are you \1?", r"Careful if you're \1.", r"Big mistake: you're \1."]),
    (re.compile(r"^You (?:may|might|could) (.+?)[.!]$", re.I),
     [r"Do you \1?", r"Careful if you \1.", r"Big mistake: you \1."]),
    (re.compile(r"^You (?!(?:may|might|could|can|are|were|will|would|should|have|had)\b)(\w+ .+?)[.!]$", re.I),
     [r"Do you \1?", r"Careful if you \1.", r"Big mistake: you \1."]),
]
OPENER_FORMS = ("question", "warning", "mistake")
EXAMPLE_RE = re.compile(r"\b(?:for example|for instance|say you|let'?s say|let'?s pretend|pretend|imagine|suppose|"
                        r"hypothetical|labeled example)\b", re.I)
STOP = {"this", "that", "with", "your", "you're", "have", "from", "they", "what", "when", "will", "into", "just",
        "than", "then", "them", "were", "been", "more", "every", "only", "about", "there", "their", "does", "really"}


def _sents(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x]


def _sub_all(text: str, rules) -> str:
    for pat, rep in rules:
        text = re.sub(pat, lambda m, r=rep: _keep_case(m.group(0), m.expand(r)), text, flags=re.I)
    return text


def _keep_case(old: str, new: str) -> str:
    return new[:1].upper() + new[1:] if old[:1].isupper() else new


IF_YOU = re.compile(r"^If you (.+?)[.!]$", re.I)
MODAL = re.compile(r"^((?:\S+\s){0,4}?\S+) (can|could|may|might) (.+?)[.!]$", re.I)


def _low(s: str) -> str:
    w = s.split()[0] if s.split() else ""
    return s if (len(w) > 1 and w.isupper()) or w in ("I", "I'm") else s[:1].lower() + s[1:]


def _fix_opener(sentence: str, form: int = 0) -> str:
    s = sentence.strip()
    for pat, reps in OPENER_FIX:
        m = pat.match(s)
        if m:
            body = m.expand(reps[form % len(reps)])
            return body[:1].upper() + body[1:]
    m = IF_YOU.match(s)                       # "If you pay your card late." -> "Do you pay your card late?"
    if m:
        return (f"Do you {m.group(1)}?", f"Careful if you {m.group(1)}.", f"Big mistake: you {m.group(1)}.")[form % 3]
    m = MODAL.match(s)                        # "A small swipe can dip into rent." -> "Could a small swipe dip into rent?"
    if m and not m.group(1).lower().startswith(("you ", "you'")) and m.group(1).lower() != "you":
        subj, modal, rest = _low(m.group(1)), m.group(2).lower(), m.group(3)
        return (f"Could {subj} {rest}?", f"Careful: {subj} {modal} {rest}.", f"Warning: {subj} {modal} {rest}.")[form % 3]
    if len(s.split()) <= 9 and s[-1:] in ".!":   # last resort, still the same words: a warning hook
        return f"Careful: {_low(s)}"
    return sentence


SPLIT_RE = re.compile(r"(?:,|:|;| —| -)\s+|\s+(?=(?:and|but|so)\s)", re.I)


def split_hook(sentence: str, limit: int = 10) -> list[str] | None:
    """A first sentence a few words too long split at a comma/colon/'and'/'but' into two short sentences, each
    within `limit` words (no words dropped, numbers untouched). None when no clean split exists."""
    s = sentence.strip()
    end = s[-1] if s[-1:] in ".!?" else "."
    body = s.rstrip(".!?")
    for m in SPLIT_RE.finditer(body):
        a, b = body[:m.start()].strip(), re.sub(r"^and\s+", "", body[m.end():].strip(), flags=re.I)
        if 3 <= len(a.split()) <= limit and 2 <= len(b.split()) <= limit + 4:
            return [a + ("?" if end == "?" and not b else "."), b[:1].upper() + b[1:] + end]
    for rx, lead in LINK_SPLITS:             # no comma/and: split at a linking phrase ("X to see Y" -> "X. Now you see Y")
        m = rx.search(body)
        if m:
            a, b = body[:m.start()].strip(), body[m.end():].strip()
            if 3 <= len(a.split()) <= limit and 2 <= len(b.split()) and len((lead + b).split()) <= limit + 2:
                return [a + ".", lead + b + end]
    return None


LINK_SPLITS = [(re.compile(r"\s+to\s+(?=see\b|find\b|know\b|check\b|learn\b)", re.I), "Now you "),
               (re.compile(r"\s+because\s+", re.I), "That's because "),
               (re.compile(r"\s+so\s+that\s+", re.I), "That way "),
               (re.compile(r"\s+(?:when|once)\s+", re.I), "It happens when "),
               (re.compile(r"\s+which\s+", re.I), "That ")]


def loop_back_line(first: str) -> str:
    """The last line for a Short that doesn't loop back: the first line's claim again ('Remember: ...')."""
    import zlib

    raw = re.sub(r"^(?:careful|warning|big mistake|remember|bottom line|so again)\s*:\s*", "", first.strip(), flags=re.I)
    raw = raw[:1].upper() + raw[1:]
    f = raw.rstrip(".!?")
    if not f:
        return ""
    if raw.endswith("?"):                      # a question hook: ask it once more at the end (the replay loop)
        lead = ("So ask yourself again: ", "One more time: ")[zlib.crc32(f.encode()) % 2]
        return lead + (f[:1].lower() + f[1:] if not f[:2].isupper() else f) + "?"
    lead = ("Remember: ", "So again: ", "Bottom line: ", "That's the point: ")[zlib.crc32(f.encode()) % 4]
    return lead + (f[:1].lower() + f[1:] if not f[:2].isupper() else f) + "."


def opener_form(script: Script) -> int:
    """Which opener form this script gets: rotates with the variety slot (else the topic), so consecutive Shorts
    differ."""
    import zlib

    n = script.variety_slot if script.variety_slot is not None else zlib.crc32(script.topic.encode())
    return n % len(OPENER_FORMS)


LEAD_RE = re.compile(r"^(?:do|are|did|have|can|will) you(?:'re)? (?:\w+ )?(?:(?:a|an|the|your) )?|"
                     r"^(?:careful if you(?:'re)?|big mistake: you(?:'re)?) (?:\w+ )?(?:(?:a|an|the|your) )?|"
                     r"^(?:so,? )?(?:say|imagine|picture) you (?:have|earn|make|owe|pay|get) ", re.I)


def _title_case(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in text.split())


def thumbnail_from(first: str) -> str:
    """Cover text from the first line: the object of a question/warning hook when it is short ('Do you pay a phone
    bill you don't owe?' -> 'Phone Bill You Don't Owe?'), else up to 3 key words. Never a dangling "Don't."."""
    s = first.strip()
    end = "?" if s.endswith("?") else "."
    rest = LEAD_RE.sub("", s.rstrip(".!?")).strip()
    if rest != s.rstrip(".!?") and 2 <= len(rest.split()) <= 5:
        return _title_case(rest) + end
    words = [w.strip(".,!?:;\"") for w in (rest or s).split()]
    keys = [w for w in words if len(w) >= 3 and "'" not in w and w.lower() not in STOP
            and not w.lower() in {"you", "pay", "get", "the", "and", "for", "can", "may", "could", "say", "set",
                                                     "aside", "imagine", "have", "before", "after"}][:3]
    return _title_case(" ".join(keys)) + end if keys else ""


def autofix(script: Script, errors: list[str], missing: list[str] | None = None) -> tuple[Script, list[str]]:
    """Apply the mechanical fixes that match these check errors. Returns (script, changes)."""
    text = " | ".join(errors).lower()
    changes: list[str] = []
    scenes = [sc.model_copy() for sc in script.scenes]
    title, thumb = script.title, script.thumbnail_text or ""

    def each_scene(rules, label):
        nonlocal title, thumb
        hit = False
        for k, sc in enumerate(scenes):
            new = _sub_all(sc.narration, rules)
            if new != sc.narration:
                scenes[k], hit = sc.model_copy(update={"narration": new}), True
        t2, th2 = _sub_all(title, rules), _sub_all(thumb, rules)
        if (t2, th2) != (title, thumb):
            title, thumb, hit = t2, th2, True
        if hit:
            changes.append(label)

    if "evergreen" in text or "time-bound" in text or "this month" in text or "this week" in text \
            or "banned" in text:
        each_scene(TIME_FIX, "time words -> evergreen ('this month' -> 'soon', ...)")
    if "overstated" in text or "absolute claim" in text or "prohibited claim" in text or "guarantee" in text:
        each_scene(ABS_FIX, "absolute words hedged ('everyone' -> 'many people', 'you will' -> 'you could', ...)")
    if ("first sentence" in text or "0-5 s" in text or "hook" in text) and scenes:
        sents = _sents(scenes[0].narration)
        if sents:
            form = opener_form(script)
            for k in range(len(OPENER_FORMS)):      # a form that keeps the hook short enough (Shorts: 12 words)
                cand = _fix_opener(sents[0], form + k)
                if script.format != "short" or len(cand.split()) <= 10:
                    form = (form + k) % len(OPENER_FORMS)
                    break
            new_first = _fix_opener(sents[0], form)
            if new_first != sents[0]:
                scenes[0] = scenes[0].model_copy(update={"narration": " ".join([new_first] + sents[1:])})
                changes.append(f"opener turned into a {OPENER_FORMS[form]} hook: {new_first!r}")
    if "first sentence has" in text and script.format == "short" and scenes:   # hook 1-4 words too long: split it
        sents = _sents(scenes[0].narration)
        if sents and len(sents[0].split()) > 10:
            parts = split_hook(sents[0])
            if parts:
                scenes[0] = scenes[0].model_copy(update={"narration": " ".join(parts + sents[1:])})
                changes.append(f"long hook split in two: {parts[0]!r} + {parts[1]!r}")
    if "no open loop in the first 3 seconds" in text and script.format == "short" and scenes:
        import zlib

        ss = _sents(scenes[0].narration)
        if ss:
            line = ("Here's why.", "Here's the catch.")[zlib.crc32(ss[0].encode()) % 2]
            scenes[0] = scenes[0].model_copy(update={"narration": " ".join([ss[0], line] + ss[1:])})
            changes.append(f"open loop added after the hook: {line!r}")
    if "over 12 words" in text and script.format == "short":     # long sentences in a Short: split at a comma/and
        n_split = 0
        for k, sc in enumerate(scenes):
            out = []
            for x in _sents(sc.narration):
                parts = split_hook(x, 12) if len(x.split()) > 12 else None
                out += parts if parts and all(len(p.split()) <= 12 for p in parts) else [x]
                n_split += bool(parts)
            if n_split:
                scenes[k] = sc.model_copy(update={"narration": " ".join(out)})
        if n_split:
            changes.append(f"{n_split} long sentence(s) split in two")
    if "doesn't loop back" in text and script.format == "short" and scenes:   # replay loop: echo the first line
        from .variety import DISCLAIMER

        first = (_sents(scenes[0].narration) or [""])[0]
        line = loop_back_line(first)
        if line and len(line.split()) <= 12:
            last = scenes[-1]
            ss = _sents(last.narration)
            tail = [x for x in ss if DISCLAIMER.search(x)]
            body = [x for x in ss if not DISCLAIMER.search(x)]
            scenes[-1] = last.model_copy(update={"narration": " ".join(body + tail + [line])})
            changes.append(f"loop-back last line added: {line!r}")
    if "finance-only gate failed: off-topic: politics" in text:      # neutral words, same meaning, no politics
        swaps = [(r"\bset by Congress\b", "set by law"), (r"\bCongress\b", "federal law"),
                 (r"\bthe White House\b", "the federal government"), (r"\bpolitic(?:s|al|ians?)\b", "policy")]
        n = 0
        for i, sc in enumerate(scenes):
            t = sc.narration
            for a, b in swaps:
                t, k = re.subn(a, b, t, flags=re.I)
                n += k
            if t != sc.narration:
                scenes[i] = sc.model_copy(update={"narration": t})
        for a, b in swaps:
            title = re.sub(a, b, title, flags=re.I)
        if n:
            changes.append(f"{n} political word(s) replaced with neutral wording (e.g. 'Congress' -> 'law')")
    if "panic clickbait:" in text:                                     # calm wording, same meaning (free)
        swaps = [(r"\ba ['\"‘“](?:the )?(?:market )?(?:crash|collapse) is coming['\"’”]", "a doom"),
                 (r"['\"‘“](?:the )?(?:market )?(?:crash|collapse) is coming['\"’”]", "doom"),
                 (r"\b(?:the )?(?:market|stock|housing|economic|bank) (?:crash|collapse) (?:is )?coming\b",
                  "a downturn could happen"),
                 (r"\b(?:a |the )?(?:collapse|crash) is (?:coming|here|imminent)\b", "a downturn could happen"),
                 (r"\byou(?:'re| are) doomed\b", "you could be hurt"),
                 (r"\bwipe out your (savings|money|retirement)\b", r"hurt your \1"),
                 (r"\bbefore it'?s too late\b", "early"),
                 (r"\bthey don'?t want you to know\b", "most people miss"),
                 (r"\bthe end of (america|the dollar|the economy|money)\b", r"big changes for \1"),
                 (r"\b(?:total|financial) (?:apocalypse|armageddon|meltdown)\b", "a hard downturn")]
        n = 0
        for i, sc in enumerate(scenes):
            t = sc.narration
            for a2, b2 in swaps:
                t, k = re.subn(a2, b2, t, flags=re.I)
                n += k
            if t != sc.narration:
                scenes[i] = sc.model_copy(update={"narration": t})
        for a2, b2 in swaps:
            title = re.sub(a2, b2, title, flags=re.I)
        if n:
            changes.append(f"{n} panic phrase(s) replaced with calm wording (e.g. 'crash is coming' -> "
                           f"'a downturn could happen')")
    if "missing the education-only disclaimer" in text and scenes:     # add the standard line, nothing else
        last = scenes[-1]
        scenes[-1] = last.model_copy(update={"narration": last.narration.rstrip() + " This isn't financial advice."})
        changes.append("education-only disclaimer added to the last scene")
    if "month in the title" in text:                                   # evergreen title: the month is dropped
        from ..compliance import MONTHS

        def _nomonth(x: str) -> str:
            y = re.sub(rf"\s*\b(?:in |of |this |since )?{MONTHS}\b(?:\s+\d{{4}})?", "", x, flags=re.I)
            return re.sub(r"\s{2,}", " ", y).strip(" ,:-")

        t, th = _nomonth(title), _nomonth(thumb)          # the check reads the title AND the thumbnail text
        if t and t != title:
            title = t
            changes.append(f"month removed from the title: {t!r}")
        if th != thumb:
            thumb = th if len(th.split()) >= 2 else ""
            changes.append(f"month removed from the thumbnail text: {thumb!r}")
    if "was not filled with data" in text:       # a FRED chart without real data: drop the chart, keep the words
        for i, sc in enumerate(scenes):
            if sc.chart.source.upper().startswith("FRED:"):
                scenes[i] = sc.model_copy(update={"chart": sc.chart.model_copy(update={"kind": "none"})})
                changes.append(f"scene {i}: FRED chart without data removed (no invented numbers)")
    if missing and len(missing) <= 2 and "without a source url" in text:
        for claim in missing:
            for k, sc in enumerate(scenes):
                ss = _sents(sc.narration)
                keep = [x for x in ss if not (claim[:60] in x and EXAMPLE_RE.search(x))]
                if len(keep) != len(ss) and (k > 0 or keep):
                    scenes[k] = sc.model_copy(update={"narration": " ".join(keep)})
                    changes.append(f"removed an unsourced example sentence: {claim[:60]!r}")
                    break
    new = script.model_copy(update={"scenes": scenes, "title": title, "thumbnail_text": thumb})
    if "word count" in text and new.format == "short":
        from ..content.short_fit import trim_to_words
        from . import short_retention

        trimmed = trim_to_words(new, short_retention.WORDS[1])
        if trimmed.word_count < new.word_count:
            new = trimmed
            changes.append(f"Short trimmed to {trimmed.word_count} words")
    if "thumbnail text" in text and new.scenes:
        first = _sents(new.scenes[0].narration)[0] if _sents(new.scenes[0].narration) else ""
        t = thumbnail_from(first)
        if t:
            new = new.model_copy(update={"thumbnail_text": t})
            changes.append(f"thumbnail text taken from the first line: {t!r}")
    return new, changes
