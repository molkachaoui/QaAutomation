"""Fixtures communes aux tests générés.

- Si BASE_URL est défini, les tests ciblent une API déjà démarrée (ex. conteneur Docker).
- Sinon, l'API est démarrée dans ce processus sur un port libre, avec une base SQLite
  temporaire : c'est ce mode qui permet de mesurer la couverture et le score de mutation.

Le plugin écrit aussi reports/results.json (résultat de chaque test + cas de test liés).
"""
import itertools
import json
import os
import random
import tempfile
import threading
import time
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
_counter = itertools.count()
_RUN = f"{int(time.time() * 1000) % 10**7:07d}{random.randint(0, 99):02d}"


def pytest_configure(config):
    config.addinivalue_line("markers", "case(id): identifiant du cas de test (TC-REQ-XX-NN)")
    config._qa_results = []


class Api:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", 10)
        return self.session.request(method, self.base_url + path, **kwargs)

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def put(self, path, **kw):
        return self.request("PUT", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)


def _start_local_server():
    from werkzeug.serving import make_server

    from app import create_app

    tmp = tempfile.mkdtemp(prefix="qa-db-")
    app = create_app(os.path.join(tmp, "test.db"))
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


@pytest.fixture(scope="session")
def base_url():
    url = os.environ.get("BASE_URL")
    if url:
        yield url
        return
    server, url = _start_local_server()
    yield url
    server.shutdown()


@pytest.fixture(scope="session")
def api(base_url):
    client = Api(base_url)
    for _ in range(50):
        try:
            if client.get("/health").status_code == 200:
                break
        except requests.ConnectionError:
            time.sleep(0.2)
    return client


@pytest.fixture
def unique_isbn():
    def _make():
        # 9 chiffres d'exécution + 4 chiffres de compteur = 13 chiffres
        return f"{_RUN}{next(_counter) % 10**4:04d}"
    return _make


@pytest.fixture
def unique_email():
    def _make():
        return f"membre{_RUN}{next(_counter)}@example.com"
    return _make


@pytest.fixture
def make_book(api, unique_isbn):
    def _make(**overrides):
        payload = {"isbn": unique_isbn(), "title": "Le Petit Prince",
                   "author": "Antoine de Saint-Exupéry", "total_copies": 2}
        payload.update(overrides)
        resp = api.post("/books", json=payload)
        assert resp.status_code == 201, resp.text
        return resp.json()
    return _make


@pytest.fixture
def make_member(api, unique_email):
    def _make(**overrides):
        payload = {"name": "Alice Martin", "email": unique_email()}
        payload.update(overrides)
        resp = api.post("/members", json=payload)
        assert resp.status_code == 201, resp.text
        return resp.json()
    return _make


# ------------------------------------------------------------- export des résultats
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    cases = [m.args[0] for m in item.iter_markers("case")]
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        status = report.outcome
        if report.when == "setup" and report.outcome == "failed":
            status = "error"
        item.config._qa_results.append({
            "nodeid": item.nodeid,
            "cases": cases,
            "outcome": status,
            "duration": round(report.duration, 4),
            "message": str(report.longrepr)[-500:] if report.failed else "",
        })


def pytest_sessionfinish(session):
    # Pas d'écriture pendant les mutations (mutmut définit MUTANT_UNDER_TEST)
    if os.environ.get("MUTANT_UNDER_TEST") or not session.config._qa_results:
        return
    out = ROOT / os.environ.get("QA_RESULTS_FILE", "reports/results.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "target": os.environ.get("BASE_URL", "in-process"),
        "tests": session.config._qa_results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
