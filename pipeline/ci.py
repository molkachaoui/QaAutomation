"""Intégration continue (GitHub Actions) : état des derniers runs et lancement depuis la plateforme.

Le dépôt est celui du remote `origin` (ou GITHUB_REPO=proprietaire/depot). Un dépôt public se lit sans
jeton ; un dépôt privé, et le lancement d'un run, demandent GITHUB_TOKEN (jeton à permission
« Actions : lecture et écriture », dans .env, jamais commité). Le jeton n'est jamais renvoyé à l'interface.
"""
import os
import re
import subprocess
import time
from datetime import datetime

import requests

from .common import ROOT, load_dotenv

API = "https://api.github.com"
WORKFLOW = "qa.yml"
_CACHE = {}


def repo():
    load_dotenv()
    env = os.environ.get("GITHUB_REPO", "").strip()
    if re.fullmatch(r"[\w.-]+/[\w.-]+", env):
        return env
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else None


def _headers():
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return h


def _seconds(a, b):
    try:
        f = "%Y-%m-%dT%H:%M:%SZ"
        return int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds())
    except (TypeError, ValueError):
        return None


def runs(limit=5, use_cache=True):
    """{repo, runs:[…]} ou {repo, error}. Mis en cache 60 s (limite de l'API sans jeton : 60 requêtes/heure)."""
    name = repo()
    if not name:
        return {"repo": None, "error": "Aucun dépôt GitHub : ajoutez un remote origin ou GITHUB_REPO dans .env."}
    hit = _CACHE.get(name)
    if use_cache and hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        r = requests.get(f"{API}/repos/{name}/actions/runs", params={"per_page": limit}, headers=_headers(), timeout=8)
    except requests.RequestException as exc:
        return {"repo": name, "error": f"GitHub injoignable ({type(exc).__name__})."}
    if r.status_code in (401, 403, 404):
        why = ("limite de requêtes atteinte, ajoutez GITHUB_TOKEN dans .env" if r.status_code == 403
               else "dépôt introuvable ou privé : ajoutez GITHUB_TOKEN dans .env")
        return {"repo": name, "error": f"GitHub a répondu {r.status_code} : {why}."}
    if not r.ok:
        return {"repo": name, "error": f"GitHub a répondu {r.status_code}."}
    out = [{"id": x["id"], "name": x.get("name"), "number": x.get("run_number"), "status": x.get("status"),
            "conclusion": x.get("conclusion"), "branch": x.get("head_branch"), "event": x.get("event"),
            "sha": (x.get("head_sha") or "")[:7], "title": (x.get("display_title") or "")[:80],
            "started_at": x.get("run_started_at"), "url": x.get("html_url"),
            "duration_s": _seconds(x.get("run_started_at"), x.get("updated_at")) if x.get("status") == "completed" else None}
           for x in r.json().get("workflow_runs", [])]
    data = {"repo": name, "runs": out, "url": f"https://github.com/{name}/actions",
            "can_dispatch": bool(os.environ.get("GITHUB_TOKEN"))}
    _CACHE[name] = (time.time(), data)
    return data


def dispatch(ref="main"):
    """Lance le workflow qa.yml sur GitHub Actions. Lève ValueError avec un message clair si impossible."""
    name = repo()
    if not name:
        raise ValueError("Aucun dépôt GitHub configuré.")
    if not os.environ.get("GITHUB_TOKEN"):
        raise ValueError("GITHUB_TOKEN absent : ajoutez un jeton (permission Actions : lecture et écriture) dans .env.")
    try:
        r = requests.post(f"{API}/repos/{name}/actions/workflows/{WORKFLOW}/dispatches", json={"ref": ref},
                          headers=_headers(), timeout=10)
    except requests.RequestException as exc:
        raise ValueError(f"GitHub injoignable ({type(exc).__name__}).") from exc
    if r.status_code != 204:
        raise ValueError(f"GitHub a refusé le lancement (code {r.status_code}) : jeton sans la permission "
                         "Actions en écriture, ou branche « " + ref + " » absente du dépôt.")
    _CACHE.pop(name, None)
    return name
