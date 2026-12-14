"""SHORTS topic pool, separate from the long-video batches (so Shorts never run out of topics or collide with the
batch). One idea per topic, US evergreen, facts from official sources (checked 2026-11-29). A topic is marked used
when a Short on it is APPROVED and is not used again for 60 days. Topics rotate by Finance-Psychology category,
never the category of the last 2 Shorts. Topics whose official page couldn't be checked have no facts yet: the
writer then uses no statistics (only labeled worked examples), and they come after the topics with facts."""
from __future__ import annotations

import json
import os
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
    # --- 2026-12-06: more US topics inside the pillars (studio/pillars.py) ---
    T("credit-report-errors", "Check your credit report for errors",
      "Free reports at AnnualCreditReport.com; a wrong late payment can be disputed", "Financial mistakes"),
    T("hard-vs-soft-inquiry", "Hard vs soft credit inquiries", "Checking your own score never hurts it",
      "Behavioral economics"),
    T("authorized-user", "Becoming an authorized user",
      "How a parent's old card can help a thin credit file, and the risk", "Decision-making and money"),
    T("secured-card", "Secured credit cards", "A deposit-backed card to build credit from zero",
      "Wealth-building habits"),
    T("debt-collector-rights", "Your rights with debt collectors",
      "Ask for a validation notice before you pay anything", "Decision-making and money"),
    T("deferred-interest-trap", "0% promo vs deferred interest",
      "Miss the deadline and all the back interest can land at once", "Financial mistakes"),
    T("store-card-trap", "Store credit cards at checkout", "The 'save 20% today' card and its high APR",
      "Spending psychology"),
    T("student-loan-idr", "Income-driven repayment basics", "Federal student loan payments tied to income",
      "Decision-making and money"),
    T("cosigning-risk", "Co-signing a loan", "If they miss a payment, it hits your credit", "Financial mistakes"),
    T("personal-loan-vs-card", "Personal loan vs credit card debt",
      "A fixed rate and an end date vs a revolving balance", "Decision-making and money"),
    T("credit-limit-increase", "Asking for a credit limit increase",
      "A higher limit can lower utilization if you don't spend it", "Behavioral economics"),
    T("credit-card-late-fee", "Credit card late fees", "Autopay the minimum, and call if you slip once",
      "Financial mistakes"),
    T("rent-30-percent", "The 30% rent rule", "Where the rule comes from and when it breaks",
      "Wealth-building habits"),
    T("bill-negotiation", "Call and lower your bills", "Internet, phone and insurance: one call can cut a bill",
      "Consumer behavior"),
    T("cash-envelope", "Cash envelope budgeting", "Why paying cash makes spending feel real", "Spending psychology"),
    T("no-spend-week", "A no-spend week", "One week of essentials only shows where money leaks",
      "Spending psychology"),
    T("grocery-unit-price", "Read the unit price at the grocery store", "The shelf tag that shows the real deal",
      "Consumer behavior"),
    T("two-account-system", "Two checking accounts: bills and spending", "Bills money you never touch",
      "Wealth-building habits"),
    T("true-cost-of-a-car", "The true monthly cost of a car",
      "Payment plus insurance, gas, repairs and depreciation", "Financial mistakes"),
    T("w4-withholding", "Fix your W-4 withholding", "A huge refund or a surprise bill both mean the W-4 is off",
      "Money psychology"),
    T("tax-bracket-myth", "Tax bracket myth: a raise never lowers your take-home",
      "Only the dollars above the line are taxed at the higher rate", "Behavioral economics"),
    T("standard-vs-itemized", "Standard deduction vs itemizing", "Why most people take the standard deduction",
      "Decision-making and money"),
    T("eitc-check", "Check if you qualify for the EITC", "Many eligible workers never claim it", "Money psychology"),
    T("irs-free-file", "File your taxes for free", "IRS Free File before paying for software", "Consumer behavior"),
    T("tax-refund-advance", "Tax refund advance loans", "What the fine print says before you take one",
      "Financial mistakes"),
    T("roth-vs-traditional-401k", "Roth vs traditional 401(k)", "Pay tax now or later: how to choose",
      "Decision-making and money"),
    T("vesting-schedule", "Your 401(k) vesting schedule", "Leave before you're vested and the match can disappear",
      "Financial mistakes"),
    T("401k-loan-risk", "Borrowing from your 401(k)", "What happens if you lose your job with a loan open",
      "Financial mistakes"),
    T("old-401k-rollover", "Old 401(k) from a past job", "Leave it, roll it, or cash it out: the costly one",
      "Decision-making and money"),
    T("expense-ratio-cost", "Fund fees over 30 years", "A small yearly fee is a big number over decades",
      "Investor psychology"),
    T("target-date-funds", "Target-date funds", "One fund that changes its mix as you age", "Investor psychology"),
    T("dollar-cost-averaging", "Investing a fixed amount every month", "Buying through ups and downs",
      "Investor psychology"),
    T("rule-of-72", "The rule of 72", "Divide 72 by the rate to see how fast money doubles",
      "Wealth-building habits"),
    T("irs-phone-scam", "The IRS phone scam", "The IRS doesn't call demanding gift cards", "Consumer behavior"),
    T("gift-card-scam", "Gift card payment scams", "Anyone asking for gift cards as payment is a scammer",
      "Consumer behavior"),
    T("zelle-scam", "Payment app scams", "Instant payments are hard to get back", "Financial mistakes"),
    T("fake-check-job-scam", "The fake check job scam", "A job that sends a check and asks for money back",
      "Financial mistakes"),
    T("fed-rate-and-your-card", "When the Fed moves, your card rate moves", "Most card APRs follow the prime rate",
      "Behavioral economics"),
    T("inflation-and-cash", "Inflation and your savings", "Cash in a 0% account loses buying power",
      "Money psychology"),
    T("recession-checklist", "What to do before a recession",
      "Cash cushion, high-rate debt first, no panic selling", "Decision-making and money"),
    # --- 2026-12-06: Shorts only on the 5 long-video topics; more angles for ACA and housing ---
    T("aca-premium-tax-credit", "ACA premium tax credits in plain words",
      "The credit can cut the monthly premium; it depends on income and household size", "Decision-making and money"),
    T("aca-income-estimate", "Estimate your income right on the ACA form",
      "Guess too low and you may repay part of the credit at tax time", "Financial mistakes"),
    T("aca-special-enrollment", "ACA special enrollment after a life change",
      "Losing a job plan, moving or having a baby can open a window outside open enrollment",
      "Decision-making and money"),
    T("aca-bronze-vs-silver", "Bronze vs silver ACA plans", "Low premium vs lower deductible: who each one fits",
      "Decision-making and money"),
    T("aca-cost-sharing", "Silver plan cost-sharing reductions",
      "At some incomes a silver plan lowers deductibles too, not just premiums", "Behavioral economics"),
    T("aca-deductible-vs-premium", "Premium vs deductible vs out-of-pocket max",
      "The three numbers that decide what a health plan really costs", "Consumer behavior"),
    T("aca-reconcile-at-taxes", "The ACA credit is settled on your tax return",
      "Form 1095-A and what happens if your income changed", "Financial mistakes"),
    T("aca-fake-plans", "Fake health plans that look like ACA coverage",
      "Short-term plans and scams: check HealthCare.gov first", "Consumer behavior"),
    T("pmi-basics", "What PMI is and when it ends", "Under 20% down you usually pay mortgage insurance",
      "Financial mistakes"),
    T("closing-costs", "Closing costs nobody budgets for", "Fees on top of the down payment when you buy a home",
      "Financial mistakes"),
    T("rent-vs-buy", "Renting is not throwing money away", "Owning has its own costs: interest, taxes, repairs",
      "Decision-making and money"),
    T("15-vs-30-year", "15-year vs 30-year mortgage", "Higher payment, much less interest", "Decision-making and money"),
    T("mortgage-rate-1pct", "What 1% on a mortgage rate means", "A small rate change, a big monthly difference",
      "Behavioral economics"),
    T("escrow-taxes-insurance", "Why your mortgage payment went up", "Property taxes and insurance in escrow",
      "Consumer behavior"),
    T("home-maintenance-cost", "The hidden cost of owning a home", "Repairs and upkeep every year, not just the payment",
      "Financial mistakes"),
    T("preapproval-vs-prequal", "Pre-approval vs pre-qualification", "Only one of them means a lender checked",
      "Decision-making and money"),
    T("extra-principal", "One extra mortgage payment a year", "How extra principal shortens the loan",
      "Wealth-building habits"),
    T("first-time-buyer-help", "First-time homebuyer programs", "State and local down payment help many don't check",
      "Money psychology"),
]
# Every pool Short belongs to one of the channel's pillars (studio/pillars.py); topics without one are left out.
PILLAR = {
    **{s: "debt" for s in (
        "card-interest-daily", "balance-transfer", "payday-vs-card", "credit-utilization", "minimum-payment-trap",
        "credit-score-myths", "late-payment-cost", "buy-now-pay-later", "car-loan-length", "new-vs-used-car",
        "medical-bill-check", "student-loan-basics", "debt-snowball-avalanche", "credit-card-rewards-trap",
        "closing-old-card", "wedding-holiday-debt", "credit-report-errors", "hard-vs-soft-inquiry", "authorized-user",
        "secured-card", "debt-collector-rights", "deferred-interest-trap", "store-card-trap", "student-loan-idr",
        "cosigning-risk", "personal-loan-vs-card", "credit-limit-increase", "credit-card-late-fee")},
    **{s: "budget" for s in (
        "overdraft-fees", "unclaimed-money", "sinking-funds", "lifestyle-inflation", "pay-stub", "pay-yourself-first",
        "subscription-creep", "latte-factor-real", "emergency-fund-first-500", "high-yield-savings",
        "budget-50-30-20", "zero-based-budget", "paycheck-to-paycheck", "raise-to-savings", "impulse-24h-rule",
        "sale-psychology", "anchoring-prices", "mental-accounting", "sunk-cost", "keeping-up", "bank-fees-check",
        "rent-30-percent", "bill-negotiation", "cash-envelope", "no-spend-week", "grocery-unit-price",
        "two-account-system", "true-cost-of-a-car", "minimum-wage-2027")},
    **{s: "taxes" for s in (
        "tax-refund", "side-income-taxes", "estimated-taxes", "w4-withholding", "tax-bracket-myth",
        "standard-vs-itemized", "eitc-check", "irs-free-file", "tax-refund-advance", "standard-deduction-2027")},
    **{s: "retire" for s in (
        "hsa-triple-tax", "social-security-age", "employer-match", "compound-interest-start", "index-fund-basics",
        "fear-of-investing", "selling-in-panic", "net-worth-check", "roth-vs-traditional-401k", "vesting-schedule",
        "401k-loan-risk", "old-401k-rollover", "expense-ratio-cost", "target-date-funds", "dollar-cost-averaging",
        "rule-of-72", "401k-limit-2027", "social-security-cola-2027", "hsa-limit-2027", "medicare-part-b-2027")},
    **{s: "scams" for s in (
        "credit-freeze", "phishing-bank-scam", "identity-theft-signs", "irs-phone-scam", "gift-card-scam",
        "zelle-scam", "fake-check-job-scam")},
    **{s: "economy" for s in ("tbills-ibonds", "cpi-100", "fdic-limit", "fed-rate-and-your-card",
                              "inflation-and-cash", "recession-checklist")},
}
# "New numbers for 2027" (official, announced Oct-Nov 2026): searched NOW, like the Bronze-vs-Silver Short that
# was the only one to take off (a choice people make this week). Checked 2026-12-12 on irs.gov and ssa.gov.
IRS_2027_401K = "https://www.irs.gov/newsroom/401k-limit-increases-to-25500-for-2027-ira-limit-remains-7500"
IRS_2027_TAX = ("https://www.irs.gov/newsroom/irs-releases-tax-inflation-adjustments-for-tax-year-2027-taxpayers-"
                "continue-to-benefit-from-the-working-families-tax-cuts")
