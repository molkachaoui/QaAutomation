"""État du flux de travail et validation humaine n°1 (cas de test).

    cases/proposed/REQ-XX.json   propositions de l'Analyste, chaque cas avec un statut de revue
    cases/REQ-XX.json            cas VALIDÉS uniquement (ce qui part vers Qase et le Générateur)
    tests_proposed/test_req_xx.py  code de test écrit par le Générateur, EN ATTENTE de validation
    tests/generated/test_req_xx.py code de test APPROUVÉ par un humain : seul code exécuté

Statuts d'un cas proposé : pending -> accepted | modified | rejected.
"""
import json

from pipeline import projects
from pipeline.common import CASES_DIR, REQ_DIR, TESTS_DIR

from . import memory

PROPOSED_DIR = CASES_DIR / "proposed"
PROPOSED_TESTS_DIR = projects.lazy("tests_proposed")
REVIEW_STATES = ("pending", "accepted", "modified", "rejected")
EDITABLE = ("title", "description", "type", "priority", "preconditions", "test_data", "expected_result", "steps")
CASE_TYPES = ("positive", "negative", "boundary", "validation")


def parse_test_data(text):
    """Une donnée par ligne : « clé : valeur »."""
    data = {}
    for line in (text or "").splitlines():
        if line.strip():
            key, sep, value = line.partition(":")
            data[key.strip() if sep else f"donnée {len(data) + 1}"] = (value if sep else key).strip()
    return data


def test_data_text(data):
    return "\n".join(f"{k} : {v}" for k, v in (data or {}).items())


def automated_case_ids():
    """Cas reliés à au moins un test APPROUVÉ (marqueur @pytest.mark.case dans tests/generated)
    ou, pour un projet web, à au moins un script dans l'association validée (mapping.json)."""
    import re
    if projects.is_web():
        return {c for c, s in projects.mapping()["cases"].items() if s}
    ids = set()
    for path in TESTS_DIR.glob("test_req_*.py"):
        ids.update(re.findall(r'mark\.case\(\s*["\']([^"\']+)["\']', path.read_text(encoding="utf-8")))
    return ids


def automation_status(case_id, automated=None):
    return "Automatisé" if case_id in (automated if automated is not None else automated_case_ids()) else "Non automatisé"


