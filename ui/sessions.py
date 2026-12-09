"""Projets et discussions (sessions d'analyse) de l'interface conversationnelle.

    projects/<id>.json          un projet = un système sous test (voir pipeline/projects.py)
    memory/sessions/<id>.json   une discussion : exigences ciblées + fil de messages des agents

Chaque action lancée depuis le chat s'exécute en arrière-plan (une à la fois) et ajoute ses
messages au fil ; la page interroge la discussion pour afficher les nouveaux messages.
Les cartes interactives (cas à valider, rapports à approuver) lisent l'état courant des
fichiers du flux (cases/proposed, reports/drafts) : le chat ne duplique pas les données.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path

from agents import memory, workflow
from pipeline import llm, projects as registry
from pipeline.common import REPORTS_DIR, REQ_DIR, ROOT

SESSIONS_DIR = ROOT / "memory" / "sessions"  # discussions de tous les projets
SESSION_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")
ROLES = {"user": "Vous", "system": "Orchestrateur", "analyst": "Agent Analyste",
         "test_writer": "Agent Générateur", "executor": "Exécution (pytest)",
         "verifier": "Agent Vérificateur", "reporter": "Agent Rapporteur"}
_LOCK = threading.Lock()
_BUSY = {}
_PENDING = []  # actions du parcours guidé en attente : (sid, action, kwargs)


def _read(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ------------------------------------------------------------------ projets
def projects():
    return registry.listing()


def project(pid):
    return registry.get(pid)


def project_overview(pid):
    """Scénarios validés, discussions et rapports publiés d'un projet (page d'accueil)."""
    reqs = []
    for req_id in workflow.requirement_ids():
        st = workflow.requirement_status(req_id)
        reqs.append({"id": req_id, "title": workflow.requirement_title(req_id), **st,
                     "cases": workflow.validated(req_id)["cases"]})
    published_dir = REPORTS_DIR / "published"
    published = sorted((p.name for p in published_dir.glob("*_2*.md")), reverse=True) \
        if published_dir.exists() else []
    return {"requirements": reqs, "sessions": [card(s) for s in sessions() if s["project"] == pid],
            "published": published, "review": workflow.acceptance_stats()}


# ------------------------------------------------------------------ discussions
THUMBS = ("t-violet", "t-peach", "t-blue", "t-rose", "t-sand")


def card(session):
    """Résumé d'une discussion pour les cartes de l'accueil."""
    kinds = [m.get("kind") for m in session["messages"]]
    published = any(m.get("published") for m in session["messages"])
    bugs = sum(v["verdict"] == "bug_application" for m in session["messages"] if m.get("kind") == "verdicts"
               for v in m.get("verdicts", []))
    if published:
        status, tone, group = "Rapport publié", "ok", "published"
    elif bugs:
        status, tone, group = f"{bugs} bug(s)", "ko", "bugs"
    elif "report" in kinds:
        status, tone, group = "Rapport à valider", "na", "review"
    elif "cases" in kinds:
        status, tone, group = "Cas à valider", "na", "review"
    else:
        status, tone, group = "Nouvelle", "", "new"
    n = sum(len(workflow.validated(r)["cases"]) for r in session["requirements"] if r in workflow.requirement_ids())
    visual = "line" if "verdicts" in kinds else "bars" if "tests" in kinds or "execution" in kinds else "list"
    return {**session, "status": status, "tone": tone, "group": group, "n_cases": n, "visual": visual,
            "thumb": THUMBS[int(session["id"][-4:], 16) % len(THUMBS)],
            "tag": session["requirements"][0] if len(session["requirements"]) == 1
            else (f"{len(session['requirements'])} exigences" if session["requirements"] else "Projet")}


def sessions():
    rows = [_read(p) for p in SESSIONS_DIR.glob("*.json")]
    rows = [r for r in rows if r]
    for r in rows:
        r["busy"] = _BUSY.get(r["id"])
    return sorted(rows, key=lambda r: r["created_at"], reverse=True)


def get(sid):
    if not SESSION_ID.match(sid or ""):
        return None
    data = _read(SESSIONS_DIR / f"{sid}.json")
    if data:
        data["busy"] = _BUSY.get(sid)
    return data


def create(pid, requirement_ids, title=""):
    sid = f"{memory.now()[:19].replace('-', '').replace(':', '').replace('T', '-')}-{uuid.uuid4().hex[:4]}"
    reqs = [r for r in requirement_ids if r in workflow.requirement_ids()]
    data = {"id": sid, "project": pid, "created_at": memory.now(),
            "title": title or (f"Analyse {', '.join(reqs)}" if reqs else "Nouvelle analyse"),
            "requirements": reqs, "messages": []}
    _write(SESSIONS_DIR / f"{sid}.json", data)
    return get(sid)


def say(sid, role, text, kind="text", **data):
    with _LOCK:
        path = SESSIONS_DIR / f"{sid}.json"
        session = _read(path)
        if session is None:
            return None
        msg = {"n": len(session["messages"]), "role": role, "kind": kind, "text": text,
               "at": memory.now(), **data}
        session["messages"].append(msg)
        _write(path, session)
        return msg


def update(sid, **fields):
    with _LOCK:
        path = SESSIONS_DIR / f"{sid}.json"
        session = _read(path)
        session.update(fields)
        _write(path, session)
        return session


# ------------------------------------------------------------------ actions
def add_requirement(sid, title, body):
    """Crée requirements/REQ-XX.md à partir d'un texte collé dans le chat."""
    existing = workflow.requirement_ids()
    req_id = f"REQ-{max((int(r[4:]) for r in existing), default=0) + 1:02d}"
    title = (title or body.strip().splitlines()[0])[:120].strip("# ")
    (REQ_DIR / f"{req_id}.md").write_text(f"# {req_id} — {title}\n\n{body.strip()}\n", encoding="utf-8",
                                          newline="\n")
    session = get(sid)
    update(sid, requirements=session["requirements"] + [req_id])
    say(sid, "user", f"Nouvelle exigence {req_id} : {title}", kind="text")
    say(sid, "system", f"{req_id} ajoutée dans requirements/{req_id}.md.", requirement_ids=[req_id])
    return req_id