SSA_COLA_2027 = "https://www.ssa.gov/news/en/mip/2026-10-01-f.html"
IRS_HSA_2027 = "https://www.irs.gov/pub/irs-drop/rp-26-24.pdf"
CMS_PARTB_2027 = "https://www.cms.gov/newsroom/fact-sheets/2027-medicare-parts-b-premiums-deductibles"
CA_MW_2027 = "https://www.gov.ca.gov/2026/07/31/governor-newsom-announces-california-will-raise-statewide-minimum-wage/"
NEW_2027 = [
    T("401k-limit-2027", "The 401(k) limit rises to $25,500 in 2027",
      "New year, new limit: up $1,000 from $24,500; the IRA limit stays $7,500. Raise your payroll contribution "
      "for January before you forget", "Decision-making and money",
      [F("The 401(k) contribution limit for 2027 is $25,500, up from $24,500 for 2026 (IRS).", "IRS",
         IRS_2027_401K, "25,500"),
       F("The limit on annual contributions to an IRA remains $7,500 for 2027 (IRS).", "IRS", IRS_2027_401K,
         "7,500")]),
    T("social-security-cola-2027", "Social Security checks rise 3.6% in January 2027",
      "The 2027 COLA is 3.6%: about $75 a month more for the average retiree, starting in January; check your "
      "notice in your my Social Security account", "Decision-making and money",
      [F("Social Security benefits will increase 3.6 percent in 2027; on average, retirement benefits will "
         "increase by about $75 per month starting in January (SSA).", "Social Security Administration",
         SSA_COLA_2027, "3.6 percent")]),
    T("standard-deduction-2027", "The 2027 standard deduction: $16,600 single, $33,200 married",
      "For tax year 2027 the standard deduction rises to $16,600 for singles and $33,200 for married couples "
      "filing jointly (returns filed in 2028); most Americans take it instead of itemizing",
      "Decision-making and money",
      [F("For tax year 2027 the standard deduction rises to $16,600 for single taxpayers and $33,200 for married "
         "couples filing jointly (IRS).", "IRS", IRS_2027_TAX, "16,600")]),
    T("hsa-limit-2027", "HSA limit 2027: $4,500 single, $9,000 family",
      "If you have a high-deductible health plan, you can put more in your HSA in 2027: $4,500 for self-only, "
      "$9,000 for family (55+ adds $1,000). Update your payroll amount in January", "Decision-making and money",
      [F("For 2027 the HSA contribution limit is $4,500 for self-only coverage and $9,000 for family coverage, "
         "up from $4,400 and $8,750 in 2026 (IRS Rev. Proc. 2026-24).", "IRS", IRS_HSA_2027, "4,500")]),
    T("medicare-part-b-2027", "Medicare Part B rises to $209.40 a month in 2027",
      "Part B goes up $6.50 to $209.40 a month and usually comes out of the Social Security check, so part of the "
      "3.6% raise is gone before you see it; the deductible rises to $292", "Decision-making and money",
      [F("The standard Medicare Part B premium will be $209.40 a month in 2027, up $6.50 from $202.90 in 2026, and "
         "the annual Part B deductible will be $292, up from $283 (CMS).", "CMS", CMS_PARTB_2027, "209.40"),
       F("Social Security benefits will increase 3.6 percent in 2027 (SSA).", "Social Security Administration",
         SSA_COLA_2027, "3.6 percent")]),
    T("minimum-wage-2027", "California's minimum wage rises to $17.40 on January 1, 2027",
      "California goes to $17.40 an hour on January 1, 2027, up from $16.90, while the federal minimum is still "
      "$7.25. If you get a raise, send the extra to savings before you get used to it", "Decision-making and money",
      [F("California's statewide minimum wage will increase to $17.40 an hour on January 1, 2027; the federal "
         "minimum wage is $7.25 an hour (Office of the Governor of California).", "Office of the Governor of "
         "California", CA_MW_2027, "17.40")]),
]
POOL += NEW_2027
_ALL_TOPICS = list(POOL)

