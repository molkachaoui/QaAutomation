"""Fixtures Playwright des scripts automatisés de l'application User Management.

- L'application est démarrée dans ce processus sur un port libre, en mode test, avec une base
  SQLite temporaire ; la base est réinitialisée avant CHAQUE test (données reproductibles).
- Navigateur Chromium sans interface (headless) ; PW_HEADED=1 pour voir le navigateur.
- En cas d'échec : capture d'écran et trace Playwright dans QA_ARTIFACTS_DIR.
- Les scripts portent un identifiant stable @pytest.mark.script("TC001"). Le lien vers les cas
  de test validés passe par la correspondance validée par un humain (QA_CASE_MAPPING), et non par
  la numérotation produite par l'IA, qui peut changer d'une génération à l'autre.
- Comme tests/conftest.py, le plugin écrit le résultat de chaque test dans QA_RESULTS_FILE.
"""
import json
import os
import tempfile
import threading
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]


def _root():
    # l'instantané d'une campagne vit dans data/executions/RUN-XXX/snapshot/... : on remonte au dépôt
    p = Path(os.environ.get("QA_ROOT", ROOT))
    return p


def pytest_configure(config):
    config.addinivalue_line("markers", "script(id): identifiant stable du script automatisé (TC001…)")
    config.addinivalue_line("markers", "case(id): identifiant d'un cas de test validé")
    config._qa_results = []
    mapping_file = os.environ.get("QA_CASE_MAPPING")
    mapping = {}
    if mapping_file and Path(mapping_file).exists():
        mapping = json.loads(Path(mapping_file).read_text(encoding="utf-8"))
    by_script = {}
    for case_id, scripts in (mapping.get("cases") or {}).items():
        for s in scripts:
            by_script.setdefault(s, []).append(case_id)
    config._qa_by_script = by_script


@pytest.fixture(scope="session")
def base_url():
    url = os.environ.get("USERMGMT_URL")
    if url:
        yield url.rstrip("/")
        return
    from werkzeug.serving import make_server

    from usermgmt import create_app
    app = create_app(os.path.join(tempfile.mkdtemp(prefix="qa-um-"), "test.db"), testing=True)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        kwargs = {"headless": os.environ.get("PW_HEADED") != "1"}
        if os.environ.get("PW_CHROMIUM_PATH"):
            kwargs["executable_path"] = os.environ["PW_CHROMIUM_PATH"]
        if os.environ.get("PW_SLOWMO"):
            kwargs["slow_mo"] = int(os.environ["PW_SLOWMO"])
        b = p.chromium.launch(**kwargs)
        yield b
        b.close()


@pytest.fixture
def page(browser, base_url, request):
    requests.post(f"{base_url}/__test__/reset", timeout=10)  # données de test reproductibles
    context = browser.new_context(base_url=base_url, locale="fr-FR")
    context.tracing.start(screenshots=True, snapshots=True)
    pg = context.new_page()
    pg.set_default_timeout(5000)
    yield pg
    failed = getattr(request.node, "_qa_failed", False)
    out = Path(os.environ.get("QA_ARTIFACTS_DIR", ROOT / "reports" / "artifacts"))
    name = request.node.name.replace("/", "_")
    if failed:
        out.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(out / f"{name}.png"), full_page=True)
        context.tracing.stop(path=str(out / f"{name}.trace.zip"))
        request.node._qa_artifacts = [f"{name}.png", f"{name}.trace.zip"]
    else:
        context.tracing.stop()
    context.close()


@pytest.fixture
def seed_user():
    from usermgmt import SEED_USER
    return dict(SEED_USER)


@pytest.fixture
def login(page, seed_user):
    def _login(email=seed_user["email"], password=seed_user["password"]):
        page.goto("/login")
        page.get_by_test_id("login-email").fill(email)
        page.get_by_test_id("login-password").fill(password)
        page.get_by_test_id("login-submit").click()
    return _login


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.failed:
        item._qa_failed = True
    if report.when == "teardown":
        entry = next((r for r in item.config._qa_results if r["nodeid"] == item.nodeid), None)
        if entry is not None and getattr(item, "_qa_artifacts", None):
            entry["artifacts"] = item._qa_artifacts
        return
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        scripts = [m.args[0] for m in item.iter_markers("script")]
        cases = [m.args[0] for m in item.iter_markers("case")]
        for s in scripts:
            cases += item.config._qa_by_script.get(s, [])
        status = report.outcome
        if report.when == "setup" and report.outcome == "failed":
            status = "error"
        item.config._qa_results.append({
            "nodeid": item.nodeid, "script": scripts[0] if scripts else None,
            "cases": sorted(set(cases)), "outcome": status,
            "duration": round(report.duration, 4),
            "message": str(report.longrepr)[-500:] if report.failed else "",
        })


def pytest_sessionfinish(session):
    if os.environ.get("MUTANT_UNDER_TEST") or not session.config._qa_results:
        return
    out = Path(os.environ.get("QA_RESULTS_FILE", ROOT / "reports" / "results.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"target": "in-process (Playwright)", "tests": session.config._qa_results},
                              ensure_ascii=False, indent=2), encoding="utf-8")
