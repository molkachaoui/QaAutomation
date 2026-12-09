"""Tableau de bord web du pipeline QA (Flask, local).

    python -m ui        -> http://127.0.0.1:8000

Pages : tableau de bord (flux des agents, métriques, lancement des étapes avec journal en direct),
validation humaine n°1 des cas proposés par l'Agent Analyste, verdicts de l'Agent Vérificateur
(avec arbitrage humain), validation humaine n°2 des rapports de l'Agent Rapporteur,
exigences → cas → tests (traçabilité), journal des prompts LLM, rapport HTML des métriques.
"""
import html
import json
import os
import re
import threading

from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_file, url_for

from pipeline import llm, projects, publish
from pipeline.common import CASES_DIR, LOG_DIR, PROMPT_LOG, REPORTS_DIR, REQ_DIR, TESTS_DIR, load_dotenv

from agents import memory, reporter, workflow

from . import dashboard as board, sessions
from .runner import RUNNER, STEPS

REQ_ID = re.compile(r"^REQ-\d{2}$")
LOG_NAME = re.compile(r"^[\w.-]+\.json$")
CASE_ID = re.compile(r"^TC-REQ-\d{2}-\d{2}$")
PUBLISHED_NAME = re.compile(r"^[\w-]+\.md$")


def _load(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _inline(text):
    line = html.escape(text)
    line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
    line = re.sub(r"(?<![\w*])_(.+?)_(?!\w)", r"<i>\1</i>", line)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", line)


def md_to_html(text, keep_title=False):
    """Rendu Markdown minimal (titres, listes, tableaux, blocs de code, gras) : exigences et rapports."""
    out, block, code = [], None, None

    def close():
        nonlocal block
        if block:
            out.append(f"</{block}>")
        block = None

    prev = ""
    for raw in text.splitlines():
        last, prev = prev, raw
        if raw.startswith("```"):
            if code is None:
                close()
                code = []
            else:
                out.append(f"<pre class='code'>{html.escape(chr(10).join(code))}</pre>")
                code = None
            continue
        if code is not None:
            code.append(raw)
            continue
        if raw.startswith("|"):
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            if block != "table":
                close()
                out.append("<table>")
                block = "table"
                out.append("<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells) + "</tr>")
            else:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells) + "</tr>")
            continue
        item = re.match(r"^(- |\d+\. )(.*)", raw)
        if item:
            kind = "ul" if item.group(1) == "- " else "ol"
            if block != kind:
                close()
                out.append(f"<{kind}>")
                block = kind
            out.append(f"<li>{_inline(item.group(2))}</li>")
            continue
        close()
        if raw.startswith("### "):
            out.append(f"<h4>{_inline(raw[4:])}</h4>")
        elif raw.startswith("## "):
            out.append(f"<h3>{_inline(raw[3:])}</h3>")
        elif raw.startswith("# "):
            if keep_title:
                out.append(f"<h2>{_inline(raw[2:])}</h2>")
        elif raw.strip():
            if out and out[-1].startswith("<p>") and last.strip():
                out[-1] = out[-1][:-4] + " " + _inline(raw) + "</p>"  # ligne de paragraphe repliée
            else:
                out.append(f"<p>{_inline(raw)}</p>")
    close()
    return "\n".join(out)