def _step(sid, req_id):
    """Parcours guidé : intertitre « Exigence k sur N »."""
    reqs = (get(sid) or {}).get("requirements", [])
    if req_id in reqs:
        say(sid, "system", f"Exigence {reqs.index(req_id) + 1} sur {len(reqs)} · {req_id} {workflow.requirement_title(req_id)}",
            kind="step")


def _analyse(sid, req_ids):
    from agents.analyst import Analyst
    guided = (get(sid) or {}).get("guided")
    agent = Analyst() if llm.is_configured() else None
    for req_id in req_ids:
        if guided:
            _step(sid, req_id)
        prop = workflow.proposal(req_id)
        if guided and prop:  # déjà proposée : on la montre, on ne rappelle pas l'IA
            if prop.get("finalized_at"):
                _link(sid, [req_id])
            else:
                say(sid, "analyst", f"{len(prop['cases'])} cas proposés, à valider.", kind="cases", requirement_id=req_id)
            continue
        if agent is None:
            if prop:
                say(sid, "analyst", f"{req_id} : pas de clé LLM, je reprends la proposition existante "
                                    f"({prop.get('model')}).", kind="cases", requirement_id=req_id)
            else:
                say(sid, "analyst", f"{req_id} : {llm.missing_key_message()} et aucune proposition existante : "
                                    "je ne peux pas proposer de cas.")
            continue
        if prop and not prop.get("finalized_at") and workflow.review_counts(prop)["pending"] < len(prop["cases"]):
            say(sid, "analyst", f"{req_id} : une revue est déjà en cours sur la proposition actuelle, "
                                "je ne l'écrase pas.", kind="cases", requirement_id=req_id)
            continue
        if not guided:
            say(sid, "analyst", f"{req_id} : lecture de l'exigence et recherche de cas similaires (RAG)…")
        data = agent.run(req_id)
        rag_ids = ", ".join(r["case"] for r in data["rag_examples"]) or "aucun"
        say(sid, "analyst", (f"{len(data['cases'])} cas proposés, à valider." if guided else
                             f"{req_id} : {len(data['cases'])} cas proposés. Exemples validés utilisés : "
                             f"{rag_ids}. À vous de valider chaque cas."), kind="cases", requirement_id=req_id)


