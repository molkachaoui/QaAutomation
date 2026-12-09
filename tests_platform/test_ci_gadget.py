"""Intégration continue : lecture des runs GitHub (réponses simulées) et lancement."""
import pytest

from pipeline import ci


class _R:
    def __init__(self, code, payload=None):
        self.status_code, self._p = code, payload or {}
        self.ok = code < 400

    def json(self):
        return self._p


RUN = {"id": 1, "name": "Pipeline QA", "run_number": 7, "status": "completed", "conclusion": "success",
       "head_branch": "main", "event": "push", "head_sha": "abcdef123456", "display_title": "Premier run",
       "run_started_at": "2026-12-09T10:00:00Z", "updated_at": "2026-12-09T10:04:30Z",
       "html_url": "https://github.com/o/r/actions/runs/1"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    ci._CACHE.clear()
    monkeypatch.setenv("GITHUB_REPO", "o/r")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)


def test_runs_parse(monkeypatch):
    monkeypatch.setattr(ci.requests, "get", lambda *a, **k: _R(200, {"workflow_runs": [RUN]}))
    d = ci.runs()
    assert d["repo"] == "o/r" and d["runs"][0]["duration_s"] == 270 and d["runs"][0]["sha"] == "abcdef1"
    assert d["can_dispatch"] is False


def test_runs_error_is_readable(monkeypatch):
    monkeypatch.setattr(ci.requests, "get", lambda *a, **k: _R(404))
    assert "GITHUB_TOKEN" in ci.runs()["error"]


def test_dispatch_needs_token(monkeypatch):
    with pytest.raises(ValueError, match="GITHUB_TOKEN"):
        ci.dispatch()
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setattr(ci.requests, "post", lambda *a, **k: _R(204))
    assert ci.dispatch() == "o/r"