def requirement_title(req_id):
    first = (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8").splitlines()[0]
    return first.lstrip("# ").split(" — ", 1)[-1]


def results_by_case():
    results = _load(REPORTS_DIR / "results.json", {"tests": []})
    by_case = {}
    for test in results.get("tests", []):
        for cid in test["cases"]:
            by_case.setdefault(cid, []).append(test)
    return by_case


def case_status(tests):
    if not tests:
        return "non exécuté"
    return "passed" if all(t["outcome"] == "passed" for t in tests) else "failed"


def llm_config():
    try:
        p = llm.provider()
    except llm.LLMError as exc:
        return {"provider": "?", "model": "?", "key": False, "error": str(exc)}
    return {"provider": p.name, "model": os.environ.get("LLM_MODEL") or p.default_model,
            "key": bool(os.environ.get(p.key_env)), "key_env": p.key_env}


def prompt_records():
    if not PROMPT_LOG.exists():
        return []
    rows = []
    for line in PROMPT_LOG.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return list(reversed(rows))


def parse_steps(text):
    """Une étape par ligne : « action => résultat attendu »."""
    steps = []
    for line in (text or "").splitlines():
        if line.strip():
            action, _, expected = line.partition("=>")
            steps.append({"action": action.strip(), "expected": expected.strip()})
    return steps


def flow_summary():
    """Où en est chaque étape du flux multi-agents (carte du tableau de bord)."""
    statuses = [workflow.requirement_status(r) for r in workflow.requirement_ids()]
    pending = sum(s["counts"]["pending"] for s in statuses if s["stage"] in ("à valider", "prête à publier"))
    verdicts = _load(REPORTS_DIR / "verdicts.json", {})
    meta, _ = reporter.drafts()
    return {
        "to_review": sum(s["stage"] == "à valider" for s in statuses),
        "pending_cases": pending,
        "ready": sum(s["stage"] == "prête à publier" for s in statuses),
        "stale_tests": sum(s["stage"] in ("tests à régénérer", "cas validés") for s in statuses),
        "validated": sum(s["validated"] for s in statuses),
        "review": workflow.acceptance_stats(),
        "verdicts": verdicts.get("summary"),
        "reports": meta,
        "memory": {"cases": len(memory.validated_cases()), "errors": len(memory.ai_errors()),
                   "decisions": len(memory.decisions())},
    }


ICONS = {
    "grid": '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>',
    "chat": '<path d="M5 18l-1 3 4-1.5A8 8 0 1 0 5 18z"/>',
    "db": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3"/>',
    "check": '<path d="M5 12l4 4 10-10"/>',
    "bolt": '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
    "shield": '<path d="M12 3l7 3v6c0 4-3 7-7 9-4-2-7-5-7-9V6z"/>',
    "doc": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
    "chart": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
}


def icon(name):
    from markupsafe import Markup
    return Markup(f'<svg class="ico" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" '
                  f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


def sidebar():
    """Données de la barre latérale, présentes sur toutes les pages."""
    all_sessions = sessions.sessions()
    plist = [{**p, "n": sum(s["project"] == p["id"] for s in all_sessions)} for p in projects.listing()]
    user = os.environ.get("QA_USER_NAME", "Testeur QA")
    cfg = llm_config()
    sid = (request.view_args or {}).get("sid")
    current = next((s for s in all_sessions if s["id"] == sid), None)
    pid = projects.current_id()
    return {"projects": plist, "n_sessions": sum(s["project"] == pid for s in all_sessions),
            # seules les discussions qui ont servi (ou celle qui est ouverte) : pas de « Nouvelle analyse » vides
            "recent": [s for s in all_sessions if s["project"] == pid and (s["messages"] or s["id"] == sid)][:5],
            "pid": pid, "proj": projects.current(),
            "sid": sid, "current_empty": bool(current) and len(current["messages"]) == 0,
            "pending": sum(workflow.review_counts(workflow.proposal(r))["pending"]
                           for r in workflow.requirement_ids()) + len(workflow.pending_tests()),
            "user": user, "initials": "".join(w[0] for w in user.split()[:2]).upper(),
            "model": f"{cfg['provider']} · {cfg['model']}" if cfg.get("key") else f"{cfg['provider']} · sans clé"}


def _check_req(req_id):
    if not REQ_ID.match(req_id) or not (REQ_DIR / f"{req_id}.md").exists():
        abort(404)


def create_ui():
    load_dotenv()
    ui = Flask(__name__)
    ui.json.ensure_ascii = False

    # ---------------------------------------------- projet courant (contexte de chaque requête)
    @ui.before_request
    def _project():
        sid = (request.view_args or {}).get("sid")
        s = sessions.get(sid) if sid else None
        pid = (s or {}).get("project") or request.args.get("projet") or request.form.get("projet") \
            or request.cookies.get("qa_projet")
        if not projects.get(pid):
            pid = projects.DEFAULT
        g.project_token = projects.set_current(pid)

    @ui.after_request
    def _remember_project(resp):
        if resp.mimetype == "text/html" and not any(h.startswith("qa_projet=") for h in resp.headers.getlist("Set-Cookie")):
            resp.set_cookie("qa_projet", projects.current_id(), samesite="Lax")
        return resp

    @ui.teardown_request
    def _forget_project(_exc):
        token = g.pop("project_token", None)
        if token is not None:
            projects.reset_current(token)

    @ui.context_processor
    def _globals():
        return {"nav": request.endpoint, "icon": icon, "side": sidebar()}

    # ------------------------------------------------ entrée : une carte par projet
    THUMB_BY_KIND = {"api": "t-violet", "web": "t-blue", "none": "t-sand"}

    def _project_card(p):
        from pipeline import campaign
        with projects.use(p["id"]):
            reqs = workflow.requirement_ids()
            cases = sum(len(workflow.validated(r)["cases"]) for r in reqs)
            runs = campaign.listing(p["id"])
            last = runs[0] if runs else None
            if last:
                rate = (last.get("totals") or {}).get("pass_rate")
                bugs = (last.get("ai_summary") or {}).get("bug_application", 0)
                when = (last.get("started_at") or "")[:10]
            else:
                m = _load(REPORTS_DIR / "metrics.json", {}) or {}
                rate = m.get("pass_rate")
                bugs = ((_load(REPORTS_DIR / "verdicts.json", {}) or {}).get("summary") or {}).get("bug_application", 0)
                when = (m.get("generated_at") or "")[:10]
            pending = sum(workflow.review_counts(workflow.proposal(r))["pending"] for r in reqs)
        return {**p, "n_reqs": len(reqs), "n_cases": cases, "n_runs": len(runs), "rate": rate, "bugs": bugs,
                "when": when, "pending": pending, "thumb": THUMB_BY_KIND.get(p.get("kind"), "t-sand"),
                "tag": {"api": "API", "web": "Application web"}.get(p.get("kind"), "Sans application")}

    @ui.get("/")
    def landing():
        cards = [_project_card(p) for p in projects.listing()]
        return render_template("landing.html", cards=cards, landing=True)

    @ui.get("/analyses")
    def analyses():  # ancienne page « Analyses » : les discussions vivent maintenant dans chaque projet
        return redirect(url_for("home", projet=projects.current_id()))

    # ------------------------------------------------ tableau de bord d'un projet
    @ui.get("/tableau-de-bord")
    def home():
        pid = projects.current_id()
        req = request.args.get("exigence") or None
        if req:
            _check_req(req)
        d = board.data(req)
        return render_template("board.html", pid=pid, proj=projects.current(),
                               reqs=workflow.requirement_ids(), req=req, d=d,
                               donut=board.donut(d["execution"]), chart=board.line(d["history"]))

    @ui.post("/discussions")
    def new_session():
        reqs = [r for r in request.form.getlist("req") if REQ_ID.match(r)]
        # une discussion vide existe déjà dans ce projet : on la rouvre au lieu d'en créer une de plus
        empty = next((x for x in sessions.sessions() if x["project"] == projects.current_id() and not x["messages"]
                      and not x["requirements"]), None)
        s = empty if empty and not reqs else sessions.create(projects.current_id(), reqs)
        return redirect(url_for("session_page", sid=s["id"]))

    # ------------------------------------------------ nouveau projet (consultation seule ensuite)
    @ui.get("/projets/nouveau")
    def new_project_form():
        return render_template("project_new.html", suts=projects.SUTS, form={}, err=request.args.get("err"),
                               example=(projects.ROOT / "docs" / "exemples" / "exigences_user_management.md")
                               .read_text(encoding="utf-8"))

    @ui.post("/projets")
    def create_project():
        f = request.form
        text = f.get("requirements", "")
        upload = request.files.get("file")
        if upload and upload.filename:
            if not upload.filename.lower().endswith((".txt", ".md")):
                return render_template("project_new.html", suts=projects.SUTS, form=f, example="",
                                       err="Format non pris en charge : utilisez un fichier .txt ou .md."), 400
            text = (text + "\n\n" + upload.read().decode("utf-8", errors="replace")).strip()
        try:
            p = projects.create(f.get("name", ""), f.get("description", ""), f.get("sut", "none"), text,
                                author=os.environ.get("QA_USER_NAME", "Testeur QA"),
                                base_url=f.get("base_url", ""))
        except ValueError as exc:
            return render_template("project_new.html", suts=projects.SUTS, form=f, example="", err=str(exc)), 400
        with projects.use(p["id"]):
            reqs = workflow.requirement_ids()
            s = sessions.create(p["id"], reqs, title=f"Démarrage de {p['name']}")
            web = projects.is_web()
            sessions.update(s["id"], guided=web)
            sessions.say(s["id"], "system",
                         f"Projet « {p['name']} » créé · {len(reqs)} exigence(s)"
                         + (f" · {p['label']}" + (f" ({p['base_url']})" if p.get("base_url") else "")
                            if p.get("kind") != "none" else "") + ". "
                         + ("On traite une exigence à la fois : cas de test, validation, association aux "
                            "scripts, essai. Puis campagne finale, tableau de bord et rapports."
                            if web else
                            "Étape suivante : « Analyse toutes les exigences » pour que l'Agent Analyste propose "
                            "les cas de test, que vous validerez un par un."), requirement_ids=reqs)
            if web:
                try:
                    sessions.start(s["id"], "analyse", req_ids=reqs[:1])
                except RuntimeError:
                    pass
        resp = redirect(url_for("session_page", sid=s["id"]))
        resp.set_cookie("qa_projet", p["id"], samesite="Lax")
        return resp

    @ui.get("/discussions/<sid>")
    def session_page(sid):
        s = sessions.get(sid)
        if not s:
            abort(404)
        reqs = [{"id": r, "title": workflow.requirement_title(r)} for r in workflow.requirement_ids()]
        return render_template("session.html", s=s, proj=projects.get(s["project"]), reqs=reqs,
                               cfg=llm_config(), roles=sessions.ROLES, suggestions=sessions.suggestions())

    @ui.get("/api/discussions/<sid>")
    def api_session(sid):
        s = sessions.get(sid)
        if not s:
            abort(404)
        since = int(request.args.get("since", 0))
        return jsonify({**{k: v for k, v in s.items() if k != "messages"},
                        "messages": s["messages"][since:], "total": len(s["messages"])})

    @ui.post("/api/discussions/<sid>/exigences")
    def api_session_reqs(sid):
        if not sessions.get(sid):
            abort(404)
        ids = [r for r in (request.get_json(silent=True) or {}).get("ids", []) if REQ_ID.match(str(r))]
        s = sessions.get(sid)
        title = s["title"]
        if title.startswith(("Nouvelle analyse", "Analyse REQ-")):
            title = f"Analyse {', '.join(ids)}" if ids else "Nouvelle analyse"
        sessions.update(sid, requirements=ids, title=title)
        if ids:
            sessions.say(sid, "user", f"Exigences ciblées : {', '.join(ids)}")
        return jsonify({"requirements": ids})

    @ui.post("/api/discussions/<sid>/nouvelle-exigence")
    def api_new_requirement(sid):
        if not sessions.get(sid):
            abort(404)
        body = (request.get_json(silent=True) or {})
        if not body.get("text", "").strip():
            return jsonify({"error": "Texte de l'exigence vide"}), 400
        return jsonify({"id": sessions.add_requirement(sid, body.get("title", ""), body["text"])})

    @ui.post("/api/discussions/<sid>/action")
    def api_session_action(sid):
        s = sessions.get(sid)
        if not s:
            abort(404)
        body = request.get_json(silent=True) or {}
        action = body.get("action")
        labels = {"analyse": "Analyser les exigences", "generate": "Générer les tests",
                  "execute": "Exécuter les tests et vérifier", "report": "Rédiger les rapports"}
        kwargs = {}
        if action in ("analyse", "generate"):
            if not s["requirements"]:
                return jsonify({"error": "Choisissez d'abord au moins une exigence (bouton ◎ sous la zone de saisie)."}), 400
            kwargs["req_ids"] = s["requirements"]
        if action == "execute":
            kwargs["req_ids"] = s["requirements"] or workflow.requirement_ids()
        if action == "execute":
            kwargs["demo_bug"] = bool(body.get("demo_bug"))
        if action == "report":
            kwargs["feedback"] = body.get("feedback", "")
        sessions.say(sid, "user", labels.get(action, action)
                     + (" (avec le bug de démonstration)" if kwargs.get("demo_bug") else "")
                     + (f" — consigne : {kwargs['feedback']}" if kwargs.get("feedback") else ""))
        try:
            sessions.start(sid, action, **kwargs)
        except (ValueError, RuntimeError) as exc:
            sessions.say(sid, "system", str(exc), kind="error")
            return jsonify({"error": str(exc)}), 409
        return jsonify({"started": action}), 202

    @ui.post("/api/discussions/<sid>/message")
    def api_session_message(sid):
        if not sessions.get(sid):
            abort(404)
        text = ((request.get_json(silent=True) or {}).get("text") or "").strip()
        if not text:
            return jsonify({"error": "Message vide"}), 400

        pid = projects.current_id()

        def work():
            projects.set_current(pid)  # le fil d'exécution travaille sur le projet de la discussion
            try:
                sessions.handle_message(sid, text)
            except Exception as exc:  # le chat doit toujours recevoir une réponse
                sessions.say(sid, "system", f"Échec : {exc}", kind="error")
        threading.Thread(target=work, daemon=True).start()
        return jsonify({"accepted": True}), 202

    # cartes interactives du chat (même logique que les pages de validation)
    @ui.get("/api/proposition/<req_id>")
    def api_proposal(req_id):
        _check_req(req_id)
        prop = workflow.proposal(req_id)
        return jsonify({"proposal": prop, "counts": workflow.review_counts(prop),
                        "status": workflow.requirement_status(req_id),
                        "title": workflow.requirement_title(req_id)})

    @ui.post("/api/proposition/<req_id>/<case_id>")
    def api_review(req_id, case_id):
        _check_req(req_id)
        body = request.get_json(silent=True) or {}
        edits = body.get("edits")
        if edits and isinstance(edits.get("steps"), str):
            edits["steps"] = parse_steps(edits["steps"])
        if edits and isinstance(edits.get("test_data"), str):
            edits["test_data"] = workflow.parse_test_data(edits["test_data"])
        try:
            case = workflow.review_case(req_id, case_id, body.get("action", ""), edits=edits,
                                        reason=body.get("reason", "").strip())
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"case": case})

    @ui.post("/api/proposition/<req_id>/publier")
    def api_publish(req_id):
        _check_req(req_id)
        try:
            kept = workflow.finalize(req_id)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        sid = (request.get_json(silent=True) or {}).get("session")
        if sid and sessions.get(sid) and not sessions.get(sid).get("guided"):
            sessions.say(sid, "system", f"{req_id} : {len(kept)} cas validés publiés (cases/{req_id}.json) "
                                        "et ajoutés à la mémoire. Étape suivante : générer les tests.")
        if sid and sessions.get(sid):
            sessions.after_publish(sid, req_id)
        return jsonify({"published": len(kept)})

    @ui.get("/api/ci")
    def api_ci():
        from pipeline import ci
        return jsonify(ci.runs())

    @ui.post("/api/ci/lancer")
    def api_ci_launch():
        from pipeline import ci
        try:
            return jsonify({"ok": True, "repo": ci.dispatch(), "note": "Run demandé : il apparaît dans quelques secondes."})
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @ui.get("/api/script/<script_id>")
    def api_script(script_id):
        if not re.match(r"^TC\d{3}$", script_id):
            abort(404)
        src = projects.script_source(script_id)
        if not src:
            abort(404)
        return jsonify(src)

    @ui.get("/api/test/<req_id>")
    def api_test_code(req_id):
        _check_req(req_id)
        path = workflow.test_file(req_id)
        return jsonify({"name": "mapping.json" if projects.is_web() else path.name,
                        "code": workflow.current_test_text(req_id)})

    @ui.get("/api/brouillons")
    def api_drafts():
        meta, texts = reporter.drafts()
        return jsonify({"meta": meta, "names": reporter.REPORTS, "texts": texts,
                        "previews": {k: md_to_html(v, keep_title=True) for k, v in texts.items()}})

    @ui.post("/api/brouillons/<name>/approuver")
    def api_approve(name):
        if name not in reporter.REPORTS:
            abort(404)
        body = request.get_json(silent=True) or {}
        try:
            out = reporter.approve(name, body.get("text", ""))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        sid = body.get("session")
        if sid and sessions.get(sid):
            sessions.say(sid, "system", f"{reporter.REPORTS[name]} approuvé et publié : {out.name}",
                         published=out.name)
        return jsonify({"file": out.name})

    @ui.get("/api/panneau/<sid>")
    def api_panel(sid):
        s = sessions.get(sid)
        if not s:
            abort(404)
        reqs = [{"id": r, "title": workflow.requirement_title(r),
                 "html": md_to_html(workflow.requirement_text(r)),
                 "status": workflow.requirement_status(r)} for r in s["requirements"]]
        calls = [r for r in prompt_records() if r.get("timestamp", "") >= s["created_at"][:19]]
        return jsonify({"requirements": reqs, "calls": calls[:50],
                        "metrics": _load(REPORTS_DIR / "metrics.json", {}),
                        "verdicts": _load(REPORTS_DIR / "verdicts.json")})

    @ui.get("/pilotage")
    def dashboard():
        metrics = _load(REPORTS_DIR / "metrics.json")
        reqs = sorted(p.stem for p in REQ_DIR.glob("REQ-*.md"))
        records = prompt_records()
        return render_template(
            "dashboard.html", metrics=metrics, steps=STEPS, reqs=reqs, cfg=llm_config(),
            qase=bool(os.environ.get("QASE_API_TOKEN") and os.environ.get("QASE_PROJECT_CODE")),
            n_cases=sum(len(_load(f, {"cases": []})["cases"]) for f in CASES_DIR.glob("REQ-*.json")),
            n_tests=len(list(TESTS_DIR.glob("test_req_*.py"))), n_calls=len(records),
            flow=flow_summary(),
        )

    @ui.get("/exigences")
    def requirements():
        by_case = results_by_case()
        rows = []
        for path in sorted(REQ_DIR.glob("REQ-*.md")):
            cases = _load(CASES_DIR / f"{path.stem}.json", {"cases": []})["cases"]
            statuses = [case_status(by_case.get(c["id"], [])) for c in cases]
            rows.append({"id": path.stem, "title": requirement_title(path.stem),
                         "cases": len(cases), "passed": statuses.count("passed"),
                         "failed": statuses.count("failed"),
                         "has_test": (TESTS_DIR / f"test_{path.stem.lower().replace('-', '_')}.py").exists()})
        return render_template("requirements.html", rows=rows)

    @ui.get("/exigences/<req_id>")
    def requirement(req_id):
        if not REQ_ID.match(req_id) or not (REQ_DIR / f"{req_id}.md").exists():
            abort(404)
        by_case = results_by_case()
        cases = _load(CASES_DIR / f"{req_id}.json", {"cases": []})["cases"]
        automated = workflow.automated_case_ids()
        for case in cases:
            case["automation"] = workflow.automation_status(case["id"], automated)
            case["tests"] = by_case.get(case["id"], [])
            case["status"] = case_status(case["tests"])
        test_file = TESTS_DIR / f"test_{req_id.lower().replace('-', '_')}.py"
        return render_template(
            "requirement.html", req_id=req_id, title=requirement_title(req_id),
            body=md_to_html((REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8")),
            cases=cases, test_name=test_file.name,
            test_code=test_file.read_text(encoding="utf-8") if test_file.exists() else None,
        )

    @ui.get("/journal")
    def journal():
        return render_template("journal.html", records=prompt_records())

    @ui.get("/journal/<name>")
    def journal_entry(name):
        if not LOG_NAME.match(name):
            abort(404)
        entry = _load(LOG_DIR / name)
        if entry is None:
            abort(404)
        return render_template("journal_entry.html", name=name, e=entry)

    @ui.get("/rapport")
    def report_page():
        return render_template("report.html", exists=(REPORTS_DIR / "report.html").exists())

    @ui.get("/rapport/html")
    def report_html():
        path = REPORTS_DIR / "report.html"
        if not path.exists():
            abort(404)
        return send_file(path)

    # ----------------------------------------------- campagnes reproductibles (RUN-XXX)
    from pipeline import campaign
    running = {}

    def _launch(**kwargs):
        with sessions._LOCK:
            if running or any(sessions._BUSY.values()):
                raise RuntimeError("Une exécution est déjà en cours : attendez qu'elle se termine.")
            running["since"] = memory.now()
            running["what"] = f"rejeu de {kwargs['replay_of']}" if kwargs.get("replay_of") else "nouvelle campagne"

        pid = projects.current_id()

        def work():
            projects.set_current(pid)
            try:
                campaign.run(log=lambda _m: None, **kwargs)
            finally:
                running.clear()
        threading.Thread(target=work, daemon=True).start()

    @ui.get("/campagnes")
    def campaigns():
        return render_template("campaigns.html", runs=campaign.listing(), running=dict(running),
                               msg=request.args.get("msg"), err=request.args.get("err"))

    @ui.post("/campagnes")
    def new_campaign():
        if projects.current().get("kind") not in ("api", "web"):
            return redirect(url_for("campaigns", err="Ce projet n'a pas d'application cible : rien à exécuter."))
        try:
            _launch(label=request.form.get("label", "").strip(), demo_bug=bool(request.form.get("demo_bug")))
        except RuntimeError as exc:
            return redirect(url_for("campaigns", err=str(exc)))
        return redirect(url_for("campaigns", msg=f"Campagne {campaign.next_id()} lancée (quelques secondes)."))

    @ui.post("/campagnes/<run_id>/rejouer")
    def replay_campaign(run_id):
        if not campaign.get(run_id):
            abort(404)
        try:
            _launch(label=f"Rejeu de {run_id}", demo_bug=None, replay_of=run_id)
        except RuntimeError as exc:
            return redirect(url_for("campaigns", err=str(exc)))
        return redirect(url_for("campaigns", msg=f"Rejeu de {run_id} lancé : mêmes exigences, mêmes cas, même code de test, sans IA."))

    @ui.get("/campagnes/comparer")
    def compare_campaigns():
        a, b = request.args.get("a", ""), request.args.get("b", "")
        try:
            data = campaign.compare(a, b)
        except ValueError as exc:
            return redirect(url_for("campaigns", err=str(exc)))
        return render_template("campaign_compare.html", c=data)

    @ui.get("/campagnes/<run_id>")
    def campaign_page(run_id):
        run = campaign.get(run_id)
        if not run:
            abort(404)
        return render_template("campaign.html", r=run, runs=campaign.ids())

    @ui.get("/campagnes/<run_id>/rapport")
    def campaign_report(run_id):
        if not campaign.get(run_id):
            abort(404)
        path = campaign.EXEC_DIR / run_id / "report" / "report.html"
        if not path.exists():
            abort(404)
        return send_file(path)

    @ui.get("/campagnes/<run_id>/preuves/<name>")
    def campaign_artifact(run_id, name):
        run = campaign.get(run_id)
        if not run or name not in (run.get("artifacts") or []):
            abort(404)
        return send_file(campaign.EXEC_DIR / run_id / "artifacts" / name)

    # ----------------------------------------------- gestion des tests : export CSV Testiny
    @ui.get("/gestion-des-tests")
    def test_management():
        from pipeline import export_csv
        data, skipped = export_csv.rows()
        return render_template("export.html", rows=data, skipped=skipped,
                               qase=bool(os.environ.get("QASE_API_TOKEN") and os.environ.get("QASE_PROJECT_CODE")),
                               pending=sum(workflow.review_counts(workflow.proposal(r))["pending"]
                                           for r in workflow.requirement_ids()))

    @ui.get("/gestion-des-tests/testiny.csv")
    def testiny_csv():
        from flask import Response
        from pipeline import export_csv
        data, _ = export_csv.rows()
        body = export_csv.to_csv(data)
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "testiny_cases.csv").write_text(body, encoding="utf-8", newline="")
        return Response(body, mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=testiny_cases.csv"})

    # ----------------------------------------------- validation humaine du code de test généré
    def _review_code(req_id, action, code=None, reason="", guided=False):
        if action == "approve":
            decision, issues = workflow.approve_test(req_id, code)
            note = ""
            if not guided and publish.enabled():  # en parcours guidé, une seule publication à la fin
                note = " " + publish.push_approved([req_id])["message"]
            return (f"{req_id} : code {'approuvé tel quel' if decision == 'accepted' else 'approuvé avec vos corrections'}"
                    f", il sera exécuté à la prochaine campagne." + (f" Remarques : {' / '.join(issues)}" if issues else "")
                    + note)
        if action == "reject":
            workflow.reject_test(req_id, reason)
            return f"{req_id} : code rejeté, il ne sera pas exécuté. Le motif est retenu pour le Générateur."
        raise ValueError("Action inconnue")

    @ui.get("/api/code/<req_id>")
    def api_code(req_id):
        _check_req(req_id)
        return jsonify({"proposed": workflow.proposed_test(req_id)})

    @ui.post("/api/code/<req_id>")
    def api_code_review(req_id):
        _check_req(req_id)
        body = request.get_json(silent=True) or {}
        try:
            guided = bool(body.get("session") and (sessions.get(body["session"]) or {}).get("guided"))
            msg = _review_code(req_id, body.get("action"), body.get("code"), (body.get("reason") or "").strip(),
                               guided=guided)
            if body.get("action") == "approve" and body.get("session") and sessions.get(body["session"]):
                sessions.after_approval(body["session"], req_id)
            return jsonify({"ok": True, "message": msg})
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @ui.post("/validation/code/<req_id>")
    def code_review(req_id):
        _check_req(req_id)
        try:
            msg = _review_code(req_id, request.form.get("action"), request.form.get("code"),
                               request.form.get("reason", "").strip())
            return redirect(url_for("validation", msg=msg))
        except ValueError as exc:
            return redirect(url_for("validation", err=str(exc)))

    # ----------------------------------------------- validation humaine n°1 : cas

    @ui.get("/validation")
    def validation():
        rows = [{"id": r, "title": workflow.requirement_title(r), **workflow.requirement_status(r)}
                for r in workflow.requirement_ids()]
        return render_template("validation.html", rows=rows, stats=workflow.acceptance_stats(),
                               cfg=llm_config(), msg=request.args.get("msg"), err=request.args.get("err"),
                               code=workflow.pending_tests(), code_stats=workflow.test_review_stats())

    @ui.get("/validation/<req_id>")
    def validation_req(req_id):
        _check_req(req_id)
        prop = workflow.proposal(req_id)
        return render_template(
            "validation_req.html", req_id=req_id, title=workflow.requirement_title(req_id),
            body=md_to_html(workflow.requirement_text(req_id)), prop=prop,
            counts=workflow.review_counts(prop), validated=workflow.validated(req_id),
            status=workflow.requirement_status(req_id), cfg=llm_config(),
            msg=request.args.get("msg"), err=request.args.get("err"))

    @ui.post("/validation/<req_id>/cas/<case_id>")
    def review(req_id, case_id):
        _check_req(req_id)
        if not CASE_ID.match(case_id):
            abort(404)
        f = request.form
        edits = None
        if f.get("action") == "edit":
            edits = {k: f.get(k, "").strip() for k in ("title", "description", "type", "priority",
                                                         "preconditions", "expected_result")}
            edits["steps"] = parse_steps(f.get("steps"))
            edits["test_data"] = workflow.parse_test_data(f.get("test_data"))
        try:
            workflow.review_case(req_id, case_id, f.get("action", ""), edits=edits,
                                 reason=f.get("reason", "").strip())
        except ValueError as exc:
            return redirect(url_for("validation_req", req_id=req_id, err=str(exc)))
        return redirect(url_for("validation_req", req_id=req_id) + f"#{case_id}")

    @ui.post("/validation/<req_id>/publier")
    def publish_cases(req_id):
        _check_req(req_id)
        try:
            kept = workflow.finalize(req_id)
        except ValueError as exc:
            return redirect(url_for("validation_req", req_id=req_id, err=str(exc)))
        return redirect(url_for("validation_req", req_id=req_id,
                                msg=f"{len(kept)} cas validés publiés dans cases/{req_id}.json et "
                                    "ajoutés à la mémoire. Étape suivante : Agent Générateur."))

    @ui.post("/validation/<req_id>/lancer/<step>")
    def run_agent(req_id, step):
        _check_req(req_id)
        if step not in ("analyse", "generate"):
            abort(404)
        try:
            RUNNER.start(step, [req_id])
        except (ValueError, RuntimeError) as exc:
            return redirect(url_for("validation_req", req_id=req_id, err=str(exc)))
        return redirect(url_for("dashboard") + "#run")

    # ------------------------------------------ verdicts du Vérificateur + arbitrage
    @ui.get("/verdicts")
    def verdicts():
        data = _load(REPORTS_DIR / "verdicts.json")
        return render_template("verdicts.html", data=data, msg=request.args.get("msg"))

    @ui.post("/verdicts/arbitrer")
    def arbitrate():
        path = REPORTS_DIR / "verdicts.json"
        data = _load(path)
        f = request.form
        if not data or f.get("verdict") not in ("bug_application", "test_incorrect"):
            abort(400)
        v = next((x for x in data["verdicts"] if x["nodeid"] == f.get("nodeid")), None)
        if v is None:
            abort(404)
        lesson = f.get("lesson", "").strip()
        v.update(verdict=f["verdict"], source="humain", confidence="high",
                 justification=f.get("justification", "").strip() or "Arbitrage humain.",
                 lesson=lesson)
        data["summary"] = {k: sum(x["verdict"] == k for x in data["verdicts"])
                           for k in ("bug_application", "test_incorrect", "indetermine")}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        memory.record_decision("verdict", v["nodeid"], f["verdict"], requirement_id=v.get("requirement_id"))
        if f["verdict"] == "test_incorrect" and lesson:
            memory.record_ai_error("arbitrage_humain", lesson, v.get("failure", ""),
                                   requirement_id=v.get("requirement_id"), test=v["nodeid"])
        return redirect(url_for("verdicts", msg="Verdict enregistré. Relancez « Rapporteur » pour "
                                                "mettre à jour les brouillons."))

    # ----------------------------------------------- validation humaine n°2 : rapports
    @ui.get("/rapports")
    def reports():
        meta, texts = reporter.drafts()
        published = sorted(reporter.PUBLISHED.glob("*_2*.md"), reverse=True) if reporter.PUBLISHED.exists() else []
        return render_template(
            "reports.html", meta=meta, texts=texts, names=reporter.REPORTS,
            previews={k: md_to_html(v, keep_title=True) for k, v in texts.items()},
            published=[p.name for p in published[:20]], cfg=llm_config(),
            msg=request.args.get("msg"), err=request.args.get("err"))

    @ui.post("/rapports/<name>/approuver")
    def approve_report(name):
        if name not in reporter.REPORTS:
            abort(404)
        try:
            out = reporter.approve(name, request.form.get("text", ""))
        except ValueError as exc:
            return redirect(url_for("reports", err=str(exc)))
        return redirect(url_for("reports", msg=f"{reporter.REPORTS[name]} approuvé et publié : "
                                               f"reports/published/{out.name}"))

    @ui.post("/rapports/modifier")
    def request_report_changes():
        feedback = request.form.get("feedback", "").strip()
        if not feedback:
            return redirect(url_for("reports", err="Indiquez ce qu'il faut changer."))
        memory.record_decision("report", "brouillon", "changes_requested", reason=feedback)
        try:
            RUNNER.start("report_agents", extra=["--feedback", feedback])
        except (ValueError, RuntimeError) as exc:
            return redirect(url_for("reports", err=str(exc)))
        return redirect(url_for("dashboard") + "#run")

    @ui.get("/rapports/publies/<name>")
    def published_report(name):
        path = reporter.PUBLISHED / name
        if not PUBLISHED_NAME.match(name) or not path.exists():
            abort(404)
        return render_template("published.html", name=name,
                               body=md_to_html(path.read_text(encoding="utf-8"), keep_title=True))

    # ------------------------------------------------------------------ API JSON
    @ui.post("/api/run")
    def api_run():
        payload = request.get_json(silent=True) or {}
        reqs = [r for r in payload.get("requirements", []) if REQ_ID.match(str(r))]
        try:
            RUNNER.start(payload.get("step", ""), reqs)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        return jsonify(RUNNER.status()), 202

    @ui.post("/api/stop")
    def api_stop():
        RUNNER.stop()
        return jsonify({"stopped": True})

    @ui.get("/api/status")
    def api_status():
        return jsonify(RUNNER.status(int(request.args.get("since", 0))))

    @ui.get("/api/metrics")
    def api_metrics():
        return jsonify(_load(REPORTS_DIR / "metrics.json", {}))

    return ui
