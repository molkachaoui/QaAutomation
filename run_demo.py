"""Démo en une commande, multiplateforme (Windows / Linux / macOS).

    python run_demo.py                 # pipeline complet hors mutation (~10 s)
    python run_demo.py --mutation      # ajoute le score de mutation (~10 min)
    python run_demo.py --generate      # régénère cas + tests via le LLM (clé API requise)
    python run_demo.py --docker        # exécute les tests contre l'API dans Docker

Chaque étape est un module de pipeline/ ; les étapes LLM et Qase sont ignorées
proprement si les clés ne sont pas définies.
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
    parser.add_argument("--generate", action="store_true", help="régénérer cas et tests via le LLM")
    parser.add_argument("--mutation", action="store_true", help="calculer le score de mutation (mutmut)")
    parser.add_argument("--docker", action="store_true", help="tester l'API conteneurisée")
    args = parser.parse_args()
    (ROOT / "reports").mkdir(exist_ok=True)

    if args.generate:
        # un échec ponctuel (quota) n'arrête pas la démo : les fichiers existants sont gardés
        step("1. Exigences -> cas de test (LLM)", [PY, "-m", "pipeline.generate_cases"], check=False)
        step("3. Cas de test -> tests pytest (LLM)", [PY, "-m", "pipeline.generate_tests"], check=False)
    step("2. Export des cas vers Qase", [PY, "-m", "pipeline.export_cases"])
    step("3b. Contrôle des tests générés", [PY, "-m", "pipeline.generate_tests", "--check"])

    tests_rc = 0
    if args.docker:
        if not shutil.which("docker"):
            sys.exit("Docker introuvable")
        step("4a. Démarrage de l'API (Docker)", ["docker", "compose", "up", "-d", "--build"])
        try:
            wait_health("http://localhost:5000")
            tests_rc = step("4b. Tests contre l'API Docker",
                            [PY, "-m", "pytest", "tests", "-q", "--junitxml=reports/junit.xml"],
                            env={"BASE_URL": "http://localhost:5000"}, check=False)
        finally:
            step("4c. Arrêt de l'API", ["docker", "compose", "down"], check=False)
        cov_env = {"QA_RESULTS_FILE": "reports/results-coverage.json"}
    else:
        cov_env = {}
    rc = step("4. Tests + couverture (API démarrée en processus)",
              [PY, "-m", "pytest", "tests", "-q", "--cov=app", "--cov-branch",
               "--cov-report=json:reports/coverage.json", "--cov-report=term",
               "--junitxml=reports/junit-coverage.xml"], env=cov_env, check=False)
    tests_rc = tests_rc or rc

    if args.mutation:
        cache = ROOT / ".mutmut-cache"
        if cache.exists():
            cache.unlink()
        step("5. Tests de mutation (mutmut)", [PY, "-m", "mutmut", "run"], check=False)

    step("6. Rapport", [PY, "-m", "pipeline.report"])
    step("7. Publication des résultats dans Qase", [PY, "-m", "pipeline.push_results"])
    print(f"\nRapport : {ROOT / 'reports' / 'report.html'}")
    return tests_rc


if __name__ == "__main__":
    sys.exit(main())
