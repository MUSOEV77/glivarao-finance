"""Shorts retention rules (writer prompt + automatic checks). Every Short:
* 0-2 s: the payoff or a shocking number / mistake / warning / question; no intro, no "Did you know", no channel name.
* one idea, 60-85 words (25-35 s; over 85 is trimmed in code, outside 50-95 rejects), every sentence max 12 words.
* opens a loop in the first 3 s (first 2 sentences) that closes at the end; the last line loops back to the first.
* banned: "this month", "today", "tonight", "tomorrow", "this week", "guaranteed", dates, and the worn-out
  examples ($150 at 7%, a $500 fee).
A failed check is not rewritten: a pool Short is replaced by a completely new concept (another pool topic)."""
from __future__ import annotations

import re

from .variety import DISCLAIMER

WORDS = (40, 55)        # 15-20 s: the 17 s Bronze-vs-Silver Short was watched 88% and got 1.1K views (2026-12-11)
MAX_SENTENCE = 12
BANNED = re.compile(r"\b(?:this month|this week|today|tonight|tomorrow|guarantee[sd]?)\b", re.I)
DATE = re.compile(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+"
                  r"(?:\d{1,2}|20\d\d)\b|\b20[2-3]\d\b", re.I)
STALE = [(re.compile(r"\$150\b"), re.compile(r"\b7 ?(?:%|percent)")), (re.compile(r"\$500\b.{0,20}\bfee", re.I),)]
INTRO = re.compile(r"^(?:did you know|hey|hi|hello|welcome|so,? |okay|today|in this|let'?s|here'?s a quick)|"
                   r"glivarao|my channel", re.I)
HOOK = re.compile(r"\d|\?$|^(?:don'?t|stop|never|warning|careful)\b|\b(?:mistake|wrong|costs?|costing|lose|losing|"
                  r"trap|fee|interest|free|tax|vs\.?|versus|than)\b", re.I)
LOOP = re.compile(r"\?|\b(?:but|here'?s|the catch|the trick|the reason|wait|until|secret|why|how|except|unless|"
                  r"the part|watch)\b", re.I)
BIG = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d{5,})|\b\d{2,}\s+years?\b", re.I)
SMALL = re.compile(r"\$\s?\d{1,3}(?:\.\d+)?\b(?!,\d)")
STOP = {"this", "that", "with", "your", "you're", "have", "from", "they", "what", "when", "will", "into", "just",
        "than", "then", "them", "were", "been", "most", "more", "every", "only", "about", "there", "their"}


