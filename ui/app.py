"""Tableau de bord web du pipeline QA (Flask, local).

    python -m ui        -> http://127.0.0.1:8000

Pages : tableau de bord (métriques + lancement des étapes avec journal en direct),
exigences → cas → tests (traçabilité), journal des prompts LLM, rapport HTML.
"""
import html
import json
import os
import re

from flask import Flask, abort, jsonify, render_template, request, send_file

from pipeline import llm
from pipeline.common import CASES_DIR, LOG_DIR, PROMPT_LOG, REPORTS_DIR, REQ_DIR, TESTS_DIR, load_dotenv

from .runner import RUNNER, STEPS

REQ_ID = re.compile(r"^REQ-\d{2}$")
LOG_NAME = re.compile(r"^[\w.-]+\.json$")


def _load(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def md_to_html(text):
    """Rendu Markdown minimal (titres, listes, gras, code) pour les exigences."""
    out, in_list = [], False
    for raw in text.splitlines():
        line = html.escape(raw)
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        line = re.sub(r"`(.+?)`", r"<code>\1</code>", line)
        if raw.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if raw.startswith("## "):
            out.append(f"<h3>{line[3:]}</h3>")
        elif raw.startswith("# "):
            continue  # le titre est affiché à part
        elif raw.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def requirement_title(req_id):
    first = (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8").splitlines()[0]
    return first.lstrip("# ").split(" — ", 1)[-1]


def results_by_case():
    results = _load(REPORTS_DIR / "results.json", {"tests": []})
    by_case = {}
    for test in results.get("tests", []):
        for cid in test["cases"]:
            by_case.setdefault(cid, []).append(test)
    return by_case


def case_status(tests):
    if not tests:
        return "non exécuté"
    return "passed" if all(t["outcome"] == "passed" for t in tests) else "failed"


def llm_config():
    try:
        p = llm.provider()
    except llm.LLMError as exc:
        return {"provider": "?", "model": "?", "key": False, "error": str(exc)}
    return {"provider": p.name, "model": os.environ.get("LLM_MODEL") or p.default_model,
            "key": bool(os.environ.get(p.key_env)), "key_env": p.key_env}


def prompt_records():
    if not PROMPT_LOG.exists():
        return []
    rows = []
    for line in PROMPT_LOG.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return list(reversed(rows))


def create_ui():
    load_dotenv()
    ui = Flask(__name__)
    ui.json.ensure_ascii = False

    @ui.context_processor
    def _globals():
        return {"nav": request.endpoint}

    @ui.get("/")
    def dashboard():
        metrics = _load(REPORTS_DIR / "metrics.json")
        reqs = sorted(p.stem for p in REQ_DIR.glob("REQ-*.md"))
        records = prompt_records()
        return render_template(
            "dashboard.html", metrics=metrics, steps=STEPS, reqs=reqs, cfg=llm_config(),
            qase=bool(os.environ.get("QASE_API_TOKEN") and os.environ.get("QASE_PROJECT_CODE")),
            n_cases=sum(len(_load(f, {"cases": []})["cases"]) for f in CASES_DIR.glob("REQ-*.json")),
            n_tests=len(list(TESTS_DIR.glob("test_req_*.py"))), n_calls=len(records),
        )

    @ui.get("/exigences")
    def requirements():
        by_case = results_by_case()
        rows = []
        for path in sorted(REQ_DIR.glob("REQ-*.md")):
            cases = _load(CASES_DIR / f"{path.stem}.json", {"cases": []})["cases"]
            statuses = [case_status(by_case.get(c["id"], [])) for c in cases]
            rows.append({"id": path.stem, "title": requirement_title(path.stem),
                         "cases": len(cases), "passed": statuses.count("passed"),
                         "failed": statuses.count("failed"),
                         "has_test": (TESTS_DIR / f"test_{path.stem.lower().replace('-', '_')}.py").exists()})
        return render_template("requirements.html", rows=rows)

    @ui.get("/exigences/<req_id>")
    def requirement(req_id):
        if not REQ_ID.match(req_id) or not (REQ_DIR / f"{req_id}.md").exists():
            abort(404)
        by_case = results_by_case()
        cases = _load(CASES_DIR / f"{req_id}.json", {"cases": []})["cases"]
        for case in cases:
            case["tests"] = by_case.get(case["id"], [])
            case["status"] = case_status(case["tests"])
        test_file = TESTS_DIR / f"test_{req_id.lower().replace('-', '_')}.py"
        return render_template(
            "requirement.html", req_id=req_id, title=requirement_title(req_id),
            body=md_to_html((REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8")),
            cases=cases, test_name=test_file.name,
            test_code=test_file.read_text(encoding="utf-8") if test_file.exists() else None,
        )

    @ui.get("/journal")
    def journal():
        return render_template("journal.html", records=prompt_records())

    @ui.get("/journal/<name>")
    def journal_entry(name):
        if not LOG_NAME.match(name):
            abort(404)
        entry = _load(LOG_DIR / name)
        if entry is None:
            abort(404)
        return render_template("journal_entry.html", name=name, e=entry)

    @ui.get("/rapport")
    def report_page():
        return render_template("report.html", exists=(REPORTS_DIR / "report.html").exists())

    @ui.get("/rapport/html")
    def report_html():
        path = REPORTS_DIR / "report.html"
        if not path.exists():
            abort(404)
        return send_file(path)

    # ------------------------------------------------------------------ API JSON
    @ui.post("/api/run")
    def api_run():
        payload = request.get_json(silent=True) or {}
        reqs = [r for r in payload.get("requirements", []) if REQ_ID.match(str(r))]
        try:
            RUNNER.start(payload.get("step", ""), reqs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        return jsonify(RUNNER.status()), 202

    @ui.post("/api/stop")
    def api_stop():
        RUNNER.stop()
        return jsonify({"stopped": True})

    @ui.get("/api/status")
    def api_status():
        return jsonify(RUNNER.status(int(request.args.get("since", 0))))

    @ui.get("/api/metrics")
    def api_metrics():
        return jsonify(_load(REPORTS_DIR / "metrics.json", {}))

    return ui
