"""Étape 6 : agrège les résultats et produit reports/report.html + reports/metrics.json.

Entrées (toutes facultatives sauf results.json) :
- reports/results.json          (écrit par tests/conftest.py)
- reports/coverage.json         (pytest --cov-report=json:reports/coverage.json)
- .mutmut-cache                 (base SQLite de mutmut 2)
- reports/generation_stats.json (python -m pipeline.generate_tests --check)
- reports/verdicts.json         (Agent Vérificateur : bugs de l'application / tests incorrects)
- reports/generator_stats.json  (Agent Générateur : itérations d'auto-correction)
- memory/decisions.jsonl        (validation humaine n°1 : taux de cas acceptés sans modification)
- cases/*.json, requirements/*.md, prompts/prompt_log.jsonl
"""
import html
import json
import os
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime

from . import llm
from . import projects
from .common import CASES_DIR, PROMPT_LOG, REPORTS_DIR, REQ_DIR, ROOT, load_dotenv


def _load(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def pct(num, den):
    return round(100.0 * num / den, 1) if den else None


def mutation_stats():
    cache = ROOT / ".mutmut-cache"
    if not cache.exists():
        return None
    conn = sqlite3.connect(cache)
    try:
        rows = conn.execute("SELECT status, COUNT(*) FROM Mutant GROUP BY status").fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    counts = dict(rows)
    killed = counts.get("ok_killed", 0)
    survived = counts.get("bad_survived", 0)
    timeout = counts.get("bad_timeout", 0)
    suspicious = counts.get("ok_suspicious", 0)
    total = killed + survived + timeout + suspicious
    # un timeout signifie que le mutant a été détecté (boucle/plantage) : compté comme tué
    return {"killed": killed, "survived": survived, "timeout": timeout,
            "suspicious": suspicious, "untested": counts.get("untested", 0),
            "total": total, "score": pct(killed + timeout + suspicious, total)}


def prompt_stats():
    if not PROMPT_LOG.exists():
        return {"calls": 0, "input_tokens": 0, "output_tokens": 0, "by_step": {}, "models": [],
                "providers": []}
    records = [json.loads(l) for l in PROMPT_LOG.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_step = defaultdict(int)
    for r in records:
        by_step[r["step"]] += 1
    return {
        "calls": len(records),
        "input_tokens": sum(r.get("input_tokens") or 0 for r in records),
        "output_tokens": sum(r.get("output_tokens") or 0 for r in records),
        "by_step": dict(by_step),
        "models": sorted({r.get("model", "?") for r in records}),
        "providers": sorted({r.get("provider", "?") for r in records}),
    }


def agent_stats():
    """Indicateurs de l'architecture multi-agents (facultatifs : absents avant le premier passage)."""
    from agents import memory, workflow  # import local : pipeline/ reste utilisable seul
    verdicts = _load(REPORTS_DIR / "verdicts.json", {})
    gen = _load(REPORTS_DIR / "generator_stats.json", {})
    iterations = [g["iterations"] for g in gen.values()]
    return {
        "review": workflow.acceptance_stats(),
        "verifier": verdicts.get("summary"),
        "generator": ({"files": len(iterations), "mean_iterations": round(sum(iterations) / len(iterations), 2),
                       "clean_files": sum(g["clean"] for g in gen.values())} if iterations else None),
        "memory": {"validated_cases": len(memory.validated_cases()), "ai_errors": len(memory.ai_errors()),
                   "decisions": len(memory.decisions())},
    }


def _llm_config():
    """Fournisseur/modèle configurés (couche d'abstraction pipeline/llm.py)."""
    try:
        p = llm.provider()
    except llm.LLMError as exc:
        return str(exc)
    return f"{p.name} / {os.environ.get('LLM_MODEL') or p.default_model}"


def git_commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return os.environ.get("GITHUB_SHA", "n/a")[:7]


def build():
    load_dotenv()
    results = _load(REPORTS_DIR / "results.json")
    if results is None:
        sys.exit("reports/results.json introuvable : lancez d'abord les tests (make test).")
    tests = results["tests"]
    coverage = _load(REPORTS_DIR / "coverage.json")
    gen = _load(REPORTS_DIR / "generation_stats.json", {})
    mutation = mutation_stats() if projects.current_id() == projects.DEFAULT else None  # mutmut : API seulement

    outcomes = defaultdict(int)
    for t in tests:
        outcomes[t["outcome"]] += 1
    executed = len(tests) - outcomes["error"]

    # Traçabilité exigence -> cas -> tests
    case_status = defaultdict(list)
    for t in tests:
        for cid in t["cases"]:
            case_status[cid].append(t["outcome"])
    requirements = []
    all_cases = 0
    for case_file in sorted(CASES_DIR.glob("REQ-*.json")):
        req_id = case_file.stem
        title = (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8").splitlines()[0].lstrip("# ")
        title = title.split(" — ", 1)[-1]
        cases = []
        for case in _load(case_file)["cases"]:
            statuses = case_status.get(case["id"], [])
            if not statuses:
                status = "non automatisé"
            elif all(s == "passed" for s in statuses):
                status = "passed"
            else:
                status = "failed"
            cases.append({"id": case["id"], "title": case["title"], "type": case["type"],
                          "status": status, "tests": len(statuses)})
        all_cases += len(cases)
        passed = sum(c["status"] == "passed" for c in cases)
        requirements.append({"id": req_id, "title": title, "cases": cases,
                             "passed": passed, "covered": passed == len(cases)})

    agents = agent_stats()
    web_auto = ({c for c, scripts in projects.mapping()["cases"].items() if scripts}
                if projects.is_web() else None)  # projet web : cas reliés à un script par l'association validée
    metrics = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "commit": git_commit(),
        "target": results.get("target"),
        "tests_total": len(tests),
        "tests_passed": outcomes["passed"],
        "tests_failed": outcomes["failed"],
        "tests_error": outcomes["error"],
        "tests_skipped": outcomes["skipped"],
        "pass_rate": pct(outcomes["passed"], executed),
        "executable_rate": pct(gen.get("collected_tests", 0), gen.get("declared_tests", 0)),
        "compilable_files": f"{gen.get('compilable_files', 0)}/{len(gen.get('files', []))}",
        "case_automation_rate": (pct(sum(c["id"] in web_auto for r in requirements for c in r["cases"]), all_cases)
                                 if web_auto is not None else
                                 pct(gen.get("automated_cases", 0), gen.get("total_cases", all_cases))),
        "requirement_coverage": pct(sum(r["covered"] for r in requirements), len(requirements)),
        "code_coverage": round(coverage["totals"]["percent_covered"], 1) if coverage else None,
        "branch_coverage": (pct(coverage["totals"].get("covered_branches", 0),
                                coverage["totals"].get("num_branches", 0))
                            if coverage and coverage["totals"].get("num_branches") else None),
        "mutation": mutation,
        "mutation_score": mutation["score"] if mutation else None,
        "requirements": len(requirements),
        "cases": all_cases,
        "llm": prompt_stats(),
        "llm_config": _llm_config(),
        "acceptance_rate": agents["review"]["acceptance_rate"],
        **agents,
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    (REPORTS_DIR / "report.html").write_text(render_html(metrics, requirements, tests),
                                             encoding="utf-8")
    (REPORTS_DIR / "summary.md").write_text(render_markdown(metrics), encoding="utf-8")
    record_run(metrics)
    print(render_markdown(metrics))
    return metrics


HISTORY = projects.lazy("memory") / "run_history.jsonl"


def record_run(metrics):
    """Ajoute l'exécution à l'historique (courbe de tendance du tableau de bord)."""
    row = {k: metrics.get(k) for k in ("generated_at", "commit", "target", "tests_total", "tests_passed",
                                       "tests_failed", "tests_error", "pass_rate", "code_coverage",
                                       "requirement_coverage", "mutation_score")}
    row["demo_bug"] = os.environ.get("QA_DEMO_BUG") or None
    row["run_id"] = os.environ.get("QA_RUN_ID") or None
    row["bugs"] = (metrics.get("verifier") or {}).get("bug_application", 0)
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _fmt(value, suffix=" %"):
    return "n/d" if value is None else f"{value}{suffix}"


def render_markdown(m):
    rows = [
        ("Taux de réussite (pass rate)", _fmt(m["pass_rate"])),
        ("Tests générés exécutables", _fmt(m["executable_rate"])),
        ("Couverture de code (lignes)", _fmt(m["code_coverage"])),
        ("Couverture de branches", _fmt(m["branch_coverage"])),
        ("Score de mutation", _fmt(m["mutation_score"])),
        ("Exigences entièrement validées", _fmt(m["requirement_coverage"])),
        ("Cas de test automatisés", _fmt(m["case_automation_rate"])),
        ("Cas proposés par l'IA acceptés sans modification", _fmt(m["acceptance_rate"])),
    ]
    if m.get("verifier"):
        v = m["verifier"]
        rows.append(("Échecs : bugs de l'application / tests IA incorrects / indéterminés",
                     f"{v['bug_application']} / {v['test_incorrect']} / {v['indetermine']}"))
    lines = ["## Rapport du pipeline QA", "",
             f"Commit `{m['commit']}` · cible `{m['target']}` · "
             f"{m['tests_passed']}/{m['tests_total']} tests réussis", "",
             "| Métrique | Valeur |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in rows]
    return "\n".join(lines) + "\n"


def _tone(value, good=80, warn=60):
    if value is None:
        return "muted"
    return "good" if value >= good else "warn" if value >= warn else "bad"


def render_html(m, requirements, tests):
    esc = html.escape
    tiles = [
        ("Taux de réussite", m["pass_rate"], f"{m['tests_passed']} / {m['tests_total']} tests"),
        ("Tests exécutables", m["executable_rate"], f"fichiers compilables {m['compilable_files']}"),
        ("Couverture de code", m["code_coverage"], f"lignes de {projects.current().get('cov', 'app')}/ exécutées"),
        ("Score de mutation", m["mutation_score"],
         (f"{m['mutation']['killed'] + m['mutation']['timeout']} / {m['mutation']['total']} mutants tués"
          if m["mutation"] else "mutmut non exécuté")),
        ("Exigences validées", m["requirement_coverage"], f"{m['requirements']} exigences, {m['cases']} cas"),
        ("Cas IA acceptés sans modification", m["acceptance_rate"],
         f"{m['review']['accepted']} acceptés, {m['review']['modified']} modifiés, "
         f"{m['review']['rejected']} rejetés" if m["review"]["reviewed"] else "aucune revue humaine encore"),
    ]
    tiles_html = "".join(
        f'<div class="tile {_tone(v)}"><div class="label">{esc(t)}</div>'
        f'<div class="value">{_fmt(v)}</div><div class="sub">{esc(s)}</div>'
        f'<div class="bar"><span style="width:{v or 0}%"></span></div></div>'
        for t, v, s in tiles)

    req_rows = []
    for r in requirements:
        badge = "good" if r["covered"] else "bad"
        cases = "".join(
            f'<tr class="case"><td>{esc(c["id"])}</td><td>{esc(c["title"])}</td>'
            f'<td>{esc(c["type"])}</td><td><span class="pill {"good" if c["status"] == "passed" else "bad" if c["status"] == "failed" else "muted"}">{esc(c["status"])}</span></td></tr>'
            for c in r["cases"])
        req_rows.append(
            f'<details{" open" if not r["covered"] else ""}><summary><span class="pill {badge}">'
            f'{r["passed"]}/{len(r["cases"])}</span> <b>{esc(r["id"])}</b> {esc(r["title"])}</summary>'
            f'<table><thead><tr><th>Cas</th><th>Titre</th><th>Type</th><th>Statut</th></tr></thead>'
            f'<tbody>{cases}</tbody></table></details>')

    failures = [t for t in tests if t["outcome"] in ("failed", "error")]
    fail_html = ("<p class='muted-text'>Aucun échec.</p>" if not failures else "".join(
        f'<div class="failure"><b>{esc(t["nodeid"])}</b> ({esc(", ".join(t["cases"]))})'
        f'<pre>{esc(t["message"])}</pre></div>' for t in failures))

    llm = m["llm"]
    mut = m["mutation"] or {}
    ver = m.get("verifier") or {}
    gen = m.get("generator") or {}
    mem = m["memory"]
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rapport pipeline QA</title>
<style>
:root{{color-scheme:light;--bg:#ffffff;--card:#ffffff;--fg:#1d1d1b;--muted:#6b6b66;--line:#e4e4df;
--good:#1f7a4d;--warn:#b7791f;--bad:#c0392b;--accent:#2f5d8a}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px 48px}}
h1{{margin:0 0 4px;font-size:1.6rem}}h2{{margin:32px 0 12px;font-size:1.15rem}}
.meta{{color:var(--muted);font-size:.9rem}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin-top:20px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;box-shadow:0 1px 2px rgba(0,0,0,.04)}}
.tile .label{{color:var(--muted);font-size:.85rem}}.tile .value{{font-size:1.9rem;font-weight:650;
font-variant-numeric:tabular-nums}}.tile .sub{{color:var(--muted);font-size:.8rem}}
.bar{{height:6px;background:var(--line);border-radius:3px;margin-top:10px;overflow:hidden}}
.bar span{{display:block;height:100%;background:var(--accent)}}
.good .value{{color:var(--good)}}.warn .value{{color:var(--warn)}}.bad .value{{color:var(--bad)}}
.good .bar span{{background:var(--good)}}.warn .bar span{{background:var(--warn)}}.bad .bar span{{background:var(--bad)}}
details{{background:var(--card);border:1px solid var(--line);border-radius:8px;margin:8px 0;padding:10px 14px}}
summary{{cursor:pointer}}table{{width:100%;border-collapse:collapse;margin-top:10px;font-size:.9rem}}
th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{color:var(--muted);font-weight:500}}
.pill{{display:inline-block;padding:1px 8px;border-radius:999px;font-size:.8rem;border:1px solid currentColor}}
.pill.good{{color:var(--good)}}.pill.bad{{color:var(--bad)}}.pill.muted{{color:var(--muted)}}
.failure{{background:var(--card);border-left:3px solid var(--bad);padding:8px 12px;margin:8px 0}}
pre{{white-space:pre-wrap;font-size:.8rem;color:var(--muted)}}.muted-text{{color:var(--muted)}}
.grid2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
.card table td:last-child{{text-align:right;font-variant-numeric:tabular-nums}}
</style></head><body><main>
<h1>Rapport du pipeline QA piloté par IA</h1>
<div class="meta">API Bibliothèque · commit <code>{esc(m['commit'])}</code> · cible
<code>{esc(str(m['target']))}</code> · LLM <code>{esc(m['llm_config'])}</code> ·
généré le {esc(m['generated_at'])}</div>
<div class="tiles">{tiles_html}</div>

<h2>Traçabilité exigences → cas de test → résultats</h2>
{''.join(req_rows)}

<h2>Échecs</h2>
{fail_html}

<h2>Détails</h2>
<div class="grid2">
<div class="card"><b>Exécution</b><table>
<tr><td>Tests réussis</td><td>{m['tests_passed']}</td></tr>
<tr><td>Tests en échec</td><td>{m['tests_failed']}</td></tr>
<tr><td>Erreurs (setup)</td><td>{m['tests_error']}</td></tr>
<tr><td>Cas automatisés</td><td>{_fmt(m['case_automation_rate'])}</td></tr>
<tr><td>Couverture de branches</td><td>{_fmt(m['branch_coverage'])}</td></tr></table></div>
<div class="card"><b>Mutation (mutmut)</b><table>
<tr><td>Tués</td><td>{mut.get('killed', 'n/d')}</td></tr>
<tr><td>Timeout (détectés)</td><td>{mut.get('timeout', 'n/d')}</td></tr>
<tr><td>Survivants</td><td>{mut.get('survived', 'n/d')}</td></tr>
<tr><td>Total</td><td>{mut.get('total', 'n/d')}</td></tr></table></div>
<div class="card"><b>Appels LLM journalisés</b><table>
<tr><td>Appels</td><td>{llm['calls']}</td></tr>
<tr><td>Tokens entrée / sortie</td><td>{llm['input_tokens']} / {llm['output_tokens']}</td></tr>
<tr><td>Fournisseur</td><td>{esc(', '.join(llm['providers']) or 'n/d')}</td></tr>
<tr><td>Modèles</td><td>{esc(', '.join(llm['models']) or 'n/d')}</td></tr></table></div>
<div class="card"><b>Agent Vérificateur (échecs)</b><table>
<tr><td>Bugs de l'application</td><td>{ver.get('bug_application', 'n/d')}</td></tr>
<tr><td>Tests incorrects (erreur de l'IA)</td><td>{ver.get('test_incorrect', 'n/d')}</td></tr>
<tr><td>Indéterminés (décision humaine)</td><td>{ver.get('indetermine', 'n/d')}</td></tr></table></div>
<div class="card"><b>Agent Générateur et mémoire</b><table>
<tr><td>Itérations d'auto-correction (moyenne)</td><td>{gen.get('mean_iterations', 'n/d')}</td></tr>
<tr><td>Fichiers sans problème résiduel</td><td>{f"{gen['clean_files']}/{gen['files']}" if gen else 'n/d'}</td></tr>
<tr><td>Cas validés en mémoire (RAG)</td><td>{mem['validated_cases']}</td></tr>
<tr><td>Erreurs de l'IA mémorisées</td><td>{mem['ai_errors']}</td></tr></table></div>
</div>
</main></body></html>
"""


if __name__ == "__main__":
    build()
