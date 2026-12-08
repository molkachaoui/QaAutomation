"""Agent Orchestrateur : message libre du testeur -> action du flux (chat de l'interface).

Avec une clé LLM, le modèle interprète la phrase ; sans clé (ou si l'appel échoue), des règles
par mots-clés prennent le relais, pour que le chat reste utilisable en démonstration hors ligne.
"""
import re
import unicodedata

from pipeline import llm

from . import workflow
from .base import Agent

ACTIONS = ("analyse", "generate", "execute", "report", "status", "help")
NEEDS_REQS = ("analyse", "generate")


def _plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def requirements_in(text, known):
    found = [f"REQ-{int(n):02d}" for n in re.findall(r"\breq[-\s]?(\d{1,2})\b|\bexigences?\s+(\d{1,2})\b",
                                                      _plain(text)) for n in n if n]
    if re.search(r"\b(toutes|tous|all)\b", _plain(text)):
        return list(known)
    return [r for r in dict.fromkeys(found) if r in known]


def rule_based(text, selected):
    """Interprétation par mots-clés (sans LLM)."""
    t, known = _plain(text), workflow.requirement_ids()
    reqs = requirements_in(text, known)
    if re.search(r"\b(etat|statut|ou en|a valider|avancement|resume du projet)\b", t):
        action = "status"
    elif re.search(r"rapport|synthese|redige", t):
        action = "report"
    elif re.search(r"\bbug\b|execut|lance.*test|\bverifi|joue.*test|run", t):
        action = "execute"
    elif re.search(r"gener|ecri.*test|code.*test|pytest", t):
        action = "generate"
    elif re.search(r"analys|propos|cas de test|scenario", t):
        action = "analyse"
    else:
        action = "help"
    return {"action": action, "requirements": reqs or list(selected),
            "demo_bug": bool(re.search(r"\bbug\b", t)) and action == "execute",
            "feedback": text if action == "report" and len(text) > 40 else "",
            "reply": "", "source": "règles"}


class Orchestrator(Agent):
    name = "orchestrator"
    template = "orchestrator.v1"

    def interpret(self, text, selected):
        known = workflow.requirement_ids()
        if self.available():
            def validate(d):
                if d.get("action") not in ACTIONS:
                    raise ValueError("action inconnue")
                d["requirements"] = [r for r in d.get("requirements") or [] if r in known]
                return d
            try:
                d = self.ask_json("message", validate, retries=1, message=text[:2000],
                                  requirements=", ".join(f"{r} ({workflow.requirement_title(r)})" for r in known),
                                  selected=", ".join(selected) or "aucune")
                d["source"] = f"LLM ({llm.current_model()})"
                d["requirements"] = d["requirements"] or list(selected)
                return d
            except RuntimeError:
                pass
        return rule_based(text, selected)
