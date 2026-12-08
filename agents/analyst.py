"""Agent Analyste : exigence -> cas de test proposés (en attente de validation humaine)."""
import json

from pipeline import llm
from pipeline.generate_cases import validate_cases

from . import memory, rag, workflow
from .base import Agent


class Analyst(Agent):
    name = "analyst"
    template = "analyst.v2"
    web_template = "analyst_web.v1"  # projets dont la cible est une application web

    def __init__(self):
        from pipeline import projects
        if projects.is_web():
            self.template = self.web_template
        super().__init__()

    def examples(self, req_id, req_text, k=4):
        """RAG : cas validés d'AUTRES exigences les plus proches de celle-ci."""
        hits = rag.similar_cases(req_text, memory.validated_cases(), k=k, exclude_requirement=req_id)
        return hits

    def feedback(self, req_id):
        rows = [d for d in memory.decisions("case")
                if d.get("requirement_id") == req_id and d["decision"] in ("rejected", "modified")]
        lines = []
        for d in rows[-10:]:
            if d["decision"] == "rejected":
                lines.append(f"- Cas {d['item']} rejeté : {d.get('reason') or 'sans motif'}")
            else:
                lines.append(f"- Cas {d['item']} corrigé par le testeur (champs : "
                             f"{', '.join(d.get('changed_fields') or [])})")
        return "\n".join(lines) or "Aucun retour pour l'instant."

    def run(self, req_id):
        req_text = workflow.requirement_text(req_id)
        hits = self.examples(req_id, req_text)
        examples = "\n".join(
            json.dumps({"exigence": r["requirement_id"], **{k: r["case"][k] for k in
                        ("title", "description", "type", "test_data", "steps", "expected_result")
                        if k in r["case"]}}, ensure_ascii=False)
            for _, r in hits) or "Aucun cas validé pour l'instant."
        data = self.ask_json(
            req_id, lambda d: validate_cases(req_id, d, strict=True),
            api_contract=self.contract(), requirement_id=req_id, requirement=req_text,
            examples=examples, feedback=self.feedback(req_id))
        rag_ids = [{"case": r["case"]["id"], "score": s} for s, r in hits]
        return workflow.new_proposal(req_id, data["cases"], self.name, llm.current_model(), rag_ids)
