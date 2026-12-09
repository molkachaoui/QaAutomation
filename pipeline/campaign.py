"""Campagnes de test reproductibles : RUN-001, RUN-002…

Chaque campagne est un dossier immuable data/executions/RUN-XXX/ :

    snapshot/requirements/*.md     exigences utilisées (copie figée)
    snapshot/cases/*.json          cas VALIDÉS utilisés
    snapshot/tests/                code de test APPROUVÉ réellement exécuté (+ conftest) ;
                                   projet web : scripts Playwright + _mapping.json (association validée)
    results.json                   résultat de chaque test (décidé par pytest, jamais par l'IA)
    ai_analysis.json               verdicts de l'Agent Vérificateur sur les échecs
    execution_metadata.json        commit Git, Python, dépendances, fournisseur et modèle IA,
                                   versions des prompts, dates, durée, bug de démo, totaux
    report/                        metrics.json, summary.md, report.html de la campagne
    artifacts/                     projet web : capture d'écran + trace Playwright de chaque échec

Une campagne appartient à un projet (pipeline/projects.py, champ project_id) ; la numérotation
RUN-XXX est commune à tous les projets.

Rejouer une campagne relance EXACTEMENT les tests de son instantané, sans appeler l'IA pour
régénérer quoi que ce soit, puis crée une nouvelle campagne liée (replay_of) que l'on peut
comparer à l'originale. Régénérer des cas ou des tests est une opération séparée (agents).

Usage :
    python -m pipeline.campaign run [--demo-bug] [--label "texte"]   nouvelle campagne
    python -m pipeline.campaign replay RUN-001                       rejouer une campagne
    python -m pipeline.campaign list
    python -m pipeline.campaign compare RUN-001 RUN-002
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

from . import projects
from .common import CASES_DIR, PROMPTS_DIR, REPORTS_DIR, REQ_DIR, ROOT, TESTS_DIR, load_dotenv

EXEC_DIR = ROOT / "data" / "executions"
RUN_ID = re.compile(r"^RUN-\d{3,}$")
SNAP_PREFIX = re.compile(r"^data/executions/RUN-\d+/snapshot/")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ consultation
def ids():
    if not EXEC_DIR.exists():
        return []
    return sorted((p.name for p in EXEC_DIR.iterdir() if RUN_ID.match(p.name)),
                  key=lambda r: int(r.split("-")[1]))


def next_id():
    existing = ids()
    n = int(existing[-1].split("-")[1]) + 1 if existing else 1
    return f"RUN-{n:03d}"


def get(run_id):
    if not RUN_ID.match(run_id or "") or not (EXEC_DIR / run_id).exists():
        return None
    folder = EXEC_DIR / run_id
    meta = _read(folder / "execution_metadata.json", {}) or {}
    return {**meta, "id": run_id,
            "results": (_read(folder / "results.json", {}) or {}).get("tests", []),
            "ai_analysis": _read(folder / "ai_analysis.json"),
            "snapshot": sorted(str(p.relative_to(folder / "snapshot")).replace("\\", "/")
                               for p in (folder / "snapshot").rglob("*") if p.is_file()
                               and "__pycache__" not in p.parts)}


def listing(project_id=None, all_projects=False):
    """Campagnes du projet courant (ou de tous les projets), de la plus récente à la plus ancienne."""
    pid = project_id or projects.current_id()
    out = []
    for run_id in reversed(ids()):
        meta = _read(EXEC_DIR / run_id / "execution_metadata.json", {}) or {}
        if all_projects or meta.get("project_id", projects.DEFAULT) == pid:
            out.append({**meta, "id": run_id})
    return out


def _key(nodeid):
    """Identifiant stable d'un test, quel que soit l'instantané d'où il a été lancé."""
    return SNAP_PREFIX.sub("", nodeid)


