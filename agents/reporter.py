"""Agent Rapporteur : deux rapports pour deux publics, soumis à validation humaine n°2.

- rapport_developpeurs.md : bugs de l'application confirmés, reproduction, priorités
- synthese_qa.md          : qualité globale, couverture des exigences, fiabilité de l'IA

Les sections chiffrées sont calculées par le code (aucun chiffre inventé) ; le LLM ne rédige
que les paragraphes de synthèse et les recommandations. Sans clé, un texte par défaut est produit.
"""
import json
import shutil
from datetime import datetime

from pipeline import llm
from pipeline.common import REPORTS_DIR

from . import memory, workflow
from .base import Agent

DRAFTS = REPORTS_DIR / "drafts"
PUBLISHED = REPORTS_DIR / "published"
REPORTS = {"rapport_developpeurs": "Rapport pour les développeurs",
           "synthese_qa": "Synthèse QA (équipe qualité / encadrant)"}


def _load(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _pct(v):
    return "n/d" if v is None else f"{v} %"


def collect_run():
    metrics = _load(REPORTS_DIR / "metrics.json", {})
    verdicts = _load(REPORTS_DIR / "verdicts.json", {"verdicts": [], "summary": {}})
    gen = _load(REPORTS_DIR / "generator_stats.json", {})
    return {
        "metrics": {k: metrics.get(k) for k in (
            "tests_total", "tests_passed", "tests_failed", "pass_rate", "executable_rate",
            "code_coverage", "branch_coverage", "mutation_score", "requirement_coverage",
            "requirements", "cases", "commit")},
        "verdicts": verdicts.get("summary", {}),
        "bugs": [v for v in verdicts["verdicts"] if v["verdict"] == "bug_application"],
        "wrong_tests": [v for v in verdicts["verdicts"] if v["verdict"] == "test_incorrect"],
        "undetermined": [v for v in verdicts["verdicts"] if v["verdict"] == "indetermine"],
        "review": workflow.acceptance_stats(),
        "generator": {r: {"iterations": s["iterations"], "clean": s["clean"]} for r, s in gen.items()},
    }


def default_texts(run):
    m, n_bugs = run["metrics"], len(run["bugs"])
    dev = (f"{n_bugs} bug(s) de l'application confirmé(s) par le Vérificateur sur "
           f"{m.get('tests_total') or 0} tests exécutés." if n_bugs else
           "Aucun bug de l'application n'a été confirmé lors de cette exécution.")
    qa = (f"Taux de réussite {_pct(m.get('pass_rate'))}, couverture de code "
          f"{_pct(m.get('code_coverage'))}, score de mutation {_pct(m.get('mutation_score'))}. "
          f"{len(run['wrong_tests'])} test(s) généré(s) par l'IA jugé(s) incorrect(s) et "
          f"{len(run['undetermined'])} échec(s) à arbitrer par un humain.")
    recos = []
    if n_bugs:
        recos.append("Corriger les bugs confirmés, en commençant par les exigences de priorité haute.")
    if run["wrong_tests"]:
        recos.append("Régénérer les tests incorrects : les leçons ont été ajoutées à la mémoire.")
    if run["undetermined"]:
        recos.append("Arbitrer les échecs indéterminés avant diffusion.")
    return {"dev_summary": dev, "qa_summary": qa,
            "recommendations": recos or ["Aucune action bloquante."]}


def render_dev(run, texts, model):
    lines = ["# Rapport pour les développeurs", "",
             f"_Brouillon de l'Agent Rapporteur ({model}), {datetime.now():%d/%m/%Y %H:%M}. "
             "À valider par un humain avant diffusion._", "", "## Synthèse", "", texts["dev_summary"], ""]
    lines += ["## Bugs de l'application confirmés", ""]
    if not run["bugs"]:
        lines.append("Aucun.")
    for i, b in enumerate(run["bugs"], 1):
        lines += [f"### Bug {i} — {b['requirement_id']} / {b['case']}", "",
                  f"- **Test** : `{b['nodeid']}`",
                  f"- **Confiance du Vérificateur** : {b['confidence']} ({b['source']})",
                  f"- **Analyse** : {b['justification']}"]
        if b.get("reproduction"):
            lines.append(f"- **Reproduction** : {b['reproduction']}")
        lines += ["", "```", b["failure"][-600:].strip(), "```", ""]
    if run["undetermined"]:
        lines += ["", "## Échecs à arbitrer", ""]
        lines += [f"- `{v['nodeid'].split('::')[-1]}` ({v['case']}) : {v['justification']}"
                  for v in run["undetermined"]]
    lines += ["", "## Recommandations", ""] + [f"{i}. {r}" for i, r in enumerate(texts["recommendations"], 1)]
    return "\n".join(lines) + "\n"


def render_qa(run, texts, model):
    m, r, v = run["metrics"], run["review"], run["verdicts"]
    rows = [("Taux de réussite", _pct(m.get("pass_rate"))),
            ("Tests générés exécutables", _pct(m.get("executable_rate"))),
            ("Couverture de code (lignes / branches)",
             f"{_pct(m.get('code_coverage'))} / {_pct(m.get('branch_coverage'))}"),
            ("Score de mutation", _pct(m.get("mutation_score"))),
            ("Exigences entièrement validées", _pct(m.get("requirement_coverage"))),
            ("Cas proposés par l'IA acceptés sans modification",
             f"{_pct(r['acceptance_rate'])} ({r['accepted']} acceptés, {r['modified']} modifiés, "
             f"{r['rejected']} rejetés sur {r['reviewed']})")]
    lines = ["# Synthèse QA", "",
             f"_Brouillon de l'Agent Rapporteur ({model}), {datetime.now():%d/%m/%Y %H:%M}. "
             "À valider par un humain avant diffusion._", "", "## Synthèse", "", texts["qa_summary"], "",
             "## Indicateurs", "", "| Indicateur | Valeur |", "|---|---|"]
    lines += [f"| {k} | {val} |" for k, val in rows]
    lines += ["", "## Analyse des échecs par le Vérificateur", "",
              f"- Bugs de l'application : {v.get('bug_application', 0)}",
              f"- Tests incorrects générés par l'IA : {v.get('test_incorrect', 0)}",
              f"- Indéterminés (décision humaine) : {v.get('indetermine', 0)}"]
    if run["wrong_tests"]:
        lines += ["", "### Erreurs de l'IA relevées (ajoutées à la mémoire)", ""]
        lessons = {}
        for w in run["wrong_tests"]:
            lessons.setdefault(w.get("lesson") or w["justification"], []).append(w["nodeid"].split("::")[-1])
        lines += [f"- {lesson} ({len(t)} test(s))" for lesson, t in lessons.items()]
    if run["generator"]:
        it = [g["iterations"] for g in run["generator"].values()]
        lines += ["", "## Agent Générateur", "",
                  f"- Fichiers générés : {len(it)} ; itérations d'auto-correction en moyenne : "
                  f"{sum(it) / len(it):.1f} ; fichiers sans problème résiduel : "
                  f"{sum(g['clean'] for g in run['generator'].values())}/{len(it)}"]
    lines += ["", "## Recommandations", ""] + [f"{i}. {x}" for i, x in enumerate(texts["recommendations"], 1)]
    return "\n".join(lines) + "\n"


class Reporter(Agent):
    name = "reporter"
    template = "reporter.v1"

    def run(self, feedback=""):
        run = collect_run()
        texts, model = default_texts(run), "texte par défaut, sans LLM"
        if self.available():
            def validate(d):
                if not d.get("dev_summary") or not d.get("qa_summary"):
                    raise ValueError("champs dev_summary / qa_summary manquants")
                d["recommendations"] = [str(x) for x in d.get("recommendations") or []][:6]
                return d
            slim = {**run, "bugs": [{k: b[k] for k in ("requirement_id", "case", "justification")}
                                    for b in run["bugs"]],
                    "wrong_tests": [{k: w[k] for k in ("requirement_id", "lesson")} for w in run["wrong_tests"]],
                    "undetermined": len(run["undetermined"])}
            try:
                texts = self.ask_json("rapport", validate, retries=1,
                                      run_json=json.dumps(slim, ensure_ascii=False, indent=2)[:12000],
                                      feedback=feedback or "Aucune consigne particulière.")
                model = llm.current_model()
            except RuntimeError as exc:
                print(f"  ! Rapporteur : {exc} ; texte par défaut utilisé")
        DRAFTS.mkdir(parents=True, exist_ok=True)
        (DRAFTS / "rapport_developpeurs.md").write_text(render_dev(run, texts, model), encoding="utf-8")
        (DRAFTS / "synthese_qa.md").write_text(render_qa(run, texts, model), encoding="utf-8")
        meta = {"status": "brouillon", "generated_at": memory.now(), "model": model,
                "feedback": feedback, "commit": run["metrics"].get("commit"),
                "reports": {k: {"status": "brouillon"} for k in REPORTS}}
        (DRAFTS / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return meta


def drafts():
    meta = _load(DRAFTS / "meta.json")
    if not meta:
        return None, {}
    texts = {k: (DRAFTS / f"{k}.md").read_text(encoding="utf-8")
             for k in REPORTS if (DRAFTS / f"{k}.md").exists()}
    return meta, texts


def approve(name, text, reviewer="humain"):
    """Validation humaine n°2 : publie le rapport (éventuellement modifié par le relecteur)."""
    if name not in REPORTS:
        raise ValueError("Rapport inconnu")
    meta, texts = drafts()
    if not meta:
        raise ValueError("Aucun brouillon")
    modified = text.replace("\r\n", "\n").strip() != texts.get(name, "").strip()
    final = text.replace("\r\n", "\n").replace("À valider par un humain avant diffusion.",
                                               f"Validé par {reviewer} le {datetime.now():%d/%m/%Y %H:%M}.")
    PUBLISHED.mkdir(parents=True, exist_ok=True)
    out = PUBLISHED / f"{name}_{datetime.now():%Y%m%d-%H%M%S}.md"
    out.write_text(final, encoding="utf-8")
    shutil.copyfile(out, PUBLISHED / f"{name}_dernier.md")
    meta["reports"][name] = {"status": "approuvé", "modified": modified, "file": out.name,
                             "at": memory.now()}
    (DRAFTS / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    memory.record_decision("report", name, "approved", reviewer=reviewer, modified=modified,
                           file=out.name, model=meta.get("model"))
    return out


def request_changes(feedback, reviewer="humain"):
    memory.record_decision("report", "brouillon", "changes_requested", reviewer=reviewer,
                           reason=feedback)
    return Reporter().run(feedback=feedback)
