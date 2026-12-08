"""Exécution des étapes du pipeline en arrière-plan, une à la fois, avec journal en direct."""
import os
import subprocess
import sys
import threading
import time
from collections import deque

from pipeline.common import ROOT

PY = sys.executable

# identifiant -> (libellé, commande, accepte une liste d'exigences)
# L'ordre suit le flux multi-agents ; les validations humaines se font dans les pages dédiées.
STEPS = {
    "analyse": ("1. Agent Analyste : exigences → cas proposés (LLM + RAG)", [PY, "-m", "agents", "analyse"], True),
    "export_cases": ("3. Export des cas validés vers Qase", [PY, "-m", "pipeline.export_cases"], False),
    "generate": ("4. Agent Générateur : cas validés → tests pytest (LLM)", [PY, "-m", "agents", "generate"], True),
    "check": ("4b. Contrôle des tests générés", [PY, "-m", "pipeline.generate_tests", "--check"], False),
    "test": ("5. Exécution des tests + couverture",
             [PY, "-m", "pytest", "tests", "-q", "--cov=app", "--cov-branch",
              "--cov-report=json:reports/coverage.json", "--cov-report=term"], False),
    "mutation": ("5b. Tests de mutation (long)", [PY, "-m", "mutmut", "run", "--no-progress"], False),
    "verify": ("6. Agent Vérificateur : bug de l'application ou test incorrect ?", [PY, "-m", "agents", "verify"], False),
    "report": ("7a. Rapport HTML des métriques", [PY, "-m", "pipeline.report"], False),
    "report_agents": ("7b. Agent Rapporteur : brouillons des rapports", [PY, "-m", "agents", "report"], False),
    "push_results": ("9. Résultats → Qase", [PY, "-m", "pipeline.push_results"], False),
    "demo": ("Pipeline complet sans LLM", [PY, "run_demo.py"], False),
    "demo_bug": ("Pipeline complet avec un bug injecté dans l'API", [PY, "run_demo.py", "--demo-bug"], False),
}

class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.step = None
        self.lines = deque(maxlen=3000)
        self.started = None
        self.finished = None
        self.returncode = None
        self.history = deque(maxlen=20)

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, step, requirements=(), extra=()):
        if step not in STEPS:
            raise ValueError(f"Étape inconnue : {step}")
        with self.lock:
            if self.running:
                raise RuntimeError(f"Une étape est déjà en cours : {STEPS[self.step][0]}")
            label, cmd, accepts_reqs = STEPS[step]
            cmd = list(cmd) + (list(requirements) if accepts_reqs else []) + list(extra)
            if step == "mutation":
                cache = ROOT / ".mutmut-cache"
                if cache.exists():
                    cache.unlink()
            self.lines.clear()
            self.lines.append(f"$ {' '.join(cmd[1:])}")
            self.step, self.started, self.finished, self.returncode = step, time.time(), None, None
            from pipeline import projects
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8",
                   "QA_PROJECT": projects.current_id()}
            self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                         errors="replace", bufsize=1)
            threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        proc = self.proc
        for line in proc.stdout:
            self.lines.append(line.rstrip("\n"))
        proc.wait()
        self.returncode = proc.returncode
        self.finished = time.time()
        self.lines.append(f"[terminé, code {proc.returncode}]")
        self.history.appendleft({"step": self.step, "label": STEPS[self.step][0],
                                 "ok": proc.returncode == 0,
                                 "duration": round(self.finished - self.started, 1),
                                 "at": time.strftime("%H:%M:%S", time.localtime(self.started))})

    def stop(self):
        if self.running:
            self.proc.terminate()

    def status(self, since=0):
        lines = list(self.lines)
        return {
            "running": self.running,
            "step": self.step,
            "label": STEPS[self.step][0] if self.step else None,
            "returncode": self.returncode,
            "elapsed": round((self.finished or time.time()) - self.started, 1) if self.started else 0,
            "total": len(lines),
            "lines": lines[since:] if since <= len(lines) else lines,
            "history": list(self.history),
        }


RUNNER = Runner()