def _link(sid, req_ids):
    """Projet web : l'Agent Générateur associe les cas validés aux scripts Playwright existants."""
    from agents.linker import Linker
    agent = Linker()
    n = len(registry.scripts())
    for req_id in req_ids:
        if not workflow.validated(req_id)["cases"]:
            say(sid, "test_writer", f"{req_id} : aucun cas validé, rien à associer.")
            continue
        guided = (get(sid) or {}).get("guided")
        if not guided:
            say(sid, "test_writer", f"{req_id} : association des cas validés aux {n} scripts Playwright de l'équipe…")
        path, history = agent.run(req_id)
        prop = workflow.proposed_test(req_id) or {}
        left = history[-1]["issues"]
        if guided:
            say(sid, "test_writer", "Association cas → scripts proposée, à relire et approuver."
                + (f" Remarque : {' / '.join(left)}" if left else ""), kind="tests", requirement_id=req_id, file=path.name)
            continue
        say(sid, "test_writer", f"{req_id} : association proposée ({prop.get('method', '?')})."
            + (f" Remarques : {' / '.join(left)}." if left else " Chaque cas a au moins un script.")
            + " Elle ne sera utilisée qu'après ton approbation ci-dessous (tu peux la corriger).",
            kind="tests", requirement_id=req_id, file=path.name)


def _generate(sid, req_ids):
    from agents.test_writer import TestWriter
    if registry.is_web():
        return _link(sid, req_ids)
    if not llm.is_configured():
        say(sid, "test_writer", f"{llm.missing_key_message()} : génération impossible. Les tests "
                                "versionnés restent utilisés.")
        return
    agent = TestWriter()
    for req_id in req_ids:
        if not workflow.validated(req_id)["cases"]:
            say(sid, "test_writer", f"{req_id} : aucun cas validé, rien à générer.")
            continue
        say(sid, "test_writer", f"{req_id} : écriture des tests à partir des cas validés…")
        path, history = agent.run(req_id)
        left = history[-1]["issues"]
        detail = "; ".join(f"passe {h['iteration']} : {len(h['issues'])} problème(s)" for h in history)
        say(sid, "test_writer", f"{req_id} : code de test proposé en {len(history)} itération(s) ({detail})."
            + (f" Problèmes restants : {' / '.join(left)}." if left else " Contrôles statiques OK.")
            + " Il ne sera exécuté qu'après ton approbation ci-dessous.",
            kind="tests", requirement_id=req_id, file=path.name)


def _execute(sid, req_ids, demo_bug=False):
    """Nouvelle campagne RUN-XXX : instantané, toute la suite (métriques cohérentes), Vérificateur."""
    from pipeline import campaign
    p = registry.current()
    how = ("scripts Playwright dans Chromium, reliés aux cas par l'association validée" if p.get("kind") == "web"
           else f"pytest --cov={p.get('cov', 'app')}")
    if not (get(sid) or {}).get("guided") or demo_bug:
        say(sid, "executor", "Nouvelle campagne : instantané des exigences, des cas validés et du code approuvé, "
                             f"puis {how}" + (f" (bug injecté : {p.get('demo_bug_label')})" if demo_bug else ""))
    meta = campaign.run(label=f"Discussion « {get(sid)['title']} »", demo_bug=demo_bug, log=lambda _m: None)
    t = meta["totals"]
    if meta.get("artifacts"):
        say(sid, "executor", f"Preuves des échecs (capture d'écran + trace Playwright) : "
                             f"data/executions/{meta['run_id']}/artifacts/ ({len(meta['artifacts'])} fichier(s)).")
    if meta["status"] == "infra_error":
        say(sid, "executor", f"{meta['run_id']} : erreur d'infrastructure (pytest code {meta['pytest_returncode']}), "
                             "ce n'est pas un échec fonctionnel.", kind="error", trace=meta.get("pytest_output_tail", ""))
        return None
    results = _read(REPORTS_DIR / "results.json", {"tests": []})["tests"]
    mine = [x for x in results if any(c[3:9] in req_ids for c in x["cases"])]  # TC-REQ-11-04
    ok = sum(x["outcome"] == "passed" for x in mine)
    say(sid, "executor", f"Campagne {meta['run_id']} : {t['passed']}/{t['total']} tests réussis en {meta['duration_s']} s."
                         + ("" if (get(sid) or {}).get("guided") else
                            f" Exigences de la discussion ({', '.join(req_ids)}) : {ok}/{len(mine)} tests réussis."),
        kind="execution", run_id=meta["run_id"])
    out = _read(campaign.EXEC_DIR / meta["run_id"] / "ai_analysis.json", {"summary": {}, "verdicts": [], "failed_tests": 0})
    s = out["summary"] or {}
    if (get(sid) or {}).get("guided") and not out.get("failed_tests"):
        return meta  # aucun échec : rien à analyser, pas de message en plus
    say(sid, "verifier", f"{out.get('failed_tests', 0)} échec(s) analysé(s) : {s.get('bug_application', 0)} bug(s) de "
                         f"l'application, {s.get('test_incorrect', 0)} test(s) incorrect(s), {s.get('indetermine', 0)} "
                         "indéterminé(s). Le verdict réussi/échoué vient de pytest, l'IA ne fait qu'interpréter.",
        kind="verdicts", verdicts=out.get("verdicts", []))
    return meta


