"""Étape 1 : exigences (requirements/*.md) -> cas de test JSON (cases/*.json) via LLM.

Usage :
    python -m pipeline.generate_cases            # toutes les exigences
    python -m pipeline.generate_cases REQ-08     # une seule exigence
Sans clé LLM (GROQ_API_KEY ou GEMINI_API_KEY selon LLM_PROVIDER), l'étape est ignorée et les cas versionnés sont conservés.
"""
import json
import sys

from . import llm
from .common import (API_CONTRACT, CASES_DIR, call_llm, extract_json, load_dotenv,
                     load_template, requirements)

VALID_TYPES = {"positive", "negative", "boundary", "validation"}
VALID_PRIORITIES = {"high", "medium", "low"}


def validate_cases(req_id, data, strict=False):
    """Vérifie la structure produite par le LLM ; lève ValueError si invalide.

    strict : exige aussi description et test_data (prompt analyst.v2 et suivants).
    """
    if data.get("requirement_id") != req_id:
        raise ValueError(f"requirement_id attendu {req_id}")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("liste 'cases' vide ou absente")
    seen = set()
    for case in cases:
        for field in ("id", "title", "type", "priority", "steps", "expected_result"):
            if field not in case:
                raise ValueError(f"{case.get('id', '?')} : champ '{field}' manquant")
        if not case["id"].startswith(f"TC-{req_id}-") or case["id"] in seen:
            raise ValueError(f"identifiant invalide ou dupliqué : {case['id']}")
        seen.add(case["id"])
        if case["type"] not in VALID_TYPES or case["priority"] not in VALID_PRIORITIES:
            raise ValueError(f"{case['id']} : type/priorité invalide")
        if not case["steps"] or not all("action" in s and "expected" in s for s in case["steps"]):
            raise ValueError(f"{case['id']} : étapes invalides")
        if not str(case.get("expected_result", "")).strip():
            raise ValueError(f"{case['id']} : résultat attendu vide")
        if strict:
            if not str(case.get("description", "")).strip():
                raise ValueError(f"{case['id']} : champ 'description' manquant")
            if not isinstance(case.get("test_data"), dict):
                raise ValueError(f"{case['id']} : 'test_data' doit être un objet clé -> valeur")
    return data


def generate(req_id, req_text, retries=2):
    meta, system, user_tpl = load_template("generate_cases.v1")
    user = user_tpl.format(
        api_contract=API_CONTRACT.read_text(encoding="utf-8"),
        requirement_id=req_id,
        requirement=req_text,
    )
    last_error = None
    for attempt in range(retries + 1):
        prompt = user if last_error is None else (
            user + f"\n\nTa réponse précédente était invalide ({last_error}). Corrige-la."
        )
        try:
            text = call_llm("generate_cases", req_id, meta, system, prompt, json_mode=True)
            return validate_cases(req_id, extract_json(text))
        except (ValueError, json.JSONDecodeError, llm.LLMError) as exc:
            last_error = str(exc)
            print(f"  ! {req_id} tentative {attempt + 1} invalide : {exc}")
    raise RuntimeError(f"{req_id} : JSON invalide après {retries + 1} tentatives")


def main(argv):
    load_dotenv()
    if not llm.is_configured():
        print(f"{llm.missing_key_message()} : génération ignorée, cas versionnés conservés.")
        return 0
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    selected = set(argv)
    failed = []
    for req_id, text in requirements():
        if selected and req_id not in selected:
            continue
        print(f"-> {req_id}")
        try:
            data = generate(req_id, text)
        except (RuntimeError, llm.LLMError) as exc:
            # une exigence en échec n'arrête pas les autres ; le fichier existant est conservé
            print(f"   ÉCHEC {req_id} : {str(exc)[:300]}")
            failed.append(req_id)
            continue
        out = CASES_DIR / f"{req_id}.json"
        out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"   {len(data['cases'])} cas -> {out.name}")
    if failed:
        print(f"\nExigences en échec : {' '.join(failed)}")
        print(f"Relancer seulement celles-ci : python -m pipeline.generate_cases {' '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
