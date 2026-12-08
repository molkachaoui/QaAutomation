"""Étape 3 : cas de test JSON -> tests pytest PROPOSÉS (tests_proposed/test_req_XX.py) via LLM.

Le code généré n'est jamais exécuté directement : il attend la validation humaine
(interface, page « Cas à valider », ou `python -m agents approve-tests`) avant de passer
dans tests/generated/.

Chaque fichier généré est contrôlé (compilation + collecte pytest). Les statistiques
servent à la métrique « taux de tests générés exécutables ».

Usage :
    python -m pipeline.generate_tests            # génère puis vérifie
    python -m pipeline.generate_tests --check    # vérifie seulement les tests existants
"""
import json
import re
import subprocess
import sys

from . import llm
from .common import (API_CONTRACT, CASES_DIR, REPORTS_DIR, ROOT, TESTS_DIR, call_llm,
                     load_dotenv, load_template, strip_code_fences)


def module_name(req_id):
    return req_id.lower().replace("-", "_")


def generate(req_id, cases, retries=1):
    meta, system, user_tpl = load_template("generate_tests.v1")
    user = user_tpl.format(
        api_contract=API_CONTRACT.read_text(encoding="utf-8"),
        requirement_id=req_id,
        cases_json=json.dumps(cases, ensure_ascii=False, indent=2),
        module=module_name(req_id),
    )
    prompt = user
    for attempt in range(retries + 1):
        code = strip_code_fences(call_llm("generate_tests", req_id, meta, system, prompt))
        try:
            compile(code, f"test_{module_name(req_id)}.py", "exec")
            break
        except SyntaxError as exc:
            # contrôle de compilation : on renvoie l'erreur au modèle une fois
            print(f"  ! {req_id} tentative {attempt + 1} : erreur de syntaxe ligne {exc.lineno}")
            prompt = (user + f"\n\nTon code précédent ne compile pas ({exc.msg}, ligne "
                      f"{exc.lineno}). Renvoie le fichier complet corrigé.")
    from agents import workflow
    return workflow.save_proposed_test(req_id, code.rstrip() + "\n", source="pipeline.generate_tests")


def check_file(path):
    """Renvoie (compilable, nb_tests_collectés, nb_fonctions_test)."""
    source = path.read_text(encoding="utf-8")
    declared = len(re.findall(r"^def test_", source, re.M))
    try:
        compile(source, str(path), "exec")
    except SyntaxError:
        return False, 0, declared
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", str(path)],
        cwd=ROOT, capture_output=True, text=True,
    )
    # une fonction paramétrée compte pour un seul test généré
    collected = len({l.split("[", 1)[0] for l in proc.stdout.splitlines() if "::" in l})
    return True, collected, declared


def check_all():
    stats = {"files": [], "declared_tests": 0, "collected_tests": 0, "compilable_files": 0}
    case_ids = set()
    for case_file in sorted(CASES_DIR.glob("REQ-*.json")):
        case_ids.update(c["id"] for c in json.loads(case_file.read_text(encoding="utf-8"))["cases"])
    linked = set()
    for path in sorted(TESTS_DIR.glob("test_req_*.py")):
        ok, collected, declared = check_file(path)
        linked.update(re.findall(r'mark\.case\("([^"]+)"\)', path.read_text(encoding="utf-8")))
        stats["files"].append({"file": path.name, "compilable": ok,
                               "declared": declared, "collected": collected})
        stats["declared_tests"] += declared
        stats["collected_tests"] += collected
        stats["compilable_files"] += int(ok)
    stats["total_cases"] = len(case_ids)
    stats["automated_cases"] = len(case_ids & linked)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "generation_stats.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8")
    print(f"Fichiers compilables : {stats['compilable_files']}/{len(stats['files'])} ; "
          f"tests collectés : {stats['collected_tests']}/{stats['declared_tests']} ; "
          f"cas automatisés : {stats['automated_cases']}/{stats['total_cases']}")
    return stats


def main(argv):
    load_dotenv()
    if "--check" not in argv:
        if not llm.is_configured():
            print(f"{llm.missing_key_message()} : génération ignorée, tests versionnés conservés.")
        else:
            selected = {a for a in argv if not a.startswith("--")}
            failed = []
            for case_file in sorted(CASES_DIR.glob("REQ-*.json")):
                req_id = case_file.stem
                if selected and req_id not in selected:
                    continue
                cases = json.loads(case_file.read_text(encoding="utf-8"))
                try:
                    print(f"-> {req_id} : {generate(req_id, cases).name}")
                except llm.LLMError as exc:
                    print(f"   ÉCHEC {req_id} : {str(exc)[:300]}")
                    failed.append(req_id)
            if failed:
                print(f"Relancer seulement : python -m pipeline.generate_tests {' '.join(failed)}")
    check_all()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
