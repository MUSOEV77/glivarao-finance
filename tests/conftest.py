import pytest

from glivarao.config import Settings
from glivarao.storage import JobStore


@pytest.fixture
def settings(tmp_path):
    return Settings(mode="dry-run", output_dir=tmp_path / "out", db_path=tmp_path / "db.sqlite3", fps=6,
                    tts_provider="silent", anthropic_api_key="", telegram_bot_token="",
                    telegram_approver_chat_id="", youtube_publish_enabled=False,
                    youtube_client_secrets_file=tmp_path / "none.json", youtube_token_file=tmp_path / "tok.json",
                    buffer_long=0, buffer_shorts=0,  # buffer rules are tested in test_buffer_schedule.py
                    quiet_start="00:00", quiet_end="00:00", pace_mode="monthly",  # no quiet hours: tests must not depend on the clock
                    writer="claude_api")


@pytest.fixture(autouse=True)
def _short_voice_estimate(monkeypatch):
    monkeypatch.setenv("SHORTS_TIMELY_ONLY", "0")     # the evergreen rotation rules stay tested
    """No real voicing in tests: a Short's voiced length is estimated at 150 words/min (120 words = 48 s).
    Tests about the length rules replace this with their own measurements."""
    from glivarao import daily_v2

    monkeypatch.setattr(daily_v2, "_voice_seconds", lambda script, s, out, tempo=1.0: script.word_count / 150 * 60 / tempo)


@pytest.fixture
def store(settings):
    import json

    st = JobStore(settings.db_path)
    st.kv_set("launch_done", json.dumps(list(range(1, 17))))  # research-driven by default; launch tests reset this
    st.kv_set("batch_mode", "off")      # research-driven by default; batch tests switch it on
    st.kv_set("shorts_pool", "off")     # the Shorts topic pool: tested in test_shorts_pool.py
    return st


class FakeResponse:
    def __init__(self, payload, status=200):
        self._p, self.status_code, self.text = payload, status, str(payload)

    def json(self):
        return self._p


class FakeTelegramSession:
    """Records Bot API calls and replays queued getUpdates results."""

    def __init__(self, updates=None):
        self.calls, self.updates, self._mid = [], list(updates or []), 100

    def post(self, url, json=None, data=None, files=None, timeout=None):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, json or data))
        if method == "getUpdates":
            res, self.updates = self.updates, []
            return FakeResponse({"ok": True, "result": res})
        self._mid += 1
        return FakeResponse({"ok": True, "result": {"message_id": self._mid}})


@pytest.fixture(autouse=True)
def _default_outfit():
    """Max's per-video outfit is process-wide: every test starts (and ends) with the default green sweater."""
    from glivarao.art import outfit

    outfit._STATE["i"] = 0
    yield
    outfit._STATE["i"] = 0
