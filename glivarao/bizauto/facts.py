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
    slug="dental-email-assistant",
    title_idea="I Built an AI Email Assistant for a Dental Office (n8n + Claude)",
    angle=("Channel: AI automation for US local service businesses (dental offices, salons). Business outcome first, "
           "technology second. We ran a real n8n workflow on our own server over 18 SYNTHETIC test emails written "
           "for a fictional dental office (Northside Dental; say plainly they are fake), including hard and "
           "ambiguous cases. Claude sorted each email, flagged the ones a person must handle, and drafted the "
           "rest; a final step scored every answer against an answer key. Show the score in the first 20 seconds, "
           "then the front-desk problem, then the workflow, the live run, good answers AND mistakes, the real cost "
           "and the limits. Nothing is ever sent automatically. A free workflow template is offered in the "
           "description. Calm, practical, no hype."),
    audience=("US owners and office managers of dental offices, salons and other local service businesses, 30-60, "
              "not programmers"),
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
        "All 18 emails are synthetic tests we wrote for a fictional office; no real customers or patient data.",
        "This setup is NOT HIPAA compliant; do not run real patient information through it without checking the "
        "rules that apply to your office.",
        "The workflow DRAFTS replies; in this demo nothing is sent. Connecting Gmail or Outlook is a separate step "
        "and a human should approve replies at first.",
        "AI can misread an email or sound wrong; anything about money, complaints or medical questions goes to a "
        "person.",
        "Self-hosting needs a server and basic upkeep; n8n Cloud is the paid option if you don't want that.",
        "Never paste customer data into tools you haven't checked for privacy rules that apply to your business.",
    ],
)
