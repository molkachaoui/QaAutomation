"""Socle commun des agents : rôle, prompt versionné, appel LLM journalisé."""
import json

from pipeline import llm
from pipeline.common import API_CONTRACT, call_llm, extract_json, load_template


class Agent:
    """Un agent = un rôle + un prompt versionné + des outils + un accès à la mémoire.

    L'appel au modèle passe par pipeline/llm.py (Groq ou Gemini) et chaque appel est
    journalisé dans prompts/prompt_log.jsonl avec le nom de l'agent.
    """
    name = "agent"
    template = None

    def __init__(self):
        self.meta, self.system, self.user_template = load_template(self.template)

    @staticmethod
    def available():
        return llm.is_configured()

    @staticmethod
    def contract():
        return API_CONTRACT.read_text(encoding="utf-8")

    @staticmethod
    def last_model():
        import os
        try:
            p = llm.provider()
            return f"{p.name}/{os.environ.get('LLM_MODEL') or p.default_model}"
        except llm.LLMError:
            return None

    def ask(self, item_id, json_mode=False, extra=None, **fields):
        user = self.user_template.format(**fields)
        if extra:
            user += "\n\n" + extra
        return call_llm(self.name, item_id, self.meta, self.system, user, json_mode=json_mode)

    def ask_json(self, item_id, validate, retries=2, **fields):
        """Demande une réponse JSON ; en cas de réponse invalide, renvoie l'erreur au modèle."""
        error = None
        for attempt in range(retries + 1):
            extra = None if error is None else (
                f"Ta réponse précédente était invalide ({error}). Renvoie uniquement le JSON corrigé.")
            try:
                data = extract_json(self.ask(item_id, json_mode=True, extra=extra, **fields))
                return validate(data)
            except (ValueError, json.JSONDecodeError, llm.LLMError) as exc:
                error = str(exc)[:300]
                print(f"  ! {self.name}/{item_id} tentative {attempt + 1} invalide : {error}")
        raise RuntimeError(f"{self.name}/{item_id} : réponse invalide après {retries + 1} tentatives")