def _sents(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+", " ".join(text.replace("*", "").split())) if x.strip()]


def spoken(script) -> list[str]:
    return [s for sc in script.scenes for s in _sents(sc.narration) if not DISCLAIMER.search(s)]


def _keys(s: str) -> set[str]:
    w = {x.strip("'").lower() for x in re.findall(r"[$]?[\w'%.,]+", s)}
    nums = {re.sub(r"[^\d.%$]", "", x).rstrip(".") for x in w if re.search(r"\d", x)}
    return {x.strip(".,") for x in w if len(x.strip(".,")) >= 4 and x.strip(".,") not in STOP} | nums


def issues(script, timely: bool = False) -> list[str]:
    """Retention errors for a Short (empty for long videos). timely = news of the week (a new limit, a deadline):
    the big number IS the news, so a big-number opener is allowed."""
    if script.format != "short":
        return []
    s = spoken(script)
    if not s:
        return ["no narration"]
    out, first = [], s[0]
    if INTRO.search(first) or INTRO.search(first.lower().lstrip("\"'")):
        out.append(f"opens with an intro, not the payoff: \"{first[:70]}\"")
    if not HOOK.search(first):
        out.append(f"first sentence has no number, mistake, warning, comparison or question: \"{first[:70]}\"")
    new_number = re.search(r"\b20\d\d\b", script.title or "")   # "the 2027 limit is $25,500": the number IS the news
    if BIG.search(first) and not SMALL.search(first) and not new_number and not timely:   # 2026-12-06: "$101,744" openers flop
        out.append(f"opens with a big abstract number ({BIG.search(first).group(0)}): start from a small everyday "
                   f"amount the viewer pays (a $5 coffee, a $35 fee) and reveal the big total later")
    if not any(LOOP.search(x) for x in s[:2]):
        out.append("no open loop in the first 3 seconds (a question, 'but', 'here's why', ...)")
    long_ = [x for x in s if len(x.split()) > MAX_SENTENCE]
    if long_:
        out.append(f"{len(long_)} sentence(s) over {MAX_SENTENCE} words, e.g. \"{long_[0][:70]}\"")
    if len(s) > 2 and not (_keys(s[-1]) & _keys(first)):
        out.append(f"the last line doesn't loop back to the first: \"{s[-1][:70]}\"")
    text = " ".join(s)
    for m in dict.fromkeys(x.group(0).lower() for x in BANNED.finditer(text)):
        out.append(f"banned time/claim word: '{m}'")
    if DATE.search(text):
        out.append(f"names a date: '{DATE.search(text).group(0)}' (evergreen: no dates)")
    for pats in STALE:
        if all(p.search(text) for p in pats):
            out.append("reuses a worn-out example ($150 at 7% / a $500 fee): use a new one")
    return out


PROMPT = (
    "SHORTS RETENTION RULES (checked automatically; a failure throws the Short away):\n"
    "- Second 0-2: the payoff or the shocking number itself. No intro, no 'Did you know', no channel name.\n"
    f"- ONE idea only. {WORDS[0]}-{WORDS[1]} spoken words in total (15-20 seconds). Every sentence max "
    f"{MAX_SENTENCE} words. A new visual every 2-3 seconds (short scenes).\n"
    "- Open a loop in the first 3 seconds (a question or 'but here's the catch') and close it only in the last 5 "
    "seconds.\n"
    "- The last spoken line loops back to the first line (repeat its key word or number) so the replay feels "
    "seamless.\n"
    "- Evergreen: never 'today', 'this week', 'this month', 'tonight', 'tomorrow', no dates or years. Never "
    "'guaranteed'.\n"
    "- A vs B FIRST (best Short so far: 'Bronze vs Silver', 1.1K views): when the topic allows, frame it as a choice "
    "the viewer is making right now ('Bronze or Silver?', 'Debit or credit?', 'Pay the card or save?') and give "
    "the surprising answer ('the cheaper one can cost more').\n"
    "- EVERYDAY FIRST (what works on this channel): the first sentence names an everyday thing the viewer pays "
    "for (a coffee, a card swipe, a phone bill, rent, a paycheck, a tax refund, groceries) and, when the fact "
    "sheet has one, a SMALL dollar amount (never a number that isn't on the fact sheet); with no such number, the "
    "first sentence is a QUESTION about that everyday thing ('Is your rent eating your raise?'). The big total "
    "comes later. Never open with a number of $10,000+ or 'N years'. Example: 'Your $5 "
    "coffee can cost you $35.' not 'Fees can cost you $101,744.'\n"
    "- SECOND SENTENCE (analytics 2026-12-09: most viewers leave at 0:03-0:08): it answers or sharpens the hook "
    "at once with ONE short surprising fact, number or twist (max 10 words). Never background, a definition or "
    "'Let me explain' there.\n"
    "- VALUE: the viewer leaves with ONE concrete thing to do today (check one line on a statement, call one "
    "number, move one bill date, turn on one alert). Name it plainly; no vague 'be smart with money'.\n"
    "- The title names that everyday thing too ('How a $5 Coffee Turns Into $35'), not the big abstract total.\n"
    "- Never use the worn-out examples $150 at 7% or a $500 fee; invent a fresh, clearly labeled example.\n"
    "- NUMBERS (a number without a source throws the Short away): every number is either on the fact sheet, or it "
    "is ONE made-up dollar amount introduced with 'Say you have $X' / 'For example, $X' in that same sentence. "
    "No other made-up numbers: no percentages, no '0% interest', no '$80 more' worked out from a made-up rate. "
    "When unsure, say it in words ('a bit more', 'nothing') instead of a number.\n"
    "- Every sentence max 12 words: put each step in its own sentence ('Divide your balance by your limit. "
    "That's how much you use.'), never 'X to see Y'.")

__all__ = ["issues", "PROMPT", "WORDS", "spoken"]
