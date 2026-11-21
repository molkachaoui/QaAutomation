"""Étape 5 bis : résultats pytest (reports/results.json) -> run de test Qase.

Ignoré proprement sans QASE_API_TOKEN / QASE_PROJECT_CODE.
"""
import json
import os
import sys
from datetime import datetime

from .common import REPORTS_DIR, load_dotenv
from .qase import Qase

STATUS = {"passed": "passed", "failed": "failed", "error": "failed", "skipped": "skipped"}


def main():
    load_dotenv()
    qase = Qase.from_env()
    if qase is None:
        print("QASE_API_TOKEN ou QASE_PROJECT_CODE absent : publication des résultats ignorée.")
        return 0
    results = json.loads((REPORTS_DIR / "results.json").read_text(encoding="utf-8"))
    mapping = qase.cases_by_tc_id()
    payload = []
    for test in results["tests"]:
        for tc_id in test["cases"]:
            if tc_id in mapping:
                payload.append({
                    "case_id": mapping[tc_id],
                    "status": STATUS.get(test["outcome"], "failed"),
                    "time_ms": int(test["duration"] * 1000),
                    "comment": f"{test['nodeid']}\n{test.get('message', '')}"[:2000],
                })
    if not payload:
        print("Aucun cas Qase correspondant : lancez d'abord export_cases.")
        return 0
    commit = os.environ.get("GITHUB_SHA", "local")[:7]
    run_id = qase.create_run(
        f"Pipeline QA {datetime.now():%Y-%m-%d %H:%M} ({commit})",
        sorted({p["case_id"] for p in payload}),
        "Run créé automatiquement par pipeline/push_results.py",
    )
    qase.add_results(run_id, payload)
    qase.complete_run(run_id)
    print(f"Qase : run #{run_id} créé avec {len(payload)} résultats.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
