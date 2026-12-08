"""Tableau de bord QA (style gadgets Jira / Xray) : agrège rapports, cas, verdicts et mémoire."""

import json
from collections import Counter

from agents import memory, reporter, workflow
from pipeline.common import CASES_DIR, PROMPT_LOG, REPORTS_DIR, ROOT

from pipeline.report import HISTORY  # historique du projet courant

PRIORITIES = [("high", "Haute"), ("medium", "Moyenne"), ("low", "Basse")]
TYPES = [("positive", "Passant"), ("negative", "Non passant"), ("boundary", "Limite"), ("validation", "Validation")]


def _load(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _jsonl(path):
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def history(limit=12):
    """Dernières campagnes RUN-XXX ; à défaut l'historique simple, puis la dernière exécution connue."""
    from pipeline import campaign
    runs = list(reversed(campaign.listing()))
    if runs:
        return [{"generated_at": r.get("started_at"), "run_id": r["id"], "tests_total": r["totals"]["total"],
                 "tests_passed": r["totals"]["passed"], "tests_failed": r["totals"]["failed"],
                 "tests_error": r["totals"]["error"], "pass_rate": r["totals"]["pass_rate"],
                 "bugs": (r.get("ai_summary") or {}).get("bug_application", 0), "demo_bug": r.get("demo_bug"),
                 "replay_of": r.get("replay_of")} for r in runs[-limit:]]
    rows = _jsonl(HISTORY)
    if not rows:
        m = _load(REPORTS_DIR / "metrics.json")
        if m:
            rows = [{"generated_at": m.get("generated_at"), "tests_total": m.get("tests_total"),
                     "tests_passed": m.get("tests_passed"), "tests_failed": m.get("tests_failed"),
                     "tests_error": m.get("tests_error"), "pass_rate": m.get("pass_rate"),
                     "code_coverage": m.get("code_coverage"), "bugs": 0, "demo_bug": None}]
    return rows[-limit:]


def _campaigns():
    from pipeline import campaign
    runs = campaign.listing()
    return {"count": len(runs), "last": runs[0] if runs else None, "recent": runs[:6]}


def data(req_filter=None):
    metrics = _load(REPORTS_DIR / "metrics.json", {}) or {}
    results = _load(REPORTS_DIR / "results.json", {"tests": []}) or {"tests": []}
    verdicts = _load(REPORTS_DIR / "verdicts.json", {}) or {}
    req_ids = workflow.requirement_ids()
    if req_filter:
        req_ids = [r for r in req_ids if r == req_filter]

    tests = [t for t in results.get("tests", []) if any(c[3:9] in req_ids for c in t["cases"])]
    by_case = {}
    for t in tests:
        for c in t["cases"]:
            by_case.setdefault(c, []).append(t)

    rows, prio, types = [], Counter(), Counter()
    status_total = Counter()
    for r in req_ids:
        cases = workflow.validated(r)["cases"]
        st = workflow.requirement_status(r)
        ok = ko = none = 0
        for c in cases:
            prio[c.get("priority", "medium")] += 1
            types[c.get("type", "positive")] += 1
            ts = by_case.get(c["id"], [])
            if not ts:
                none += 1
            elif all(t["outcome"] == "passed" for t in ts):
                ok += 1
            else:
                ko += 1
        n_tests = sum(1 for t in tests if any(c[3:9] == r for c in t["cases"]))
        state = ("ko" if ko else "na" if not cases or none == len(cases) else "ok")
        rows.append({"id": r, "title": workflow.requirement_title(r), "cases": len(cases), "tests": n_tests,
                     "ok": ok, "ko": ko, "none": none, "state": state, "stage": st["stage"],
                     "pending": st["counts"]["pending"] if st["proposal"] else 0})
        status_total.update({"ok": ok, "ko": ko, "none": none})

    outcomes = Counter(t["outcome"] for t in tests)
    failed = [{"nodeid": t["nodeid"].split("::")[-1], "file": t["nodeid"].split("::")[0].split("/")[-1],
               "cases": t["cases"], "message": (t.get("message") or "").splitlines()[0][:160] if t.get("message") else ""}
              for t in tests if t["outcome"] in ("failed", "error")]
    vmap = {v.get("nodeid", "").split("::")[-1]: v.get("verdict") for v in verdicts.get("verdicts", [])}
    for f in failed:
        f["verdict"] = vmap.get(f["nodeid"])

    calls = _jsonl(PROMPT_LOG)
    by_step = Counter(c.get("step", "?") for c in calls)
    review = workflow.acceptance_stats()
    drafts, _ = reporter.drafts()
    hist = history()
    return {
        "metrics": metrics,
        "kpi": {
            "requirements": len(req_ids),
            "covered": sum(1 for x in rows if x["cases"]),
            "cases": sum(x["cases"] for x in rows),
            "tests": len(tests),
            "passed": outcomes["passed"],
            "pass_rate": round(100 * outcomes["passed"] / len(tests), 1) if tests else None,
            "bugs": (verdicts.get("summary") or {}).get("bug_application", 0),
            "pending": sum(x["pending"] for x in rows),
            "code_pending": len(workflow.pending_tests()),
        },
        "execution": [("Réussi", outcomes["passed"], "pass"), ("Échoué", outcomes["failed"], "fail"),
                      ("Erreur", outcomes["error"], "err"), ("Ignoré", outcomes["skipped"], "skip")],
        "coverage": rows,
        "status_total": status_total,
        "priority": [(lbl, prio[k]) for k, lbl in PRIORITIES],
        "types": [(lbl, types[k]) for k, lbl in TYPES if types[k]] + (
            [("Autre", sum(v for k, v in types.items() if k not in dict(TYPES)))]
            if any(k not in dict(TYPES) for k in types) else []),
        "verdicts": verdicts.get("summary") or {"bug_application": 0, "test_incorrect": 0, "indetermine": 0},
        "failed": failed,
        "history": hist,
        "review": review,
        "code_review": workflow.test_review_stats(),
        "drafts": drafts,
        "llm": {"calls": len(calls), "by_step": by_step.most_common(6),
                "tokens": sum((c.get("input_tokens") or 0) + (c.get("output_tokens") or 0) for c in calls),
                "models": sorted({c.get("model") for c in calls if c.get("model")})},
        "memory": {"cases": len(memory.validated_cases()), "errors": len(memory.ai_errors())},
        "generated_at": metrics.get("generated_at"),
        "campaigns": _campaigns(),
    }


def donut(segments, r=58, w=16, gap_deg=2.0):
    """Arcs SVG d'un anneau (centre 0,0) pour [(label, valeur, classe)]."""
    import math
    total = sum(v for _, v, _ in segments)
    out, start = [], -90.0
    live = [s for s in segments if s[1]]
    for label, value, cls in segments:
        if not value or not total:
            continue
        sweep = 360.0 * value / total
        g = gap_deg if len(live) > 1 else 0
        a0, a1 = math.radians(start + g / 2), math.radians(start + sweep - g / 2)
        if len(live) == 1:
            a1 = math.radians(start + 359.99)
        ro, ri = r, r - w
        large = 1 if (a1 - a0) > math.pi else 0
        p = lambda rad, a: f"{rad * math.cos(a):.2f},{rad * math.sin(a):.2f}"
        d = (f"M{p(ro, a0)} A{ro},{ro} 0 {large} 1 {p(ro, a1)} L{p(ri, a1)} "
             f"A{ri},{ri} 0 {large} 0 {p(ri, a0)} Z")
        out.append({"d": d, "label": label, "value": value, "cls": cls,
                    "pct": round(100 * value / total, 1)})
        start += sweep
    return out


def line(history, width=520, height=170, pad=(34, 12, 26, 12)):
    """Points de la courbe « taux de réussite » (axe 0-100 %)."""
    left, top, bottom, right = pad
    n = len(history)
    pw, ph = width - left - right, height - top - bottom
    pts = []
    for i, h in enumerate(history):
        x = left + (pw * i / (n - 1) if n > 1 else pw / 2)
        rate = h.get("pass_rate") or 0
        y = top + ph * (1 - rate / 100)
        pts.append({"x": round(x, 1), "y": round(y, 1), "rate": rate, "bug": bool(h.get("bugs")),
                    "demo": h.get("demo_bug"), "date": (h.get("generated_at") or "")[:16].replace("T", " "),
                    "short": h["run_id"][4:] if h.get("run_id") else (h.get("generated_at") or "")[5:10],
                    "run": h.get("run_id"), "replay_of": h.get("replay_of"), "total": h.get("tests_total"),
                    "failed": (h.get("tests_failed") or 0) + (h.get("tests_error") or 0)})
    grid = [{"y": round(top + ph * (1 - v / 100), 1), "v": v} for v in (0, 50, 100)]
    return {"w": width, "h": height, "pts": pts, "grid": grid, "left": left, "right": width - right,
            "base": top + ph, "path": " ".join(("M" if i == 0 else "L") + f"{p['x']},{p['y']}"
                                               for i, p in enumerate(pts))}
