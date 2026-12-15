import json

from glivarao.bizauto import n8n_demo, script
from glivarao.bizauto.facts import PILOT
from glivarao.bizauto.pilot import _headline, _stat_parts
from glivarao.bizauto.record import _unflatten


def test_workflow_is_importable_and_never_holds_the_key():
    wf = n8n_demo.workflow("anthropic/claude-x")
    names = [n["name"] for n in wf["nodes"]]
    assert wf["id"] == n8n_demo.WORKFLOW_ID and len(names) == 5 and len(n8n_demo.SAMPLE_EMAILS) == 18
    assert all(e["from"].endswith("@example.com") for e in n8n_demo.SAMPLE_EMAILS)   # synthetic only
    assert all(a in wf["connections"] for a in names[:-1])
    body = wf["nodes"][2]["parameters"]["jsonBody"]
    assert body.count("{{") == 1 and body.count("}}") == 1 and "sk-" not in json.dumps(wf)
    assert wf["nodes"][2]["credentials"]["httpHeaderAuth"]["id"] == n8n_demo.CREDENTIAL_ID


def test_credential_file_is_owner_only(tmp_path):
    wf, cred = n8n_demo.write_import_files(tmp_path, "sk-or-test", "m")
    assert oct(cred.stat().st_mode)[-3:] == "600" and "sk-or-test" not in wf.read_text()


def test_unflatten_reads_n8n_execution_data():
    flat = json.dumps([{"a": "1", "b": 2}, {"c": "2"}, "hello"])
    assert _unflatten(flat) == {"a": {"c": "hello"}, "b": 2}


def _sb(words_per_scene=45, numbers=""):
    secs = script.SECTIONS
    scenes = []
    for i in range(35):
        sec = secs[min(i // 5, 6)]
        vis = "screen" if sec == "demo" else ["stock", "title", "diagram"][i % 3]
        scenes.append({"n": i + 1, "section": sec, "visual": vis, "stock_query": f"q{i}",
                       "screen_step": "open_result" if vis == "screen" else "", "camera": "static", "background": "",
                       "on_screen_text": "", "narration": ("word " * (words_per_scene - 1)) + "end" + numbers,
                       "sfx": "", "transition": "", "assets": "", "diagram_nodes": []})
    return {"titles": ["a", "b", "c"], "thumbnails": [{"text": "a b", "concept": "", "uses": "stat"}] * 2,
            "scenes": scenes,
            "shorts": [{"scenes": [1, 2], "hook_text": "x", "title": "t", "script": "word " * 70}] * 3}


REC = {"steps": [{"step": "open_result", "t": 0, "ok": True, "note": ""}], "results": []}


def test_storyboard_checks_pass_and_catch_invented_numbers():
    assert script.check(_sb(), PILOT, REC) == []
    probs = script.check(_sb(numbers=" saves 37%"), PILOT, REC)
    assert any("37%" in p for p in probs)
    assert any("words" in p for p in script.check(_sb(words_per_scene=10), PILOT, REC))


def test_cards_never_cut_words():
    assert _headline("Your inbox eats ten hours every single week. Here's why.") == "Your inbox eats ten hours every single..."
    assert _stat_parts("Over 10 hours a week") == ("10+", "hours a week")
