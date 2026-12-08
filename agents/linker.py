"""Agent Générateur pour une application web : cas validés -> scripts automatisés existants.

Pour un projet web, les scripts Playwright sont écrits et maintenus par l'équipe (identifiants
stables TC001…). L'IA ne génère pas de code : elle PROPOSE l'association « cas validé -> scripts »,
qu'un humain valide ensuite (même écran que la validation du code de test). Sans clé LLM, une
association par similarité de texte (BM25, même moteur que le RAG) est proposée à la place.
"""
import json

from pipeline import llm, projects

from . import rag, workflow
from .base import Agent


def rule_based(cases, scripts, min_score=2.0, top=2):
    """Association par similarité : les scripts les plus proches du cas, au-dessus d'un seuil."""
    if not scripts:
        return {c["id"]: [] for c in cases}
    bm = rag.BM25([f"{s['test'].replace('_', ' ')} {s['doc']}" for s in scripts])
    out = {}
    for case in cases:
        scores = bm.scores(f"{case.get('title', '')} {case.get('description', '')} {rag.case_text(case)} "
                           + " ".join(str(v) for v in (case.get("test_data") or {}).values()))
        ranked = sorted(zip(scores, scripts), key=lambda x: -x[0])
        best = ranked[0][0] if ranked else 0
        out[case["id"]] = [s["id"] for sc, s in ranked[:top] if sc >= min_score and sc >= 0.9 * best]
    return out


class Linker(Agent):
    name = "linker"
    template = "linker.v1"

    def propose(self, req_id):
        cases = workflow.validated(req_id)["cases"]
        scripts = projects.scripts()
        ids = {s["id"] for s in scripts}
        method, model = "similarité de texte (sans LLM)", None
        assoc = None
        if self.available():
            def validate(d):
                m = d.get("mapping")
                if not isinstance(m, dict):
                    raise ValueError("clé mapping absente")
                return {c["id"]: [x for x in (m.get(c["id"]) or []) if x in ids] for c in cases}
            try:
                assoc = self.ask_json(req_id, validate, retries=1, requirement_id=req_id,
                                      cases=json.dumps([{k: c.get(k) for k in ("id", "title", "description", "test_data",
                                                                                "steps", "expected_result")}
                                                        for c in cases], ensure_ascii=False, indent=1),
                                      scripts="\n".join(f"{s['id']} : {s['doc']}" for s in scripts))
                method, model = "LLM", self.last_model()
            except RuntimeError:
                assoc = None
        if assoc is None:
            assoc = rule_based(cases, scripts)
        return assoc, method, model

    def run(self, req_id):
        """Écrit la proposition (en attente de validation humaine). Renvoie (chemin, historique)."""
        assoc, method, model = self.propose(req_id)
        text = workflow.mapping_text(req_id, assoc)
        _, errors, notes = workflow.parse_mapping(req_id, text)
        path = workflow.save_proposed_test(req_id, text, model=model or method, method=method,
                                           issues=errors + notes, iterations=1)
        return path, [{"iteration": 1, "issues": errors + notes}]
