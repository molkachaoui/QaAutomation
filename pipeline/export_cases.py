"""Étape 2 : cas de test JSON -> Qase (une suite par exigence, cas créés ou mis à jour).

Idempotent : le cas Qase est retrouvé grâce au préfixe « [TC-REQ-xx-yy] » de son titre.
Sans QASE_API_TOKEN / QASE_PROJECT_CODE, l'étape est ignorée proprement.
"""
import json
import sys

from .common import CASES_DIR, REQ_DIR, load_dotenv
from .qase import Qase, case_payload


def main():
    load_dotenv()
    qase = Qase.from_env()
    if qase is None:
        print("QASE_API_TOKEN ou QASE_PROJECT_CODE absent : export Qase ignoré.")
        return 0
    suites = qase.suites_by_title()
    existing = qase.cases_by_tc_id()
    created = updated = 0
    for case_file in sorted(CASES_DIR.glob("REQ-*.json")):
        req_id = case_file.stem
        req_title = (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8").splitlines()[0]
        req_title = req_title.lstrip("# ").strip()
        if req_title not in suites:
            suites[req_title] = qase.create_suite(req_title, f"Exigence {req_id}")
        for case in json.loads(case_file.read_text(encoding="utf-8"))["cases"]:
            prev = existing.get(case["id"])
            existing[case["id"]] = qase.upsert_case(prev, case_payload(case, suites[req_title], req_title))
            updated += bool(prev)
            created += not prev
    print(f"Qase {qase.project} : {created} cas créés, {updated} mis à jour.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
