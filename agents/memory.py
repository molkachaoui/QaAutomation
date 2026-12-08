"""Mémoire du système : fichiers JSONL versionnés dans memory/.

- validated_cases.jsonl : cas validés par un humain (base de connaissances du RAG)
- decisions.jsonl       : décisions humaines (cas acceptés / modifiés / rejetés, rapports approuvés)
- ai_errors.jsonl       : erreurs de l'IA détectées par le Vérificateur (leçons pour le Générateur)

Format texte et ajout seul : lisible, versionnable dans git, et rejouable.
"""
import json
from datetime import datetime, timezone

from pipeline import projects

MEMORY_DIR = projects.lazy("memory")  # memory/ (bibliotheque) ou projects/<id>/memory/
VALIDATED = MEMORY_DIR / "validated_cases.jsonl"
DECISIONS = MEMORY_DIR / "decisions.jsonl"
AI_ERRORS = MEMORY_DIR / "ai_errors.jsonl"
BASELINE = MEMORY_DIR / "test_baseline.json"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def append(path, record):
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    record = {"at": now(), **record}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def rewrite(path, rows):
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


# ----------------------------------------------------------------- cas validés
def remember_validated_case(requirement_id, case, source):
    """Ajoute ou remplace un cas validé (clé : identifiant du cas)."""
    rows = [r for r in read(VALIDATED) if r["case"]["id"] != case["id"]]
    rows.append({"at": now(), "requirement_id": requirement_id, "source": source, "case": case})
    rewrite(VALIDATED, rows)


def forget_requirement(requirement_id):
    rewrite(VALIDATED, [r for r in read(VALIDATED) if r["requirement_id"] != requirement_id])


def validated_cases():
    return read(VALIDATED)


# ----------------------------------------------------------------- décisions
def record_decision(kind, item, decision, reviewer="humain", **details):
    return append(DECISIONS, {"kind": kind, "item": item, "decision": decision,
                              "reviewer": reviewer, **details})


def decisions(kind=None):
    rows = read(DECISIONS)
    return [r for r in rows if kind is None or r["kind"] == kind]


# ----------------------------------------------------------------- erreurs de l'IA
def record_ai_error(category, lesson, evidence, requirement_id=None, test=None, model=None):
    """Enregistre une erreur de l'IA ; une même leçon n'est comptée qu'une fois par test."""
    rows = read(AI_ERRORS)
    for row in rows:
        if row["category"] == category and row.get("test") == test:
            return row
    return append(AI_ERRORS, {"category": category, "lesson": lesson, "evidence": evidence[:600],
                              "requirement_id": requirement_id, "test": test, "model": model})


def ai_errors():
    return read(AI_ERRORS)


def lessons(limit=8):
    """Leçons distinctes, de la plus fréquente à la moins fréquente."""
    counts = {}
    for row in ai_errors():
        counts.setdefault(row["lesson"], 0)
        counts[row["lesson"]] += 1
    return [lesson for lesson, _ in sorted(counts.items(), key=lambda kv: -kv[1])][:limit]


def baseline():
    """Empreinte des tests déjà vus réussir : {nodeid: {"hash": ..., "passed_at": ...}}."""
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def update_baseline(entries):
    data = baseline()
    # on garde la première date de réussite d'une version donnée du test (diffs git stables)
    data.update({k: v for k, v in entries.items() if data.get(k, {}).get("hash") != v["hash"]})
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    BASELINE.write_text(json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
