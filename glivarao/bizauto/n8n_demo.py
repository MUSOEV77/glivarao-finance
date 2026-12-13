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

SAMPLE_EMAILS = [
    {"from": "maria.g@example.com", "subject": "Can I move my cleaning to Friday?",
     "body": "Hi, I have a cleaning on Tuesday at 10 but something came up at work. Is there anything Friday "
             "morning? Thanks, Maria"},
    {"from": "j.thompson@example.com", "subject": "Do you take Delta Dental?",
     "body": "Hello, my company just switched us to Delta Dental PPO. Are you in network? I'd like to book a "
             "checkup for me and my son. - James"},
    {"from": "kpatel@example.com", "subject": "Charged twice??",
     "body": "I was charged $180 twice for my visit on the 3rd. I've called twice and nobody called back. "
             "This is really frustrating. Please fix this. Karen Patel"},
]

SYSTEM = (f"You sort customer emails for {BUSINESS}, a small dental office. Answer ONLY with JSON: "
          '{"category": "question" | "booking" | "complaint" | "refund" | "spam", "needs_human": true | false, '
          '"reason": "<10 words>", "draft_reply": "<friendly reply under 70 words>"}. '
          "Never promise refunds, prices, insurance coverage or appointment times you don't know: say a team member "
          "will confirm. Anything about money, a complaint or a medical question: needs_human = true. "
          f"Sign replies 'The {BUSINESS} team'.")


def _node(name: str, type_: str, version: float, pos: tuple[int, int], params: dict, **extra) -> dict:
    return {"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"glv:{name}")), "name": name,
            "type": type_, "typeVersion": version, "position": list(pos), **extra}


def workflow(model: str = DEMO_MODEL_DEFAULT) -> dict:
    emails_js = ("// SAMPLE emails written for this demo (fictional business, not real customers)\n"
                 "return " + json.dumps([{"json": e} for e in SAMPLE_EMAILS], indent=2) + ";")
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
        "  return { json: { subject: emails[i]?.json.subject, category: a.category, needs_human: a.needs_human,\n"
        "    reason: a.reason, draft_reply: a.draft_reply, cost_usd: item.json.usage?.cost ?? null } };\n"
        "});")
    nodes = [
        _node("When clicking 'Execute workflow'", "n8n-nodes-base.manualTrigger", 1, (0, 0), {}),
        _node("New customer emails (samples)", "n8n-nodes-base.code", 2, (260, 0), {"jsCode": emails_js}),
        _node("AI: sort + draft reply", "n8n-nodes-base.httpRequest", 4.2, (520, 0),
              {"method": "POST", "url": "https://openrouter.ai/api/v1/chat/completions",
               "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
               "sendBody": True, "specifyBody": "json", "jsonBody": body, "options": {}},
              credentials={"httpHeaderAuth": {"id": CREDENTIAL_ID, "name": CREDENTIAL_NAME}}),
        _node("Read the AI answer", "n8n-nodes-base.code", 2, (780, 0), {"jsCode": parse_js}),
    ]
    names = [n["name"] for n in nodes]
    conns = {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}
    return {"id": WORKFLOW_ID, "name": "Customer email: sort + draft reply (demo)", "nodes": nodes,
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