# Shorts are ONLY about the 5 long-video topics (your choice, 2026-12-06), so every Short leads to a long video.
LONG_TOPIC = {
    **{s: "get-out-of-card-debt" for s in (
        "card-interest-daily", "balance-transfer", "payday-vs-card", "credit-utilization", "minimum-payment-trap",
        "credit-score-myths", "late-payment-cost", "buy-now-pay-later", "debt-snowball-avalanche",
        "credit-card-rewards-trap", "closing-old-card", "wedding-holiday-debt", "credit-report-errors",
        "deferred-interest-trap", "store-card-trap", "personal-loan-vs-card", "credit-limit-increase",
        "credit-card-late-fee", "fed-rate-and-your-card", "debt-collector-rights")},
    **{s: "aca-dec-15" for s in (
        "aca-premium-tax-credit", "aca-income-estimate", "aca-special-enrollment", "aca-bronze-vs-silver",
        "aca-cost-sharing", "aca-deductible-vs-premium", "aca-reconcile-at-taxes", "aca-fake-plans",
        "medical-bill-check")},
    **{s: "emergency-fund" for s in (
        "emergency-fund-first-500", "high-yield-savings", "fdic-limit", "sinking-funds", "pay-yourself-first",
        "two-account-system", "bank-fees-check", "overdraft-fees", "inflation-and-cash", "recession-checklist",
        "paycheck-to-paycheck", "no-spend-week", "raise-to-savings", "budget-50-30-20", "zero-based-budget",
        "subscription-creep", "minimum-wage-2027")},
    **{s: "roth-ira-vs-401k" for s in (
        "employer-match", "roth-vs-traditional-401k", "vesting-schedule", "401k-loan-risk", "old-401k-rollover",
        "expense-ratio-cost", "target-date-funds", "dollar-cost-averaging", "rule-of-72", "compound-interest-start",
        "index-fund-basics", "fear-of-investing", "selling-in-panic", "hsa-triple-tax", "tax-bracket-myth",
        "social-security-age", "401k-limit-2027", "social-security-cola-2027", "standard-deduction-2027",
        "hsa-limit-2027", "medicare-part-b-2027")},
    **{s: "why-houses-expensive" for s in (
        "pmi-basics", "closing-costs", "rent-vs-buy", "15-vs-30-year", "mortgage-rate-1pct", "escrow-taxes-insurance",
        "home-maintenance-cost", "preapproval-vs-prequal", "extra-principal", "first-time-buyer-help",
        "rent-30-percent")},
}
PILLAR.update({s: "budget" for s in LONG_TOPIC if LONG_TOPIC[s] == "aca-dec-15" and s not in PILLAR})
PILLAR.update({s: "economy" for s in LONG_TOPIC if LONG_TOPIC[s] == "why-houses-expensive" and s not in PILLAR})
# ACA left out (2026-12-06): its deadline is December 15, after that the Shorts would be off-season.
OFF = {"aca-dec-15"}
POOL = [t for t in _ALL_TOPICS if t.slug in LONG_TOPIC and t.slug in PILLAR and LONG_TOPIC[t.slug] not in OFF]
# Timely topics: searched NOW (a deadline), so they go FIRST until a few days before it, then they stop.
# ACA Tax Credit was the one video that got search clicks (11% CTR from search), and Dec 15 is the deadline.
TIMELY = {"aca-dec-15": date(2026, 12, 14)}       # Dec 15 is the HealthCare.gov deadline for Jan 1 coverage
# Single timely topics (the slug, not a whole long topic): first in line until the date.
TIMELY_SLUGS = {"401k-limit-2027": date(2027, 1, 31), "social-security-cola-2027": date(2027, 1, 31),
                "standard-deduction-2027": date(2027, 1, 31), "hsa-limit-2027": date(2027, 1, 31),
                "medicare-part-b-2027": date(2027, 1, 31), "minimum-wage-2027": date(2027, 1, 10)}
