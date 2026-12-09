"""Publication automatique sur GitHub après la validation humaine du code (étape 6 du pipeline).

Désactivée par défaut. QA_AUTO_PUSH=1 dans .env l'active : quand le testeur a APPROUVÉ du code de test
(ou l'association cas -> scripts d'un projet web), la plateforme commit uniquement les fichiers
approuvés et les pousse sur la branche main. Ce push déclenche GitHub Actions (qa.yml). Ce que
l'IA a seulement proposé (tests_proposed/, cases/proposed/) n'est jamais publié.
Utilise les identifiants Git déjà configurés sur la machine (aucun jeton n'est lu ni stocké ici).
"""
import os
import subprocess

from . import projects
from .common import ROOT, load_dotenv

BRANCH = "main"


def enabled():
    load_dotenv()
    return os.environ.get("QA_AUTO_PUSH") == "1"


def _git(*args, timeout=90):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # jamais d'attente d'un mot de passe invisible
    return subprocess.run(["git", *args], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def approved_paths(req_ids):
    """Fichiers approuvés (relatifs à la racine du dépôt) pour ces exigences."""
    pid = projects.current_id()
    out = []
    if pid == projects.DEFAULT:
        for r in req_ids:
            out += [f"tests/generated/test_{r.lower().replace('-', '_')}.py", f"cases/{r}.json"]
    else:
        base = f"projects/{pid}"
        out.append(f"{base}/mapping.json")
        for r in req_ids:
            out += [f"{base}/cases/{r}.json", f"{base}/requirements/{r}.md"]
    return [p for p in out if (ROOT / p).exists()]


def push_approved(req_ids):
    """Renvoie {ok, message, sha?, repo?}. Ne lève jamais : le résultat est montré au testeur."""
    paths = approved_paths(req_ids)
    if not paths:
        return {"ok": False, "message": "Aucun fichier approuvé à publier."}
    try:
        head = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        if head != BRANCH:
            return {"ok": False, "message": f"Publication ignorée : la branche courante est « {head} », pas « {BRANCH} »."}
        if _git("remote", "get-url", "origin").returncode != 0:
            return {"ok": False, "message": "Publication impossible : aucun remote « origin » n'est configuré."}
        add = _git("add", "--", *paths)
        if add.returncode:
            return {"ok": False, "message": "git add a échoué : " + add.stderr.strip()[-300:]}
        names = ", ".join(req_ids)
        msg = f"Tests approuvés ({names}) : cas validés et code relu par un humain"
        commit = _git("commit", "-m", msg, "--", *paths)
        if commit.returncode and "nothing to commit" not in (commit.stdout + commit.stderr):
            return {"ok": False, "message": "git commit a échoué : " + (commit.stderr or commit.stdout).strip()[-300:]}
        sha = _git("rev-parse", "--short", "HEAD").stdout.strip()
        push = _git("push", "origin", BRANCH)
        if push.returncode:
            return {"ok": False, "message": "git push a été refusé : " + push.stderr.strip()[-300:]
                    + " (le commit reste en local ; corrigez puis lancez « git push »)", "sha": sha}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "message": f"Publication impossible : {type(exc).__name__}."}
    from . import ci
    repo = ci.repo()
    return {"ok": True, "sha": sha, "repo": repo,
            "message": f"Poussé sur GitHub ({sha}) : GitHub Actions démarre."
                       + (f" Suivi : https://github.com/{repo}/actions" if repo else "")}
