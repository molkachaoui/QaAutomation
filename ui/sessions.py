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
import threading
import traceback
import uuid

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


def _analyse(sid, req_ids):
    from agents.analyst import Analyst
    agent = Analyst() if llm.is_configured() else None
    for req_id in req_ids:
        prop = workflow.proposal(req_id)
        if agent is None:
            if prop:
                say(sid, "analyst", f"{req_id} : pas de clé LLM, je reprends la proposition existante "
                                    f"({prop.get('model')}).", kind="cases", requirement_id=req_id)
            else:
                say(sid, "analyst", f"{req_id} : pas de clé LLM et aucune proposition existante.")
            continue
        if prop and not prop.get("finalized_at") and workflow.review_counts(prop)["pending"] < len(prop["cases"]):
            say(sid, "analyst", f"{req_id} : une revue est déjà en cours sur la proposition actuelle, "
                                "je ne l'écrase pas.", kind="cases", requirement_id=req_id)
            continue
        say(sid, "analyst", f"{req_id} : lecture de l'exigence et recherche de cas similaires (RAG)…")
        data = agent.run(req_id)
        rag_ids = ", ".join(r["case"] for r in data["rag_examples"]) or "aucun"
        say(sid, "analyst", f"{req_id} : {len(data['cases'])} cas proposés. Exemples validés utilisés : "
                            f"{rag_ids}. À vous de valider chaque cas.", kind="cases", requirement_id=req_id)


def _link(sid, req_ids):
    """Projet web : l'Agent Générateur associe les cas validés aux scripts Playwright existants."""
    from agents.linker import Linker
    agent = Linker()
    n = len(registry.scripts())
    for req_id in req_ids:
        if not workflow.validated(req_id)["cases"]:
            say(sid, "test_writer", f"{req_id} : aucun cas validé, rien à associer.")
            continue
        say(sid, "test_writer", f"{req_id} : association des cas validés aux {n} scripts Playwright de l'équipe…")
        path, history = agent.run(req_id)
        prop = workflow.proposed_test(req_id) or {}
        left = history[-1]["issues"]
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
        return
    results = _read(REPORTS_DIR / "results.json", {"tests": []})["tests"]
    mine = [x for x in results if any(c[3:9] in req_ids for c in x["cases"])]  # TC-REQ-11-04
    ok = sum(x["outcome"] == "passed" for x in mine)
    say(sid, "executor", f"Campagne {meta['run_id']} : {t['passed']}/{t['total']} tests réussis en {meta['duration_s']} s. "
                         f"Exigences de la discussion ({', '.join(req_ids)}) : {ok}/{len(mine)} tests réussis.",
        kind="execution", run_id=meta["run_id"])
    out = _read(campaign.EXEC_DIR / meta["run_id"] / "ai_analysis.json", {"summary": {}, "verdicts": [], "failed_tests": 0})
    s = out["summary"] or {}
    say(sid, "verifier", f"{out.get('failed_tests', 0)} échec(s) analysé(s) : {s.get('bug_application', 0)} bug(s) de "
                         f"l'application, {s.get('test_incorrect', 0)} test(s) incorrect(s), {s.get('indetermine', 0)} "
                         "indéterminé(s). Le verdict réussi/échoué vient de pytest, l'IA ne fait qu'interpréter.",
        kind="verdicts", verdicts=out.get("verdicts", []))


def _report(sid, feedback=""):
    from agents.reporter import Reporter
    meta = Reporter().run(feedback=feedback)
    say(sid, "reporter", f"Brouillons rédigés ({meta['model']}) : rapport pour les développeurs et "
                         "synthèse QA. Relisez-les puis approuvez-les avant diffusion.", kind="report")


ACTIONS = {"analyse": ("Agent Analyste", _analyse), "generate": ("Agent Générateur", _generate),
           "execute": ("Exécution + Vérificateur", _execute), "report": ("Agent Rapporteur", _report)}


def start(sid, action, **kwargs):
    if action not in ACTIONS:
        raise ValueError("Action inconnue")
    pid = (get(sid) or {}).get("project") or registry.current_id()
    with _LOCK:
        if any(_BUSY.values()):
            raise RuntimeError("Un agent travaille déjà : attendez la fin de son message.")
        _BUSY[sid] = ACTIONS[action][0]

    def work():
        registry.set_current(pid)  # l'agent travaille dans le projet de la discussion
        try:
            ACTIONS[action][1](sid, **kwargs)
        except Exception as exc:  # le chat doit toujours recevoir une réponse
            say(sid, "system", f"Échec de « {ACTIONS[action][0]} » : {exc}", kind="error",
                trace=traceback.format_exc()[-1500:])
        finally:
            _BUSY.pop(sid, None)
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