def compare(a, b):
    """Différences test par test entre deux campagnes (a = référence, b = nouvelle)."""
    ra, rb = get(a), get(b)
    if not ra or not rb:
        raise ValueError("Campagne inconnue")
    left = {_key(t["nodeid"]): t for t in ra["results"]}
    right = {_key(t["nodeid"]): t for t in rb["results"]}
    rows = []
    for key in sorted(set(left) | set(right)):
        x, y = left.get(key), right.get(key)
        if x and y:
            state = ("identique" if x["outcome"] == y["outcome"] else
                     "corrigé" if y["outcome"] == "passed" else
                     "régression" if x["outcome"] == "passed" else "changé")
        else:
            state = "nouveau" if y else "supprimé"
        rows.append({"test": key.split("::")[-1], "file": key.split("::")[0].split("/")[-1],
                     "cases": (y or x)["cases"], "a": x and x["outcome"], "b": y and y["outcome"],
                     "state": state, "message": (y or {}).get("message", "")[:300]})
    order = ["régression", "changé", "corrigé", "nouveau", "supprimé", "identique"]
    rows.sort(key=lambda r: order.index(r["state"]))
    count = {s: sum(r["state"] == s for r in rows)
             for s in ("identique", "corrigé", "régression", "changé", "nouveau", "supprimé")}
    same_inputs = {k: ra.get("fingerprints", {}).get(k) == rb.get("fingerprints", {}).get(k)
                   for k in ("requirements", "cases", "tests")}
    return {"a": ra, "b": rb, "rows": rows, "count": count, "same_inputs": same_inputs}


