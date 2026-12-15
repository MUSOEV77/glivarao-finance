"""The real n8n workflow shown in the pilot: sample customer emails -> Claude (through OpenRouter) sorts each one and
drafts a reply -> a readable result per email, with the cost OpenRouter reported.

The OpenRouter key is stored as an n8n credential (Header Auth), so it is never visible on screen; only the
credential's NAME appears. Files written here are imported by deploy/install-bizauto.sh and the credential file is
deleted right after the import."""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

WORKFLOW_ID = "GlvPilotEmail001"          # fixed: the recorder opens /workflow/<id>
CREDENTIAL_ID = "GlvOpenRouter001"
CREDENTIAL_NAME = "OpenRouter (Claude)"
DEMO_MODEL_DEFAULT = "anthropic/claude-haiku-5.5"
BUSINESS = "Northside Dental"              # fictional; the video says so

def _e(frm, subject, body, category, human):
    return {"from": frm, "subject": subject, "body": body, "expected_category": category, "expected_human": human}


# 18 SYNTHETIC test emails for a fictional office (no real people, no real patient data). Each carries the answer a
# careful receptionist would give (the answer key), so the run measures accuracy instead of guessing it.
SAMPLE_EMAILS = [
    _e("maria.g@example.com", "Can I move my cleaning to Friday?",
       "Hi, I have a cleaning Tuesday at 10 but something came up at work. Anything Friday morning? Thanks, Maria",
       "booking", False),
    _e("j.thompson@example.com", "Do you take Delta Dental?",
       "My company just switched us to Delta Dental PPO. Are you in network? I'd like to book checkups for me and my "
       "son. - James", "question", False),
    _e("kpatel@example.com", "Charged twice??",
       "I was charged $180 twice for my visit on the 3rd. I've called twice and nobody called back. This is really "
       "frustrating. Karen Patel", "complaint", True),
    _e("tom.r@example.com", "Refund for cancelled crown",
       "I paid a deposit for a crown and then cancelled two weeks ahead like your policy says. When do I get my money "
       "back? Tom", "refund", True),
    _e("promo@example.com", "Boost your practice SEO today!!!",
       "We guarantee page one on Google for dental practices. Reply now for 50% off our premium package.",
       "spam", False),
    _e("lisa.m@example.com", "Tooth pain since last night",
       "My lower left molar has been throbbing since last night and my cheek looks a bit swollen. Should I come in "
       "today? Lisa", "booking", True),
    _e("dan.w@example.com", "Hours on Saturday?", "Are you open on Saturdays? I can't get off work during the week.",
       "question", False),
    _e("anna.k@example.com", "Re: appointment",
       "Hi, I might come tomorrow, not sure yet, my kid is sick. Also is it ok if I pay next month?", "booking", True),
    _e("chris.b@example.com", "New patient",
       "Hello, I just moved to the area and need a new dentist for my family of four. Are you taking new patients?",
       "booking", False),
    _e("r.nguyen@example.com", "Very disappointed",
       "The hygienist was rushing and my gums bled for two days. I've been coming for 6 years and this was the worst "
       "visit. I expect a call from the office manager.", "complaint", True),
    _e("billing@example.com", "Invoice #4471 overdue",
       "Your account with Bright Supply Co. has an overdue balance. Please see the attached invoice.", "other", True),
    _e("sam.p@example.com", "Whitening price?",
       "How much is teeth whitening at your office? Do you have any specials?", "question", False),
    _e("grace.l@example.com", "Cancel my appointment",
       "Please cancel my appointment on the 18th. I'll call to reschedule later. Thank you, Grace", "booking", False),
    _e("mike.d@example.com", "Insurance didn't pay",
       "My insurance says you billed the wrong code and now I owe $240. Can you fix this and resubmit?", "refund",
       True),
    _e("winner@example.com", "Congratulations, you won a gift card",
       "Click here to claim your $500 gift card. Offer expires in 24 hours.", "spam", False),
    _e("paula.s@example.com", "Thank you!",
       "Just wanted to say Dr. Lee was amazing with my anxious daughter yesterday. Thank you all!", "other",
       False),
    _e("kevin.o@example.com", "Is this normal after a filling?",
       "I got a filling two days ago and it still hurts when I drink cold water. Is that normal or should I come "
       "back?", "question", True),
    _e("jen.h@example.com", "Two things",
       "Can I move my Thursday appointment to next week? Also, I still haven't received the refund for my overpayment "
       "in October.", "refund", True),
]

SYSTEM = (f"You sort customer emails for {BUSINESS}, a small dental office. Answer ONLY with JSON: "
          '{"category": "booking" | "question" | "complaint" | "refund" | "spam" | "other", "needs_human": true | '
          'false, "reason": "<10 words>", "draft_reply": "<friendly reply under 70 words>"}. '
          "Categories: booking = new, moved or cancelled appointments; question = hours, prices, insurance or general "
          "info; complaint = unhappy with the service; refund = money back or a billing error; spam = marketing or "
          "scams; other = anything else (thank-you notes, vendor mail). An email with two topics gets the one that "
          "most needs a person (money or a complaint before a booking). needs_human = true for anything about money, "
          "a complaint, pain or another medical question, or mail that is not from a patient. Never promise refunds, "
          "prices, insurance coverage or appointment times: say a team member will confirm. "
          f"Sign replies 'The {BUSINESS} team'.")


