"""SHORTS topic pool, separate from the long-video batches (so Shorts never run out of topics or collide with the
batch). One idea per topic, US evergreen, facts from official sources (checked 2026-11-29). A topic is marked used
when a Short on it is APPROVED and is not used again for 60 days. Topics rotate by Finance-Psychology category,
never the category of the last 2 Shorts. Topics whose official page couldn't be checked have no facts yet: the
writer then uses no statistics (only labeled worked examples), and they come after the topics with facts."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from .launch_plan import CARD_RATE, LaunchFact

F = LaunchFact
CC = "https://www.consumerfinance.gov/ask-cfpb/how-does-my-credit-card-company-calculate-the-amount-of-interest-i-owe-en-51/"
PAYDAY = "https://www.consumerfinance.gov/ask-cfpb/what-are-the-costs-and-fees-for-a-payday-loan-en-1589/"
W4 = "https://www.irs.gov/individuals/tax-withholding-estimator"
P969 = "https://www.irs.gov/publications/p969"
CC_DAILY = F("Many credit card companies calculate the interest you owe daily, based on your average daily balance; "
             "the rate charged each day is called the daily periodic rate (CFPB).", "CFPB", CC,
             "The interest charged daily is called the daily periodic rate")
CC_GRACE = F("With a grace period, you avoid interest on purchases by paying your balance in full by the due date "
             "each month (CFPB).", "CFPB", CC, "you can avoid paying interest on purchases if you pay off your "
             "balance in full by the due date")
PAYDAY_APR = F("A payday-loan charge of $15 per $100 borrowed is common, which equals an annual percentage rate of "
               "almost 400 percent for a two-week loan (CFPB).", "CFPB", PAYDAY, "almost 400 percent")
WITHHOLD = F("The IRS says to check your withholding every January and after a major life change such as a new "
             "job, marriage or a new child.", "IRS", W4, "Check your withholding every January")
HSA_EARN = F("Interest and other earnings in a health savings account (HSA) are tax free (IRS).", "IRS", P969,
             "The interest or other earnings on the assets in the account are tax free")
HSA_OUT = F("HSA withdrawals are tax free when they pay qualified medical expenses (IRS).", "IRS", P969,
            "Distributions may be tax free if you pay qualified medical expenses")

CATEGORIES = ("Money psychology", "Behavioral economics", "Wealth-building habits", "Financial mistakes",
              "Spending psychology", "Investor psychology", "Consumer behavior", "Business psychology",
              "Wealth inequality", "Decision-making and money")


@dataclass
class PoolTopic:
    slug: str
    topic: str
    idea: str
    category: str
    facts: list[LaunchFact] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"pool_{self.slug.replace('-', '_')}"


T = PoolTopic
POOL = [
    T("overdraft-fees", "How overdraft fees work and how to avoid them",
      "One overdraft can cost more than the purchase; how to switch it off", "Financial mistakes"),
    T("card-interest-daily", "How credit card interest is charged daily",
      "Your APR is charged every day: APR divided by 365 is the daily rate", "Behavioral economics",
      [CC_DAILY, CARD_RATE, CC_GRACE]),
    T("credit-freeze", "Freeze your credit for free at all 3 bureaus",
      "A free freeze at Equifax, Experian and TransUnion stops new accounts in your name",
      "Decision-making and money"),
    T("tax-refund", "Your tax refund is your own money",
      "A big refund means you lent the government your paycheck; adjust withholding", "Money psychology", [WITHHOLD]),
    T("hsa-triple-tax", "HSA: the triple tax advantage",
      "Money goes in, grows and comes out for medical bills without tax", "Wealth-building habits",
      [HSA_EARN, HSA_OUT]),
    T("tbills-ibonds", "Treasury bills and I bonds basics",
      "You can buy Treasury bills and I bonds directly from TreasuryDirect", "Investor psychology"),
    T("social-security-age", "Social Security at 62 vs 67 vs 70",
      "Claiming age changes your monthly check for life", "Decision-making and money"),
    T("balance-transfer", "Balance transfer cards: the fee and the deadline",
      "The 0% offer has a transfer fee and an end date; the math decides", "Consumer behavior", [CARD_RATE]),
    T("payday-vs-card", "Payday loan APR vs credit card APR",
      "A two-week payday loan costs far more per year than a card", "Financial mistakes", [PAYDAY_APR, CARD_RATE]),
    T("credit-utilization", "Credit utilization: what the ratio means",
      "How much of your limit you use, and why the ratio matters", "Behavioral economics", [CARD_RATE]),
    T("unclaimed-money", "Unclaimed money: search your state's list",
      "States hold forgotten deposits and refunds you can claim for free", "Money psychology"),
    T("term-vs-whole-life", "Term vs whole life insurance",
      "What each one actually buys you, in plain words", "Consumer behavior"),
    T("sinking-funds", "Sinking funds for known yearly bills",
      "Split known yearly bills into small monthly amounts", "Wealth-building habits"),
    T("lifestyle-inflation", "Lifestyle inflation after a raise",
      "Why a raise often disappears, and the rule that keeps part of it", "Spending psychology"),
    T("pay-stub", "Check your pay stub: what each line means",
      "Gross, taxes, deductions and net: read your stub in 30 seconds", "Business psychology", [WITHHOLD]),
    T("car-insurance-up", "Car insurance: why premiums went up",
      "What drives your premium and the questions that can lower it", "Consumer behavior"),
    T("cpi-100", "What $100 buys now vs 5 years ago",
      "Inflation quietly shrinks what the same $100 buys", "Wealth inequality"),
    T("pay-yourself-first", "Pay yourself first: automate savings on payday",
      "Move savings out on payday, before you can spend it", "Wealth-building habits"),
    T("minimum-payment-trap", "The minimum payment trap",
      "Paying only the minimum keeps most of the balance and the interest alive", "Financial mistakes"),
    T("credit-score-myths", "Credit score myths",
      "Checking your own score does not hurt it; what actually moves it", "Behavioral economics"),
    T("late-payment-cost", "What one late payment really costs",
      "A late fee plus a possible penalty rate and a credit report mark", "Financial mistakes"),
    T("buy-now-pay-later", "Buy now, pay later: the hidden catch",
      "Splitting a purchase makes it feel cheaper than it is", "Spending psychology"),
    T("subscription-creep", "Subscription creep",
      "Small monthly charges you forgot add up to a yearly bill", "Spending psychology"),
    T("latte-factor-real", "Small daily spending vs big decisions",
      "Why rent, car and housing choices beat cutting coffee", "Decision-making and money"),
    T("emergency-fund-first-500", "Your first $500 emergency cushion",
      "A small cushion first stops one surprise bill becoming debt", "Wealth-building habits"),
    T("high-yield-savings", "High-yield savings vs regular savings",
      "The same money can earn very different interest at different banks", "Wealth-building habits"),
    T("fdic-limit", "FDIC insurance: what is covered",
      "Deposits are insured per depositor, per bank, per ownership category", "Decision-making and money"),
    T("employer-match", "The 401(k) match is part of your pay",
      "Not taking the full match leaves part of your pay unclaimed", "Wealth-building habits"),
    T("compound-interest-start", "Why starting early matters",
      "Time does more work than the amount you add", "Investor psychology"),
    T("index-fund-basics", "Index funds in plain words",
      "One fund that holds many companies at low cost", "Investor psychology"),
    T("fear-of-investing", "Why people are scared to invest",
      "Loss aversion: losses feel twice as strong as gains", "Investor psychology"),
    T("selling-in-panic", "Selling when markets drop",
      "Panic selling locks in a loss that might have been temporary", "Investor psychology"),
    T("car-loan-length", "Long car loans: the 84-month trap",
      "A lower monthly payment can mean paying far more in total", "Consumer behavior"),
    T("new-vs-used-car", "New vs used car",
      "Depreciation is the biggest cost of a new car", "Consumer behavior"),
    T("renters-insurance", "Renters insurance is cheap protection",
      "It can cover your belongings and liability for a small monthly cost", "Consumer behavior"),
    T("deductible-choice", "Picking an insurance deductible",
      "A higher deductible lowers the premium but raises what you pay first", "Decision-making and money"),
    T("medical-bill-check", "Check your medical bill before you pay",
      "Ask for an itemized bill and question errors", "Financial mistakes"),
    T("phishing-bank-scam", "The fake bank text scam",
      "Your bank will not ask for your code by text; how to check", "Consumer behavior"),
    T("identity-theft-signs", "Signs your identity was stolen",
      "Strange bills or accounts you did not open; what to do first", "Decision-making and money"),
    T("budget-50-30-20", "The 50/30/20 budget in 30 seconds",
      "Needs, wants and savings as simple shares of take-home pay", "Wealth-building habits"),
    T("zero-based-budget", "Give every dollar a job",
      "Plan the whole paycheck before the month starts", "Wealth-building habits"),
    T("paycheck-to-paycheck", "Why so many live paycheck to paycheck",
      "Fixed costs rise with income unless you plan the gap", "Money psychology"),
    T("raise-to-savings", "Save half of every raise",
      "Send part of each raise to savings before you get used to it", "Spending psychology"),
    T("impulse-24h-rule", "The 24-hour rule for impulse buys",
      "Waiting a day kills most impulse purchases", "Spending psychology"),
    T("sale-psychology", "Why sales make you spend more",
      "A discount feels like saving even when you didn't need the item", "Consumer behavior"),
    T("anchoring-prices", "Price anchoring",
      "The first price you see shapes what feels cheap", "Behavioral economics"),
    T("mental-accounting", "Mental accounting",
      "Treating a refund or bonus as free money", "Behavioral economics"),
    T("sunk-cost", "The sunk cost trap",
      "Money already spent should not decide the next choice", "Decision-making and money"),
    T("keeping-up", "Keeping up with others",
      "Comparing your spending to friends quietly raises your costs", "Wealth inequality"),
    T("net-worth-check", "Know your net worth",
      "What you own minus what you owe, in one number", "Wealth-building habits"),
    T("side-income-taxes", "Side income and taxes",
      "Side gig income is usually taxable; set some aside", "Business psychology"),
    T("estimated-taxes", "Estimated taxes for freelancers",
      "Freelancers may need to pay tax during the year, not only in April", "Business psychology"),
    T("student-loan-basics", "Student loan interest basics",
      "How interest builds while you are not paying", "Financial mistakes"),
    T("debt-snowball-avalanche", "Debt snowball vs avalanche",
      "Smallest balance first or highest rate first", "Decision-making and money"),
    T("credit-card-rewards-trap", "Credit card rewards trap",
      "Points are worth less than the interest if you carry a balance", "Spending psychology"),
    T("closing-old-card", "Should you close an old credit card?",
      "Closing a card can change your utilization and history", "Behavioral economics"),
    T("bank-fees-check", "Bank fees you can avoid",
      "Monthly fees, ATM fees and overdraft fees add up", "Financial mistakes"),
    T("wedding-holiday-debt", "Holiday spending hangover",
      "Gifts on a card can follow you for months", "Spending psychology"),
]
DAYS = 60


def active(store) -> bool:
    """Daily Shorts use the pool (on by default; `shorts_pool` = off in the kv table switches it off)."""
    return store.kv_get("shorts_pool", "on") != "off"


def get(slug: str) -> PoolTopic:
    return next(t for t in POOL if t.slug == slug)


def used(store) -> dict:
    return json.loads(store.kv_get("shorts_pool_used", "{}") or "{}")


def mark_used(store, slug: str, day: date) -> None:
    u = used(store)
    u[slug] = day.isoformat()
    store.kv_set("shorts_pool_used", json.dumps(u))


def recent_categories(store, n: int = 2) -> list[str]:
    return json.loads(store.kv_get("shorts_pool_cats", "[]"))[-n:]


IN_REVIEW = ("scripted", "rendered", "pending_approval", "held")


def in_review(store) -> set[str]:
    """Pool topics whose Short is waiting for your decision (not free, not used either)."""
    out = set()
    for jid, slug in json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}").items():
        try:
            st = getattr(store.get(jid).status, "value", "")
        except KeyError:
            continue
        if st in IN_REVIEW:
            out.add(slug)
    return out


def next_topic(store, day: date, taken: tuple = ()) -> PoolTopic | None:
    """The next pool topic: not APPROVED within 60 days, not waiting in review, not in `taken` (tried in this run),
    not the category of the last 2 Shorts when avoidable; topics with official facts first, least recently tried
    first. Failed, rejected and truncated attempts never block a topic."""
    cut = (day - timedelta(days=DAYS)).isoformat()
    u = used(store)
    gen = json.loads(store.kv_get("shorts_pool_generated", "{}") or "{}")
    avoid_cat = set(recent_categories(store))
    busy = in_review(store)
    ok = [t for t in POOL if u.get(t.slug, "") < cut and t.slug not in busy and t.slug not in taken]
    for pool in ([t for t in ok if t.category not in avoid_cat], ok):
        if pool:
            return sorted(pool, key=lambda t: (not t.facts, gen.get(t.slug, ""), POOL.index(t)))[0]
    return None


def free_count(store, day: date) -> int:
    cut = (day - timedelta(days=DAYS)).isoformat()
    u, busy = used(store), in_review(store)
    return sum(1 for t in POOL if u.get(t.slug, "") < cut and t.slug not in busy)


def note_generated(store, t: PoolTopic, day: date) -> None:
    g = json.loads(store.kv_get("shorts_pool_generated", "{}") or "{}")
    g[t.slug] = day.isoformat()
    store.kv_set("shorts_pool_generated", json.dumps(g))
    cats = json.loads(store.kv_get("shorts_pool_cats", "[]")) + [t.category]
    store.kv_set("shorts_pool_cats", json.dumps(cats[-20:]))


def card(t: PoolTopic) -> dict:
    return {"key": t.key, "topic": t.topic, "category": t.category, "market": "US", "score": 100.0,
            "confidence": "high", "news": False, "why": [f"Shorts pool: {t.topic} ({t.category})"],
            "angle": f"ONE idea only: {t.idea}.", "affiliate_category": "budgeting app", "viewer_questions": [],
            "documented_problems": [], "launch_facts": [asdict(f) for f in t.facts],
            "sources": ["Shorts pool (official US sources)"], "pool": t.slug}


def link_job(store, job_id: str, slug: str) -> None:
    j = json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}")
    j[job_id] = slug
    store.kv_set("shorts_pool_jobs", json.dumps(j))


def on_approved(store, job_id: str, day: date | None = None) -> str | None:
    """You approved a pool Short: its topic is used (not again for 60 days). Returns the topic slug."""
    slug = json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}").get(job_id)
    if slug:
        mark_used(store, slug, day or date.today())
    return slug


def release(store, job_id: str) -> str | None:
    """The Short was rejected or failed: its topic is free again (and not marked used)."""
    slug = json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}").get(job_id)
    if not slug:
        return None
    u = used(store)
    if slug in u:
        approved = [j for j, x in json.loads(store.kv_get("shorts_pool_jobs", "{}")).items() if x == slug and j != job_id
                    and getattr(_status(store, j), "value", "") in ("approved", "published")]
        if not approved:
            del u[slug]
            store.kv_set("shorts_pool_used", json.dumps(u))
    return slug


def _status(store, job_id):
    try:
        return store.get(job_id).status
    except KeyError:
        return None


def slug_of_key(key: str) -> str | None:
    return next((t.slug for t in POOL if t.key == key), None)


__all__ = ["active", "POOL", "CATEGORIES", "next_topic", "card", "mark_used", "note_generated", "used", "get", "slug_of_key", "link_job",
           "on_approved", "release", "in_review", "free_count"]
