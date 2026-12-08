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
STEPS = {
    "generate_cases": ("1. Exigences → cas de test (LLM)", [PY, "-m", "pipeline.generate_cases"], True),
    "export_cases": ("2. Export des cas vers Qase", [PY, "-m", "pipeline.export_cases"], False),
    "generate_tests": ("3. Cas → tests pytest (LLM)", [PY, "-m", "pipeline.generate_tests"], True),
    "check": ("3b. Contrôle des tests générés", [PY, "-m", "pipeline.generate_tests", "--check"], False),
    "test": ("4. Exécution des tests + couverture",
             [PY, "-m", "pytest", "tests", "-q", "--cov=app", "--cov-branch",
              "--cov-report=json:reports/coverage.json", "--cov-report=term"], False),
    "mutation": ("5. Tests de mutation (long)", [PY, "-m", "mutmut", "run", "--no-progress"], False),
    "report": ("6. Rapport", [PY, "-m", "pipeline.report"], False),
    "push_results": ("7. Résultats → Qase", [PY, "-m", "pipeline.push_results"], False),
    "demo": ("Pipeline complet sans génération", [PY, "run_demo.py"], False),
    "demo_generate": ("Pipeline complet avec génération LLM", [PY, "run_demo.py", "--generate"], False),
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

    def start(self, step, requirements=()):
        if step not in STEPS:
            raise ValueError(f"Étape inconnue : {step}")
        with self.lock:
            if self.running:
                raise RuntimeError(f"Une étape est déjà en cours : {STEPS[self.step][0]}")
            label, cmd, accepts_reqs = STEPS[step]
            cmd = list(cmd) + (list(requirements) if accepts_reqs else [])
            if step == "mutation":
                cache = ROOT / ".mutmut-cache"
                if cache.exists():
                    cache.unlink()
            self.lines.clear()
            self.lines.append(f"$ {' '.join(cmd[1:])}")
            self.step, self.started, self.finished, self.returncode = step, time.time(), None, None
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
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