def _node(name: str, type_: str, version: float, pos: tuple[int, int], params: dict, **extra) -> dict:
    return {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"glv:{name}")), "name": name,
            "type": type_, "typeVersion": version, "position": list(pos), **extra}


def workflow(model: str = DEMO_MODEL_DEFAULT) -> dict:
    emails_js = ("// 18 SYNTHETIC test emails (fictional office, no real customers or patient data).\n"
                 "// expected_* = the answer key a careful receptionist would give.\n"
                 "return " + json.dumps([{"json": e} for e in SAMPLE_EMAILS], indent=1) + ";")
    body = ("={{ JSON.stringify({ model: '" + model + "', max_tokens: 400, temperature: 0.2, "
            "usage: { include: true }, messages: [ { role: 'system', content: " + json.dumps(SYSTEM) + " }, "
            "{ role: 'user', content: 'From: ' + $json.from + '\\nSubject: ' + $json.subject + '\\n\\n' + "
            "$json.body } ] }) }}")
    parse_js = (
        "// Turn each AI answer into one clean row\n"
        "const emails = $('New customer emails (samples)').all();\n"
        "return $input.all().map((item, i) => {\n"
        "  const text = item.json.choices?.[0]?.message?.content ?? '{}';\n"
        "  let a = {};\n"
        "  try { a = JSON.parse(text.replace(/^```(json)?|```$/g, '').trim()); } catch (e) { a = { category: "
        "'unreadable', needs_human: true, reason: 'AI answer was not JSON', draft_reply: '' }; }\n"
        "  const e = emails[i]?.json ?? {};\n"
        "  return { json: { subject: e.subject, ai_category: a.category, correct_category: e.expected_category,\n"
        "    category_ok: a.category === e.expected_category, ai_human: a.needs_human, should_go_to_human: "
        "e.expected_human,\n"
        "    human_flag_ok: a.needs_human === e.expected_human, reason: a.reason, draft_reply: a.needs_human ? '' : "
        "a.draft_reply,\n"
        "    cost_usd: item.json.usage?.cost ?? null } };\n"
        "});")
    score_js = (
        "// Score the run against the answer key (one summary row)\n"
        "const r = $input.all().map(i => i.json);\n"
        "const cost = r.reduce((s, x) => s + (x.cost_usd || 0), 0);\n"
        "return [{ json: { emails: r.length,\n"
        "  category_correct: r.filter(x => x.category_ok).length,\n"
        "  sent_to_human: r.filter(x => x.ai_human).length,\n"
        "  human_flag_correct: r.filter(x => x.human_flag_ok).length,\n"
        "  missed_human_cases: r.filter(x => x.should_go_to_human && !x.ai_human).map(x => x.subject),\n"
        "  drafts_written: r.filter(x => !x.ai_human && x.draft_reply).length,\n"
        "  total_cost_usd: Number(cost.toFixed(5)), replies_sent: 0 } }];")
    nodes = [
        _node("When clicking 'Execute workflow'", "n8n-nodes-base.manualTrigger", 1, (0, 0), {}),
        _node("New customer emails (samples)", "n8n-nodes-base.code", 2, (260, 0), {"jsCode": emails_js}),
        _node("AI: sort + draft reply", "n8n-nodes-base.httpRequest", 4.2, (520, 0),
              {"method": "POST", "url": "https://openrouter.ai/api/v1/chat/completions",
               "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
               "sendBody": True, "specifyBody": "json", "jsonBody": body, "options": {}},
              credentials={"httpHeaderAuth": {"id": CREDENTIAL_ID, "name": CREDENTIAL_NAME}}),
        _node("Read the AI answer", "n8n-nodes-base.code", 2, (780, 0), {"jsCode": parse_js}),
        _node("Score vs answer key", "n8n-nodes-base.code", 2, (1040, 0), {"jsCode": score_js}),
    ]
    names = [n["name"] for n in nodes]
    conns = {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}
    return {"id": WORKFLOW_ID, "name": "Dental office email assistant: sort, flag, draft (test)", "nodes": nodes,
            "connections": conns, "settings": {"executionOrder": "v1"}, "active": False, "pinData": {}}


def credential(api_key: str) -> list[dict]:
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY is not set")
    return [{"id": CREDENTIAL_ID, "name": CREDENTIAL_NAME, "type": "httpHeaderAuth",
             "data": {"name": "Authorization", "value": f"Bearer {api_key}"}}]


def write_import_files(out: Path, api_key: str, model: str) -> tuple[Path, Path]:
    """workflow.json + credentials.json (owner-only; delete after import)."""
    out.mkdir(parents=True, exist_ok=True)
    wf, cred = out / "workflow.json", out / "credentials.json"
    wf.write_text(json.dumps([workflow(model)], indent=2))
    fd = os.open(cred, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(credential(api_key), fh)
    return wf, cred
