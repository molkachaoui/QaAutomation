"""Démo en une commande, multiplateforme (Windows / Linux / macOS).

    python run_demo.py                 # flux complet hors mutation, sans clé API (~15 s)
    python run_demo.py --demo-bug      # injecte un bug dans l'API : le Vérificateur doit le détecter
    python run_demo.py --mutation      # ajoute le score de mutation (~10 min)
    python run_demo.py --analyse       # Agent Analyste : propose des cas (à valider ensuite dans l'interface)
    python run_demo.py --generate      # Agent Générateur : tests des exigences validées dont les tests sont périmés
    python run_demo.py --docker        # exécute les tests contre l'API dans Docker

Les étapes LLM et Qase sont ignorées proprement si les clés ne sont pas définies.
Les deux validations humaines (cas proposés, rapports) se font dans l'interface : python -m ui
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def step(title, cmd, env=None, check=True):
    print(f"\n=== {title} ===\n$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=ROOT, env={**os.environ, **(env or {})})
    if check and proc.returncode != 0:
        sys.exit(f"Échec de l'étape : {title}")
    return proc.returncode


def wait_health(url, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(1)
    sys.exit(f"L'API {url} ne répond pas")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--analyse", action="store_true", help="Agent Analyste : proposer des cas (LLM)")
    parser.add_argument("--generate", action="store_true", help="Agent Générateur : tests des cas validés (LLM)")
    parser.add_argument("--demo-bug", action="store_true",
                        help="injecter un bug dans l'API (plafond de pénalité supprimé)")
    parser.add_argument("--mutation", action="store_true", help="calculer le score de mutation (mutmut)")
    parser.add_argument("--docker", action="store_true", help="tester l'API conteneurisée")
    args = parser.parse_args()
    (ROOT / "reports").mkdir(exist_ok=True)

    # un échec ponctuel (quota) n'arrête pas la démo : les fichiers existants sont gardés
    if args.analyse:
        step("1. Agent Analyste : exigences -> cas proposés", [PY, "-m", "agents", "analyse"], check=False)
        print("   -> validation humaine n°1 : python -m ui, page « Validation des cas ».\n"
              "      Seuls les cas validés partent vers Qase et le Générateur.")
    step("3. Export des cas validés vers Qase", [PY, "-m", "pipeline.export_cases"])
    step("3b. Export CSV des cas validés pour Testiny", [PY, "-m", "pipeline.export_csv"])
    if args.generate:
        step("4. Agent Générateur : cas validés -> tests pytest", [PY, "-m", "agents", "generate"], check=False)
    step("4b. Contrôle des tests générés", [PY, "-m", "pipeline.generate_tests", "--check"])
    bug_env = {"QA_DEMO_BUG": "fee_cap"} if args.demo_bug else {}
    if args.demo_bug:
        print("\n!!! Bug injecté dans l'API : plafond de 20 € sur les pénalités supprimé (QA_DEMO_BUG=fee_cap)")

    tests_rc = 0
    if args.docker:
        if not shutil.which("docker"):
            sys.exit("Docker introuvable")
        step("4a. Démarrage de l'API (Docker)", ["docker", "compose", "up", "-d", "--build"],
             env=bug_env)
        try:
            wait_health("http://localhost:5000")
            tests_rc = step("4b. Tests contre l'API Docker",
                            [PY, "-m", "pytest", "tests", "-q", "--junitxml=reports/junit.xml"],
                            env={"BASE_URL": "http://localhost:5000", **bug_env}, check=False)
        finally:
            step("4c. Arrêt de l'API", ["docker", "compose", "down"], check=False)
        cov_env = {"QA_RESULTS_FILE": "reports/results-coverage.json"}
        rc = step("5. Tests + couverture (API démarrée en processus)",
                  [PY, "-m", "pytest", "tests", "-q", "--cov=app", "--cov-branch",
                   "--cov-report=json:reports/coverage.json", "--cov-report=term",
                   "--junitxml=reports/junit-coverage.xml"], env={**cov_env, **bug_env}, check=False)
        tests_rc = tests_rc or rc
    else:
        # campagne RUN-XXX : instantané figé + pytest + couverture + Vérificateur + rapport
        rc = step("5-7. Campagne reproductible (instantané, tests, couverture, Vérificateur, rapport)",
                  [PY, "-m", "pipeline.campaign", "run", "--label", "run_demo"]
                  + (["--demo-bug"] if args.demo_bug else []), check=False)
        tests_rc = tests_rc or rc

    if args.mutation:
        cache = ROOT / ".mutmut-cache"
        if cache.exists():
            cache.unlink()
        step("5b. Tests de mutation (mutmut)", [PY, "-m", "mutmut", "run"], check=False)

    if args.docker:
        step("6. Agent Vérificateur : bug de l'application ou test incorrect ?", [PY, "-m", "agents", "verify"])
    if args.docker or args.mutation:
        step("7a. Rapport HTML des métriques", [PY, "-m", "pipeline.report"])
    step("7b. Agent Rapporteur : brouillons pour les développeurs et pour la QA",
         [PY, "-m", "agents", "report"])
    step("9. Publication des résultats dans Qase", [PY, "-m", "pipeline.push_results"])
    print(f"\nRapport des métriques : {ROOT / 'reports' / 'report.html'}")
    print("Validation humaine n°2 des rapports (avant diffusion) : python -m ui, page « Rapports »")
    return tests_rc


if __name__ == "__main__":
    sys.exit(main())