def _read(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def requirement_ids():
    return sorted(p.stem for p in REQ_DIR.glob("REQ-*.md"))


def requirement_text(req_id):
    return (REQ_DIR / f"{req_id}.md").read_text(encoding="utf-8")


def requirement_title(req_id):
    return requirement_text(req_id).splitlines()[0].lstrip("# ").split(" — ", 1)[-1]


def proposal(req_id):
    return _read(PROPOSED_DIR / f"{req_id}.json")


def save_proposal(req_id, data):
    _write(PROPOSED_DIR / f"{req_id}.json", data)


def validated(req_id):
    return _read(CASES_DIR / f"{req_id}.json", {"requirement_id": req_id, "cases": []})


def test_file(req_id):
    return TESTS_DIR / f"test_{req_id.lower().replace('-', '_')}.py"


def has_tests(req_id):
    if projects.is_web():
        return req_id in projects.mapping()["requirements"]
    return test_file(req_id).exists()


def tests_up_to_date(req_id):
    """Vrai si le fichier de test a été généré à partir de la version courante des cas validés."""
    if projects.is_web():
        entry = projects.mapping()["requirements"].get(req_id)
        return bool(entry) and entry.get("validated_at") == validated(req_id).get("validated_at")
    path = test_file(req_id)
    if not path.exists():
        return False
    stamp = validated(req_id).get("validated_at")
    return stamp is None or f"cases_validated_at: {stamp}" in path.read_text(encoding="utf-8")


def review_counts(data):
    counts = dict.fromkeys(REVIEW_STATES, 0)
    for case in (data or {}).get("cases", []):
        counts[case.get("review", {}).get("status", "pending")] += 1
    return counts


def new_proposal(req_id, cases, agent, model, rag_ids):
    for case in cases:
        case["review"] = {"status": "pending"}
    data = {"requirement_id": req_id, "agent": agent, "model": model,
            "generated_at": memory.now(), "rag_examples": rag_ids, "cases": cases}
    save_proposal(req_id, data)
    return data


def _clean(case):
    return {k: v for k, v in case.items() if k not in ("review",)}


def review_case(req_id, case_id, action, edits=None, reason="", reviewer="humain"):
    """Applique une décision humaine sur un cas proposé et la journalise dans la mémoire."""
    data = proposal(req_id)
    if not data:
        raise ValueError(f"Aucune proposition pour {req_id}")
    case = next((c for c in data["cases"] if c["id"] == case_id), None)
    if case is None:
        raise ValueError(f"Cas inconnu : {case_id}")
    if action not in ("accept", "edit", "reject", "reset"):
        raise ValueError(f"Action inconnue : {action}")
    if action == "reset":
        original = case.get("review", {}).get("original")
        if original:
            case.update(original)
        case["review"] = {"status": "pending"}
        save_proposal(req_id, data)
        return case
    if action == "edit":
        edits = {k: v for k, v in (edits or {}).items() if k in EDITABLE}
        changed = {k: v for k, v in edits.items() if case.get(k) != v}
        if changed:
            original = case.get("review", {}).get("original") or {k: case.get(k) for k in EDITABLE}
            case.update(changed)
            case["review"] = {"status": "modified", "original": original,
                              "changed_fields": sorted(changed), "at": memory.now()}
        else:
            action = "accept"
    if action == "accept":
        case["review"] = {"status": "accepted", "at": memory.now()}
    if action == "reject":
        case["review"] = {"status": "rejected", "reason": reason or "non précisé", "at": memory.now()}
    status = case["review"]["status"]
    memory.record_decision("case", case_id, status, reviewer=reviewer, requirement_id=req_id,
                           reason=reason or None,
                           changed_fields=case["review"].get("changed_fields"),
                           model=data.get("model"))
    save_proposal(req_id, data)
    return case


def finalize(req_id, reviewer="humain"):
    """Publie les cas acceptés/modifiés comme cas validés ; refuse s'il reste des cas en attente."""
    data = proposal(req_id)
    if not data:
        raise ValueError(f"Aucune proposition pour {req_id}")
    counts = review_counts(data)
    if counts["pending"]:
        raise ValueError(f"{counts['pending']} cas encore en attente de décision")
    kept = [_clean(c) for c in data["cases"] if c["review"]["status"] in ("accepted", "modified")]
    if not kept:
        raise ValueError("Aucun cas accepté : au moins un cas est nécessaire")
    # renumérotation continue après les rejets, pour des identifiants stables et lisibles
    for i, case in enumerate(kept, 1):
        case["id"] = f"TC-{req_id}-{i:02d}"
    _write(CASES_DIR / f"{req_id}.json", {"requirement_id": req_id, "validated_at": memory.now(),
                                          "cases": kept})
    memory.forget_requirement(req_id)
    for case in kept:
        memory.remember_validated_case(req_id, case, source=f"revue humaine ({data.get('model')})")
    memory.record_decision("requirement", req_id, "validated", reviewer=reviewer,
                           kept=len(kept), **{k: v for k, v in counts.items() if k != "pending"})
    data["finalized_at"] = memory.now()
    save_proposal(req_id, data)
    return kept


def acceptance_stats(include_auto=False):
    """Métrique : part des cas proposés par l'IA acceptés SANS modification (décision finale)."""
    last = {}
    for d in memory.decisions("case"):
        if include_auto or d.get("reviewer") != "auto":
            last[d["item"], d.get("requirement_id")] = d["decision"]
    total = len(last)
    counts = {s: sum(1 for v in last.values() if v == s) for s in ("accepted", "modified", "rejected")}
    rate = round(100 * counts["accepted"] / total, 1) if total else None
    return {"reviewed": total, **counts, "acceptance_rate": rate}


def requirement_status(req_id):
    """Étape atteinte par une exigence dans le flux, pour l'interface."""
    prop = proposal(req_id)
    counts = review_counts(prop)
    val = validated(req_id)
    has_validated = bool(val["cases"])
    if proposed_test_file(req_id).exists() and not (prop and not prop.get("finalized_at")):
        stage = "code à valider"
    elif prop and not prop.get("finalized_at"):
        stage = "à valider" if counts["pending"] else "prête à publier"
    elif has_validated and tests_up_to_date(req_id):
        stage = "tests générés"
    elif has_validated and has_tests(req_id):
        stage = "tests à régénérer"
    elif has_validated:
        stage = "cas validés"
    else:
        stage = "à analyser"
    return {"stage": stage, "proposal": bool(prop), "counts": counts,
            "validated": len(validated(req_id)["cases"]), "has_tests": has_tests(req_id),
            "code_pending": proposed_test_file(req_id).exists()}


# ------------------------------------------------ validation humaine du code de test généré
def proposed_test_file(req_id):
    if projects.is_web():
        return PROPOSED_TESTS_DIR / f"mapping_{req_id.lower().replace('-', '_')}.txt"
    return PROPOSED_TESTS_DIR / test_file(req_id).name


def current_test_text(req_id):
    """Code de test en service (projet API) ou association en service (projet web), sinon None."""
    if projects.is_web():
        return mapping_text(req_id) if has_tests(req_id) else None
    path = test_file(req_id)
    return path.read_text(encoding="utf-8") if path.exists() else None


# ------------------------------------------------ projets web : association cas -> scripts
MAPPING_HELP = ("# Association des cas validés de {req} aux scripts automatisés (Playwright).\n"
                "# Une ligne par cas : TC-{req}-01 => TC001, TC002\n"
                "# Rien après « => » : aucun script ne couvre ce cas (il restera « Non automatisé »).\n")


def mapping_text(req_id, assoc=None):
    """Texte éditable « cas => scripts » (avec le catalogue des scripts en commentaire)."""
    current = projects.mapping()["cases"] if assoc is None else assoc
    lines = [MAPPING_HELP.format(req=req_id).rstrip("\n")]
    for case in validated(req_id)["cases"]:
        lines.append(f"# {case['id']} : {case['title']}")
        lines.append(f"{case['id']} => {', '.join(current.get(case['id'], []))}")
    lines.append("#")
    lines.append("# Scripts disponibles :")
    lines += [f"#   {s['id']} : {s['doc']}" for s in projects.scripts()]
    return "\n".join(lines) + "\n"


def parse_mapping(req_id, text):
    """Lit le texte « cas => scripts » ; renvoie (association, problèmes bloquants, remarques)."""
    known_cases = [c["id"] for c in validated(req_id)["cases"]]
    known_scripts = {s["id"] for s in projects.scripts()}
    assoc, errors, notes = {}, [], []
    for n, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        case, sep, rest = line.partition("=>")
        case = case.strip()
        if not sep:
            errors.append(f"Ligne {n} : « => » manquant")
            continue
        if case not in known_cases:
            errors.append(f"Ligne {n} : cas inconnu {case} (cas validés de {req_id} seulement)")
            continue
        ids = [x.strip() for x in rest.replace(";", ",").split(",") if x.strip()]
        unknown = [x for x in ids if x not in known_scripts]
        if unknown:
            errors.append(f"Ligne {n} : script(s) inconnu(s) {', '.join(unknown)}")
        assoc[case] = [x for x in ids if x in known_scripts]
    for case in known_cases:
        if not assoc.get(case):
            notes.append(f"{case} : aucun script associé (restera « Non automatisé »)")
    return assoc, errors, notes


def _approve_mapping(req_id, text, prop, reviewer):
    assoc, errors, notes = parse_mapping(req_id, text if text is not None else prop["code"])
    if errors:
        raise ValueError("Association refusée : " + " / ".join(errors))
    original, _, _ = parse_mapping(req_id, prop["code"])
    decision = "accepted" if assoc == original else "modified"
    data = projects.mapping()
    data["cases"] = {k: v for k, v in data["cases"].items() if not k.startswith(f"TC-{req_id}-")}
    data["cases"].update({k: v for k, v in assoc.items() if v})
    data["requirements"][req_id] = {"validated_at": validated(req_id).get("validated_at"),
                                    "approved_at": memory.now(), "decision": decision}
    projects.save_mapping(data)
    memory.record_decision("test_code", f"mapping {req_id}", decision, reviewer=reviewer,
                           requirement_id=req_id, remaining_issues=notes)
    _drop_proposed_test(req_id)
    return decision, notes


def proposed_test(req_id):
    """Code proposé par le Générateur et non encore approuvé, avec ses contrôles statiques."""
    path = proposed_test_file(req_id)
    if not path.exists():
        return None
    meta = _read(path.with_suffix(".json"), {}) or {}
    return {"requirement_id": req_id, "kind": "mapping" if projects.is_web() else "code",
            "file": "mapping.json" if projects.is_web() else test_file(req_id).name,
            "code": path.read_text(encoding="utf-8"), "current": current_test_text(req_id), **meta}


def save_proposed_test(req_id, code, **meta):
    path = proposed_test_file(req_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code, encoding="utf-8")
    _write(path.with_suffix(".json"), {"proposed_at": memory.now(), **meta})
    return path


def pending_tests():
    return [proposed_test(r) for r in requirement_ids() if proposed_test_file(r).exists()]


def _drop_proposed_test(req_id):
    path = proposed_test_file(req_id)
    path.unlink(missing_ok=True)
    path.with_suffix(".json").unlink(missing_ok=True)


def approve_test(req_id, code=None, reviewer="humain"):
    """Le code (éventuellement corrigé par le relecteur) devient exécutable dans tests/generated.

    La collecte pytest, qui importe le module, n'a lieu qu'APRÈS cette approbation humaine.
    """
    from .test_writer import collect_issues, static_issues
    prop = proposed_test(req_id)
    if not prop:
        raise ValueError(f"{req_id} : aucun code de test en attente")
    if projects.is_web():
        return _approve_mapping(req_id, code, prop, reviewer)
    final = (code if code is not None else prop["code"]).replace("\r\n", "\n")
    ids = [c["id"] for c in validated(req_id)["cases"]]
    issues = static_issues(final, ids)
    if any(i.startswith(("Erreur de syntaxe", "Import non autorisé", "Appel interdit")) for i in issues):
        raise ValueError("Code refusé par les contrôles statiques : " + " / ".join(issues))
    module = req_id.lower().replace("-", "_")
    issues += collect_issues(final, module)
    if any(i.startswith("La collecte pytest") for i in issues):
        raise ValueError(issues[-1])
    decision = "accepted" if final.strip() == prop["code"].strip() else "modified"
    test_file(req_id).write_text(final.rstrip() + "\n", encoding="utf-8")
    memory.record_decision("test_code", test_file(req_id).name, decision, reviewer=reviewer,
                           requirement_id=req_id, remaining_issues=issues)
    _drop_proposed_test(req_id)
    return decision, issues


def reject_test(req_id, reason, reviewer="humain"):
    prop = proposed_test(req_id)
    if not prop:
        raise ValueError(f"{req_id} : aucun code de test en attente")
    item = f"mapping {req_id}" if projects.is_web() else test_file(req_id).name
    memory.record_decision("test_code", item, "rejected", reviewer=reviewer,
                           requirement_id=req_id, reason=reason)
    if reason:
        memory.record_ai_error("test_code_rejete", f"Code de test rejeté par le relecteur : {reason}",
                               reason[:300], requirement_id=req_id, model=prop.get("model"))
    _drop_proposed_test(req_id)


def test_review_stats():
    last = {}
    for d in memory.decisions("test_code"):
        if d.get("reviewer") != "auto":
            last[d["item"]] = d["decision"]
    return {s: sum(1 for v in last.values() if v == s) for s in ("accepted", "modified", "rejected")}