def _report(sid, feedback=""):
    from agents.reporter import Reporter
    meta = Reporter().run(feedback=feedback)
    say(sid, "reporter", f"Brouillons rédigés ({meta['model']}) : rapport pour les développeurs et "
                         "synthèse QA. Relisez-les puis approuvez-les avant diffusion.", kind="report")


# ------------------------------------------------------------------ parcours guidé (projet web)
def _fmt_s(x):
    return f"{x:.1f}".replace(".", ",") + " s"


def _trial(sid, req_ids):
    """Essai en direct des scripts associés à une exigence approuvée (aucune campagne n'est créée)."""
    p = registry.current()
    catalog = {x["id"]: x for x in registry.scripts()}
    mapping = registry.mapping()
    folder = registry.path("tests")
    for req_id in req_ids:
        by_case = {c: ids for c, ids in mapping["cases"].items() if c.startswith(f"TC-{req_id}-")}
        ids = sorted({x for v in by_case.values() for x in v if x in catalog})
        if not ids:
            say(sid, "executor", f"{req_id} : aucun script associé, rien à essayer.")
            continue
        previous = {t.get("script"): t.get("duration", 0) for t in
                    _read(REPORTS_DIR / "results.json", {"tests": []}).get("tests", [])}
        guess = 4 + sum(previous.get(i) or 2 for i in ids)
        say(sid, "executor", f"Essai de {len(ids)} script(s) dans Chromium, environ {round(guess)} s…")
        with tempfile.TemporaryDirectory(prefix="qa-essai-") as tmp:
            results = os.path.join(tmp, "results.json")
            env = {**os.environ, "PYTHONIOENCODING": "utf-8", "QA_PROJECT": p["id"], "QA_RESULTS_FILE": results,
                   "QA_CASE_MAPPING": str(registry.mapping_file()), "QA_ARTIFACTS_DIR": os.path.join(tmp, "artifacts")}
            env.pop("QA_DEMO_BUG", None)
            if p.get("base_url"):
                env["USERMGMT_URL"] = p["base_url"]
            targets = [f"{folder.relative_to(ROOT).as_posix()}/{catalog[i]['file']}::{catalog[i]['test']}" for i in ids]
            t0 = time.time()
            proc = subprocess.run([sys.executable, "-m", "pytest", *targets, "-q", "-p", "no:cacheprovider",
                                   "--import-mode=importlib", "--no-header", "--show-capture=no", "--tb=short"], cwd=ROOT, env=env,
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            elapsed = time.time() - t0
            tests = (_read(Path(results), {"tests": []}) or {"tests": []})["tests"]
        if not tests:
            say(sid, "executor", f"{req_id} : l'essai n'a produit aucun résultat (pytest code {proc.returncode}). "
                                 "Ce n'est pas un échec fonctionnel : problème d'environnement.", kind="error",
                trace=(proc.stdout + proc.stderr)[-1500:])
            continue
        rows = [{"script": t.get("script"), "name": t["nodeid"].split("::")[-1], "outcome": t["outcome"],
                 "duration": t.get("duration", 0), "cases": t.get("cases", []), "message": t.get("message", ""),
                 "doc": (catalog.get(t.get("script")) or {}).get("doc", "")} for t in tests]
        ok = sum(r["outcome"] == "passed" for r in rows)
        say(sid, "executor", f"{ok}/{len(rows)} script(s) réussi(s) en {_fmt_s(elapsed)}",
            kind="trial", requirement_id=req_id, tests=rows, total_s=round(elapsed, 1),
            output="\n".join((proc.stdout + proc.stderr).splitlines()[-40:]))
    _guided_next(sid)


def _guided_next(sid):
    """Parcours guidé : exigence terminée -> suivante ; toutes terminées -> campagne finale."""
    session = get(sid) or {}
    if not session.get("guided") or session.get("final_started"):
        return
    todo = [r for r in session["requirements"] if not workflow.has_tests(r)]
    if todo:
        _analyse(sid, [todo[0]])  # intertitre « Exigence k sur N » puis cas proposés
        return
    update(sid, final_started=True)
    _push(sid, session["requirements"])
    say(sid, "system", "Toutes les exigences sont traitées : campagne finale…", kind="step")
    meta = _execute(sid, session["requirements"])
    if meta:
        pid = session["project"]
        say(sid, "system", f"Campagne {meta['run_id']} terminée : {meta['totals']['passed']}/{meta['totals']['total']} "
                           "tests réussis. Le tableau de bord est à jour.",
            kind="next", buttons=[{"label": "Tableau de bord", "href": f"/tableau-de-bord?projet={pid}"},
                                  {"label": "Rapport HTML", "href": f"/rapport?projet={pid}", "light": True},
                                  {"label": "Rédiger les rapports", "action": "report", "light": True}])


def _push(sid, req_ids):
    """Étape 6 du pipeline : publication automatique des fichiers approuvés (si QA_AUTO_PUSH=1)."""
    from pipeline import publish
    if not publish.enabled():
        return
    say(sid, "system", "Publication des fichiers approuvés sur GitHub…")
    r = publish.push_approved(req_ids)
    say(sid, "system", r["message"], kind="text" if r["ok"] else "error")


def after_publish(sid, req_id):
    """Cas publiés : en parcours guidé, le Générateur propose tout de suite l'association aux scripts."""
    if (get(sid) or {}).get("guided") and registry.is_web():
        start(sid, "generate", queue=True, req_ids=[req_id])


def after_approval(sid, req_id):
    if (get(sid) or {}).get("guided") and registry.is_web():
        start(sid, "trial", queue=True, req_ids=[req_id])


ACTIONS = {"analyse": ("Agent Analyste", _analyse), "generate": ("Agent Générateur", _generate),
           "execute": ("Exécution + Vérificateur", _execute), "report": ("Agent Rapporteur", _report),
           "trial": ("Essai des scripts", _trial)}


def start(sid, action, queue=False, **kwargs):
    """Lance une action en arrière-plan. queue=True : si un agent travaille, elle attend son tour."""
    if action not in ACTIONS:
        raise ValueError("Action inconnue")
    pid = (get(sid) or {}).get("project") or registry.current_id()
    with _LOCK:
        if any(_BUSY.values()):
            if not queue:
                raise RuntimeError("Un agent travaille déjà : attendez la fin de son message.")
            _PENDING.append((sid, action, kwargs))
            return
        _BUSY[sid] = ACTIONS[action][0]

    def run_one(sid_, action_, kwargs_):
        registry.set_current((get(sid_) or {}).get("project") or pid)  # l'agent travaille dans le projet de la discussion
        try:
            ACTIONS[action_][1](sid_, **kwargs_)
        except Exception as exc:  # le chat doit toujours recevoir une réponse
            say(sid_, "system", f"Échec de « {ACTIONS[action_][0]} » : {exc}", kind="error",
                trace=traceback.format_exc()[-1500:])

    def work():
        item = (sid, action, kwargs)
        while item:
            run_one(*item)
            with _LOCK:
                _BUSY.pop(item[0], None)
                item = _PENDING.pop(0) if _PENDING else None
                if item:
                    _BUSY[item[0]] = ACTIONS[item[1]][0]
    threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------------ chat libre
WEB_SUGGESTIONS = [
    ("search", "Analyse toutes les exigences"),
    ("list", "Où en sont les exigences ?"),
    ("code", "Génère les tests des exigences validées"),
    ("play", "Exécute les tests et vérifie les échecs"),
    ("bug", "Lance les tests avec le bug de démonstration"),
    ("doc", "Rédige les rapports pour les développeurs et la QA"),
]
SUGGESTIONS = [
    ("search", "Analyse l'exigence REQ-11 sur les pénalités de retard"),
    ("list", "Où en sont les exigences ?"),
    ("play", "Exécute tous les tests et vérifie les échecs"),
    ("bug", "Lance les tests avec le bug de démonstration"),
    ("code", "Génère les tests des exigences validées"),
    ("doc", "Rédige les rapports pour les développeurs et la QA"),
]
def suggestions():
    return WEB_SUGGESTIONS if registry.is_web() else SUGGESTIONS


HELP = ("Je coordonne quatre agents. Vous pouvez écrire par exemple : « Analyse REQ-11 » "
        "(l'Analyste propose des cas à valider), « Génère les tests de REQ-11 », « Exécute les "
        "tests » (ajoutez « avec le bug » pour la démo du Vérificateur), « Rédige les rapports », "
        "ou « Où en sont les exigences ? ».")


def status_text(req_ids=None):
    lines = []
    for r in req_ids or workflow.requirement_ids():
        st = workflow.requirement_status(r)
        c = st["counts"]
        extra = f", {c['pending']} cas en attente de validation" if c["pending"] else ""
        lines.append(f"• {r} {workflow.requirement_title(r)} : {st['stage']} ({st['validated']} cas validés{extra})")
    verdicts = _read(REPORTS_DIR / "verdicts.json")
    if verdicts:
        s = verdicts["summary"]
        lines.append(f"Dernière exécution : {verdicts['failed_tests']} échec(s) sur {verdicts['total_tests']} tests "
                     f"({s['bug_application']} bug(s) de l'application, {s['test_incorrect']} test(s) incorrect(s)).")
    return "\n".join(lines)


def handle_message(sid, text):
    """Message libre : l'Orchestrateur choisit l'action, puis l'agent concerné répond dans le fil."""
    from agents.orchestrator import Orchestrator
    session = get(sid)
    say(sid, "user", text)
    if any(_BUSY.values()):
        say(sid, "system", "Un agent travaille déjà : attendez la fin de son message.", kind="error")
        return
    if session["title"] == "Nouvelle analyse":
        update(sid, title=text[:70] + ("…" if len(text) > 70 else ""))
    _BUSY[sid] = "Orchestrateur"
    try:
        d = Orchestrator().interpret(text, session["requirements"])
    finally:
        _BUSY.pop(sid, None)
    reqs = d["requirements"]
    if reqs and reqs != session["requirements"]:
        update(sid, requirements=reqs)
    action = d["action"]
    if action in NEEDS_REQS and not reqs:
        action = "help"
        d["reply"] = "Sur quelles exigences ? Citez-les (ex. REQ-11) ou écrivez « toutes »."
    if action == "status":
        from agents.orchestrator import requirements_in
        asked = requirements_in(text, workflow.requirement_ids())
        say(sid, "system", status_text(asked or None), source=d["source"])
        return
    if action == "help":
        say(sid, "system", d.get("reply") or HELP, source=d["source"])
        return
    kwargs = {}
    if action in ("analyse", "generate"):
        kwargs["req_ids"] = reqs
    if action == "execute":
        kwargs = {"req_ids": reqs or workflow.requirement_ids(), "demo_bug": bool(d.get("demo_bug"))}
    if action == "report":
        kwargs["feedback"] = d.get("feedback", "")
    say(sid, "system", (d.get("reply") or f"Je confie la demande à l'{ACTIONS[action][0]}.")
        + f"  [{d['source']}]", requirement_ids=reqs)
    start(sid, action, **kwargs)


NEEDS_REQS = ("analyse", "generate")
