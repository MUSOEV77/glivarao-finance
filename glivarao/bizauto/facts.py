"""Pilot topic and its verified fact sheet (checked 2026-12-13). Every number the narration may use is here or comes
from the real recorded demo (the AI's answers and the cost OpenRouter reported for that run)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Fact:
    text: str
    source: str
    url: str


@dataclass
class Topic:
    slug: str
    title_idea: str
    angle: str
    audience: str
    facts: list[Fact] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)      # honest limitations the video must say


PILOT = Topic(
    slug="email-autoreply-n8n",
    title_idea="I built an AI that sorts customer emails and drafts the replies (n8n, self-hosted)",
    angle=("A small business owner loses hours a week answering the same customer emails. We build a real n8n "
           "workflow on our own server that reads incoming customer emails, sorts each one (question, booking, "
           "complaint, refund, spam), flags the ones a human must handle, and drafts a short reply for the rest. "
           "We run it live on three SAMPLE emails we wrote for a fictional dental office (say so plainly) and show "
           "exactly what came back, what it cost, and where it falls short. Calm, practical, no hype."),
    audience="US small-business owners and operators (dentists, salons, agencies, shops), 30-60, not programmers",
    facts=[
        Fact("A 2023 Slack survey found employees spend over 10 hours a week drafting emails, sending about 112 "
             "emails a week at roughly five minutes each.", "Slack survey via Fox News (Oct 13, 2023)",
             "https://www.foxnews.com/lifestyle/employees-spend-over-10-hours-week-drafting-emails-less-than-half-"
             "fully-read-study-says"),
        Fact("n8n's self-hosted Community edition is free, with almost the complete feature set; you run it on "
             "your own server.", "n8n documentation", "https://docs.n8n.io/choose-how-to-use-n8n"),
        Fact("n8n Cloud Starter costs 20 euros a month billed annually and includes 2,500 workflow executions; "
             "Pro is 50 euros a month billed annually for 10,000 executions.", "n8n pricing page (Dec 2026)",
             "https://n8n.io/pricing/"),
        Fact("Self-hosting means you pay for your own server and you are responsible for keeping it running and "
             "updated.", "n8n documentation", "https://docs.n8n.io/choose-how-to-use-n8n"),
    ],
    limits=[
        "The emails in the demo are samples we wrote for a fictional business, not real customers.",
        "The workflow DRAFTS replies; in this demo nothing is sent. Connecting Gmail or Outlook is a separate step "
        "and a human should approve replies at first.",
        "AI can misread an email or sound wrong; anything about money, complaints or medical questions goes to a "
        "person.",
        "Self-hosting needs a server and basic upkeep; n8n Cloud is the paid option if you don't want that.",
        "Never paste customer data into tools you haven't checked for privacy rules that apply to your business.",
    ],
)