_TIMELY_TOPICS = [t for t in _ALL_TOPICS if t.slug in LONG_TOPIC and LONG_TOPIC[t.slug] in TIMELY]


# The channel owner's own views (Barakatullo, 2026-12-11, chosen by him; translated, nothing added).
# One line per long video; every pool Short of that long ends with it.
HOST_TAKES = {
    "aca-dec-15": "My take: many people think there's no help for them.",
    "get-out-of-card-debt": "My take: leave the card at home and pay with cash.",
    "emergency-fund": "My take: keep your emergency money in a separate account.",
    "why-houses-expensive": "My take: buy, but only with a down payment and savings set aside.",
}


def timely(day: date) -> list:
    return ([t for t in _TIMELY_TOPICS if LONG_TOPIC[t.slug] in TIMELY and day <= TIMELY[LONG_TOPIC[t.slug]]]
            + [t for t in POOL if t.slug in TIMELY_SLUGS and day <= TIMELY_SLUGS[t.slug]])


def long_topic(topic_key: str) -> str | None:
    """Which long video a pool Short belongs to ('pool_late_payment_cost' -> 'get-out-of-card-debt')."""
    return next((LONG_TOPIC[t.slug] for t in POOL if t.key == topic_key), None)


def pillar_key(topic_key: str) -> str | None:
    """The pillar of a pool Short's topic key ('pool_late_payment_cost' -> 'debt')."""
    return next((PILLAR[t.slug] for t in POOL if t.key == topic_key), None)
