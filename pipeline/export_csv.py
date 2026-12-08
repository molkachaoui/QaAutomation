"""Export des cas VALIDÉS en CSV pour l'import dans Testiny (outil de gestion des tests).

Format vérifié dans la documentation officielle de Testiny (docs/migrations/csv-excel et
docs/test-management/test-cases/import-export, consultées le 2026-12-08) :
  - l'import CSV ne demande pas de noms de colonnes fixes : Testiny propose une correspondance
    modifiable (« Adjust field mapping ») ; les colonnes non associées sont ignorées ;
  - les colonnes folder, title, precondition, steps et expected_result sont reconnues ;
  - dossiers imbriqués séparés par « > » ;
  - mode d'étapes « newlines » : toutes les étapes dans une seule cellule, une par ligne.
Les autres colonnes (test_id, requirement_id, description, test_data, priority, test_type,
automation_status) s'associent à des champs personnalisés créés au préalable dans Testiny,
ou sont ignorées.

Seuls les cas de cases/REQ-XX.json (validés par un humain) sont exportés : un cas rejeté ou en
attente (cases/proposed/) n'y figure jamais.

Usage :
    python -m pipeline.export_csv                 # -> reports/testiny_cases.csv
    python -m pipeline.export_csv chemin.csv
"""
import csv
import io
import json
import sys

from . import projects
from .common import CASES_DIR, REPORTS_DIR, REQ_DIR

COLUMNS = ["folder", "test_id", "requirement_id", "title", "description", "precondition", "steps",
           "test_data", "expected_result", "priority", "test_type", "automation_status"]
PRIORITIES = {"high": "High", "medium": "Medium", "low": "Low"}
TYPES = {"positive": "Positive", "negative": "Negative", "boundary": "Boundary", "validation": "Validation"}
NEWLINE = "\r\n"


def _title(req_id):
    first = (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8").splitlines()[0]
    return first.lstrip("# ").split(" — ", 1)[-1]


def check_case(case, req_id, seen):
    """Contrôles avant export (module « validation et gestion des cas » du cahier des charges)."""
    errors = []
    for field in ("id", "title", "type", "priority", "steps", "expected_result"):
        if not case.get(field):
            errors.append(f"champ obligatoire absent : {field}")
    if case.get("id") in seen:
        errors.append("identifiant en double")
    if not (REQ_DIR / f"{req_id}.md").exists():
        errors.append(f"exigence {req_id} inconnue")
    if case.get("priority") not in PRIORITIES:
        errors.append(f"priorité invalide : {case.get('priority')}")
    if case.get("type") not in TYPES:
        errors.append(f"type invalide : {case.get('type')}")
    if case.get("steps") and not all(s.get("action") for s in case["steps"]):
        errors.append("étape sans action")
    review = (case.get("review") or {}).get("status")
    if review in ("pending", "rejected"):
        errors.append(f"cas non validé ({review})")
    return errors


def _expected(steps, overall):
    """Un résultat attendu par étape (même ligne que l'étape), le résultat global sur la dernière."""
    lines = [(s.get("expected") or "").replace("\n", " ") for s in steps]
    if overall and overall not in lines[-1]:
        lines[-1] = f"{lines[-1]} (résultat global : {overall})" if lines[-1] else overall
    return NEWLINE.join(lines)


def rows():
    """(lignes exportables, cas écartés avec leurs erreurs)."""
    from agents.workflow import automated_case_ids
    automated = automated_case_ids()
    out, skipped, seen = [], [], set()
    for path in sorted(CASES_DIR.glob("REQ-*.json")):
        req_id = path.stem
        data = json.loads(path.read_text(encoding="utf-8"))
        for case in data.get("cases", []):
            errors = check_case(case, req_id, seen)
            seen.add(case.get("id"))
            if errors:
                skipped.append({"id": case.get("id"), "requirement_id": req_id, "errors": errors})
                continue
            steps = case["steps"]
            out.append({
                "folder": f"{projects.current()['name']} > {req_id} {_title(req_id)}",
                "test_id": case["id"],
                "requirement_id": req_id,
                "title": case["title"],
                "description": case.get("description", ""),
                "precondition": case.get("preconditions", ""),
                "steps": NEWLINE.join(s["action"].replace("\n", " ") for s in steps),
                "test_data": NEWLINE.join(f"{k} = {v}" for k, v in (case.get("test_data") or {}).items()),
                "expected_result": _expected(steps, case.get("expected_result", "")),
                "priority": PRIORITIES[case["priority"]],
                "test_type": TYPES[case["type"]],
                "automation_status": "Automated" if case["id"] in automated else "Not Automated",
            })
    return out, skipped


def to_csv(data):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, lineterminator=NEWLINE)
    writer.writeheader()
    writer.writerows(data)
    return "﻿" + buf.getvalue()  # BOM UTF-8 : accents corrects dans Excel et Testiny


def main(argv):
    target = REPORTS_DIR / "testiny_cases.csv" if not argv else __import__("pathlib").Path(argv[0])
    data, skipped = rows()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_csv(data), encoding="utf-8", newline="")
    print(f"{len(data)} cas validés exportés -> {target}")
    for s in skipped:
        print(f"  écarté {s['id']} ({s['requirement_id']}) : {'; '.join(s['errors'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