# ------------------------------------------------------------------ environnement
def _git(*args):
    try:
        return subprocess.run(["git", "-c", "safe.directory=*", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _dependencies():
    from importlib import metadata
    names = []
    for req in ("requirements.txt", "requirements-app.txt"):
        path = ROOT / req
        if path.exists():
            names += [re.split(r"[=<>~ \[]", l.strip())[0] for l in path.read_text().splitlines()
                      if l.strip() and not l.startswith(("#", "-"))]
    out = {}
    for name in dict.fromkeys(names):
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "non installé"
    return out


def _llm_info():
    from . import llm
    try:
        p = llm.provider()
        return {"provider": p.name, "model": os.environ.get("LLM_MODEL") or p.default_model,
                "configured": llm.is_configured()}
    except llm.LLMError as exc:
        return {"provider": None, "model": None, "configured": False, "error": str(exc)}


def _prompt_versions():
    out = {}
    for path in sorted((PROMPTS_DIR / "templates").glob("*.md")):
        m = re.search(r"^version:\s*(\S+)", path.read_text(encoding="utf-8"), re.M)
        out[path.stem] = m.group(1) if m else "?"
    return out


def _fingerprint(folder):
    import hashlib
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(p.relative_to(folder).as_posix().encode())
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ instantané
def _snapshot_current(dest):
    shutil.copytree(REQ_DIR, dest / "requirements", ignore=shutil.ignore_patterns("*.pyc"))
    (dest / "cases").mkdir(parents=True)
    for p in CASES_DIR.glob("REQ-*.json"):  # cas validés seulement, jamais cases/proposed/
        shutil.copy2(p, dest / "cases" / p.name)
    tests = dest / "tests"
    if projects.is_web():  # scripts Playwright de l'équipe + association cas -> scripts VALIDÉE
        shutil.copytree(TESTS_DIR.real(), tests, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        _write(tests / "_mapping.json", projects.mapping())
        return
    (tests / "generated").mkdir(parents=True)
    shutil.copy2(TESTS_DIR.parent / "conftest.py", tests / "conftest.py")
    (tests / "__init__.py").write_text("", encoding="utf-8")
    (tests / "generated" / "__init__.py").write_text("", encoding="utf-8")
    for p in TESTS_DIR.glob("test_req_*.py"):  # code APPROUVÉ uniquement
        shutil.copy2(p, tests / "generated" / p.name)


# ------------------------------------------------------------------ exécution
def run(label="", demo_bug=False, replay_of=None, verify=True, log=print):
    """Crée et exécute une campagne. Renvoie ses métadonnées."""
    if replay_of:  # un rejeu s'exécute dans le projet de la campagne d'origine
        pid = (_read(EXEC_DIR / replay_of / "execution_metadata.json", {}) or {}).get("project_id", projects.DEFAULT)
        if pid != projects.current_id():
            with projects.use(pid):
                return run(label, demo_bug, replay_of, verify, log)
    project = projects.current()
    if project.get("kind") not in ("api", "web"):
        raise ValueError(f"Le projet « {project['name']} » n'a pas d'application cible : rien à exécuter.")
    run_id = next_id()
    folder = EXEC_DIR / run_id
    snap = folder / "snapshot"
    if replay_of:
        source = EXEC_DIR / replay_of / "snapshot"
        if not RUN_ID.match(replay_of) or not source.exists():
            raise ValueError(f"Campagne à rejouer introuvable : {replay_of}")
        original = _read(EXEC_DIR / replay_of / "execution_metadata.json", {}) or {}
        demo_bug = original.get("demo_bug") if demo_bug is None else demo_bug
        shutil.copytree(source, snap, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        _snapshot_current(snap)
    started, t0 = _now(), time.time()
    log(f"{run_id} : {'rejeu de ' + replay_of if replay_of else 'nouvelle campagne'}"
        + (" avec bug injecté" if demo_bug else ""))

    web = project["kind"] == "web"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "QA_PROJECT": project["id"],
           "QA_RESULTS_FILE": str(REPORTS_DIR / "results.json")}
    env.pop("QA_DEMO_BUG", None)
    if demo_bug:
        env["QA_DEMO_BUG"] = project.get("demo_bug", "fee_cap") if demo_bug is True else str(demo_bug)
    if web:
        env["QA_CASE_MAPPING"] = str(snap / "tests" / "_mapping.json")
        env["QA_ARTIFACTS_DIR"] = str(folder / "artifacts")
        if project.get("base_url"):  # application déjà lancée par l'utilisateur (sinon les tests la démarrent)
            env["USERMGMT_URL"] = project["base_url"]
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "results.json").unlink(missing_ok=True)
    (REPORTS_DIR / "coverage.json").unlink(missing_ok=True)
    rel = snap.relative_to(ROOT).as_posix() + "/tests"
    proc = subprocess.run([sys.executable, "-m", "pytest", rel, "-q", "-p", "no:cacheprovider",
                           "--import-mode=importlib", f"--cov={project.get('cov', 'app')}", "--cov-branch",
                           f"--cov-report=json:{REPORTS_DIR / 'coverage.json'}",
                           f"--junitxml={folder.as_posix()}/junit.xml"],
                          cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    target = "navigateur Chromium (Playwright)" if web else "in-process"
    results = _read(REPORTS_DIR / "results.json")
    infra_error = results is None or (proc.returncode not in (0, 1))
    tests = (results or {}).get("tests", [])
    for t in tests:  # nodeid stable (tests/generated/…) + chemin réel pour relire le code exécuté
        t["source"] = t["nodeid"]
        t["nodeid"] = _key(t["nodeid"])
    _write(REPORTS_DIR / "results.json", {"target": target, "run_id": run_id, "tests": tests})
    _write(folder / "results.json", {"target": target, "run_id": run_id, "tests": tests})
    summary = next((l for l in reversed(proc.stdout.splitlines()) if " in " in l), "").strip("= ")
    log(f"pytest : {summary or 'aucun résultat'}")

    verdicts = None
    if verify and tests and not infra_error:
        from agents.verifier import Verifier
        verdicts = Verifier().run()
        _write(folder / "ai_analysis.json", verdicts)

    os.environ["QA_RUN_ID"] = run_id
    if demo_bug:
        os.environ["QA_DEMO_BUG"] = env["QA_DEMO_BUG"]
    try:
        from . import report
        metrics = report.build() if tests else None
    finally:
        os.environ.pop("QA_RUN_ID", None)
        os.environ.pop("QA_DEMO_BUG", None)
    (folder / "report").mkdir(exist_ok=True)
    for name in ("metrics.json", "summary.md", "report.html", "coverage.json"):
        if (REPORTS_DIR / name).exists():
            shutil.copy2(REPORTS_DIR / name, folder / "report" / name)

    outcomes = {k: sum(t["outcome"] == k for t in tests) for k in ("passed", "failed", "error", "skipped")}
    executed = outcomes["passed"] + outcomes["failed"] + outcomes["error"]
    meta = {
        "run_id": run_id, "project_id": project["id"], "project_name": project["name"], "label": label,
        "kind": "replay" if replay_of else "execution", "replay_of": replay_of,
        "started_at": started, "finished_at": _now(), "duration_s": round(time.time() - t0, 1),
        "status": "infra_error" if infra_error else ("failed" if outcomes["failed"] + outcomes["error"] else "passed"),
        "pytest_returncode": proc.returncode,
        "pytest_output_tail": "\n".join((proc.stdout + proc.stderr).splitlines()[-15:]) if infra_error else "",
        "demo_bug": env.get("QA_DEMO_BUG"), "target": target,
        "totals": {"total": len(tests), **outcomes,
                   "pass_rate": round(100 * outcomes["passed"] / executed, 1) if executed else None},
        "requirements": sorted(p.stem for p in (snap / "requirements").glob("REQ-*.md")),
        "validated_cases": sum(len((_read(p, {}) or {}).get("cases", [])) for p in (snap / "cases").glob("*.json")),
        "test_files": sorted(p.name for p in (snap / "tests" / ("" if web else "generated")).glob("test_*.py")),
        "artifacts": sorted(p.name for p in (folder / "artifacts").glob("*")) if web else [],
        "fingerprints": {k: _fingerprint(snap / k) for k in ("requirements", "cases", "tests")},
        "git": {"commit": _git("rev-parse", "--short", "HEAD") or None,
                "dirty": bool(_git("status", "--porcelain", "--", *(
                    ["usermgmt", "automation", "projects"] if web else ["app", "tests", "cases", "requirements"])))},
        "python": platform.python_version(), "platform": platform.platform(),
        "environment": "ci" if os.environ.get("CI") else "local",
        "dependencies": _dependencies(), "llm": _llm_info(), "prompt_versions": _prompt_versions(),
        "ai_summary": (verdicts or {}).get("summary"),
        "code_coverage": (metrics or {}).get("code_coverage"),
    }
    _write(folder / "execution_metadata.json", meta)
    log(f"{run_id} enregistrée dans data/executions/{run_id}/ ({meta['duration_s']} s)")
    return meta


def main(argv):
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m pipeline.campaign", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run"); p.add_argument("--demo-bug", action="store_true"); p.add_argument("--label", default="")
    p = sub.add_parser("replay"); p.add_argument("run_id"); p.add_argument("--label", default="")
    sub.add_parser("list")
    p = sub.add_parser("compare"); p.add_argument("a"); p.add_argument("b")
    args = parser.parse_args(argv)
    if args.cmd == "run":
        meta = run(args.label, args.demo_bug)
    elif args.cmd == "replay":
        meta = run(args.label or f"Rejeu de {args.run_id}", None, replay_of=args.run_id)
    elif args.cmd == "list":
        for m in listing():
            t = m.get("totals", {})
            print(f"{m['id']}  {m.get('started_at', '')[:16]}  {m.get('kind', ''):<9} "
                  f"{t.get('passed', 0)}/{t.get('total', 0)} réussis  {m.get('status', '')}"
                  + (f"  (rejeu de {m['replay_of']})" if m.get("replay_of") else ""))
        return 0
    else:
        c = compare(args.a, args.b)
        print(f"{args.a} -> {args.b} : " + ", ".join(f"{v} {k}" for k, v in c["count"].items() if v))
        for r in c["rows"]:
            if r["state"] != "identique":
                print(f"  {r['state']:<11} {r['test']}  {r['a']} -> {r['b']}")
        return 0
    # code de sortie : 0 campagne réussie, 1 échecs fonctionnels, 2 erreur d'infrastructure
    return {"passed": 0, "failed": 1}.get(meta["status"], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