DAYS = 18          # ~63 topics, 3 Shorts a day: an approved topic can come back after 18 days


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


def recent_longs(store, n: int = 3) -> list:
    """The long videos of the last n pool Shorts made (oldest first)."""
    jobs = list(json.loads(store.kv_get("shorts_pool_jobs", "{}") or "{}").values())
    return [LONG_TOPIC.get(x) for x in jobs[-n:]]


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
    now = timely(day)
    ok = [t for t in POOL + now if u.get(t.slug, "") < cut and t.slug not in busy and t.slug not in taken]
    hot = {t.slug for t in now}
    if os.environ.get("SHORTS_TIMELY_ONLY", "1") != "0":   # 2026-12-14 restart: only news-of-the-week Shorts
        ok = [t for t in ok if t.slug in hot]
    try:                        # analytics: Shorts of the long topics whose Shorts get the most views go first
        from .learn import winner_topics
        win = winner_topics(store)
    except Exception:  # noqa: BLE001  no analytics yet: plain rotation
        win = set()
    recent = recent_longs(store) + [LONG_TOPIC.get(x) for x in taken]   # oldest .. newest

    def turn(t):
        """Shorts take turns between the long videos: never the long of the last Short; the longs of the last 3
        Shorts wait too (a timely long may come back every other Short)."""
        lt = LONG_TOPIC.get(t.slug)
        if recent and lt == recent[-1]:
            return 2
        return 0 if t.slug in hot else int(lt in recent[-3:])

    for pool in ([t for t in ok if t.category not in avoid_cat], ok):
        if pool:
            order = POOL + now
            return sorted(pool, key=lambda t: (t.slug not in hot, turn(t), LONG_TOPIC.get(t.slug) not in win,
                                               not t.facts, gen.get(t.slug, ""), order.index(t)))[0]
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
