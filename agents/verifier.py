"""Agent Vérificateur : chaque test en échec -> bug de l'application ou test incorrect.

1. Règles déterministes (toujours exécutées, sans clé API) :
   - erreur Python dans le test (KeyError, TypeError...)       -> test incorrect
   - comparaison du texte d'un message d'erreur non spécifié   -> test incorrect
   - test INCHANGÉ qui réussissait lors d'une exécution passée -> bug de l'application (régression)
     (empreinte du code de chaque test réussi conservée dans memory/test_baseline.json)
2. Si une clé LLM est configurée, le modèle tranche les cas que les règles laissent
   indéterminés, à partir de l'exigence, du contrat, du cas validé, du code et de l'échec.
Chaque test incorrect devient une leçon dans la mémoire, réinjectée dans le Générateur.
"""
import ast
import hashlib
import json
import re

from pipeline import llm
from pipeline.common import REPORTS_DIR, ROOT

from . import memory, workflow
from .base import Agent

VERDICTS = ("bug_application", "test_incorrect", "indetermine")
CODE_ERRORS = ("KeyError", "TypeError", "AttributeError", "NameError", "IndexError",
               "fixture '", "ImportError", "SyntaxError", "ValueError: invalid literal")


def test_source(nodeid):
    """Code source de la fonction de test désignée par un nodeid pytest."""
    path, _, name = nodeid.partition("::")
    name = name.split("[", 1)[0]
    file = ROOT / path
    if not file.exists():
        return ""
    source = file.read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node) or ""
    return ""


def fingerprint(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:16] if code else ""


def prechecks(failure, code, known=None):
    """Règles déterministes. Renvoie (verdict, justification, leçon, catégorie) ou None.

    known : entrée de la ligne de base pour ce test ({"hash", "passed_at"}) si elle existe."""
    for marker in CODE_ERRORS:
        if marker in failure:
            return ("test_incorrect",
                    f"L'échec est une erreur Python dans le test lui-même ({marker.strip()}), "
                    "pas une réponse incorrecte de l'API.",
                    "Vérifier qu'un champ existe dans la réponse (contrat de l'API) avant d'y accéder ; "
                    "ne pas accéder à 'id' d'une réponse d'erreur.", "erreur_de_code")
    m = re.search(r"\{'error': ['\"](.+?)['\"]\} (?:!=|==) \{'error': ['\"](.+?)['\"]\}", failure)
    if m or ("'error'" in failure and re.search(r"\[['\"]error['\"]\]\s*==", code)):
        return ("test_incorrect",
                "Le code HTTP attendu est bien renvoyé ; seul le texte du message d'erreur diffère. "
                "Le contrat ne fixe pas le texte des messages (ils sont en français) : le test "
                "vérifie un détail non spécifié.",
                "Pour une erreur, vérifier le code HTTP et la présence du champ 'error', jamais le "
                "texte exact du message (non spécifié, en français).", "message_invente")
    if known and code and known.get("hash") == fingerprint(code) and "AssertionError" in failure:
        return ("bug_application",
                f"Ce test, dont le code n'a pas changé, réussissait le {known.get('passed_at', '?')[:10]} "
                "contre l'application. Il échoue maintenant sur une assertion : c'est le "
                "comportement de l'application qui a changé (régression).",
                "", "regression")
    return None


def _reproduction(case):
    steps = case.get("steps") or []
    lines = [f"{i}. {s.get('action', '')} -> attendu : {s.get('expected', '')}" for i, s in enumerate(steps, 1)]
    return "\n".join(lines) or case.get("expected_result", "")


class Verifier(Agent):
    name = "verifier"
    template = "verifier.v1"

    def __init__(self):
        super().__init__()

    def classify(self, test, case_index, use_llm=True):
        code = test_source(test.get("source") or test["nodeid"])  # code réellement exécuté
        failure = test.get("message", "")
        case_id = (test.get("cases") or [None])[0]
        req_id = re.match(r"TC-(REQ-\d+)-", case_id).group(1) if case_id else None
        case = case_index.get(case_id, {})
        verdict = {"nodeid": test["nodeid"], "case": case_id, "requirement_id": req_id,
                   "outcome": test["outcome"], "failure": failure[-800:], "source": "règles",
                   "verdict": "indetermine", "confidence": "low", "justification": "",
                   "lesson": "", "reproduction": ""}
        rule = prechecks(failure, code, memory.baseline().get(test["nodeid"]))
        if rule:
            v, why, lesson, category = rule
            verdict.update(verdict=v, confidence="high" if v == "test_incorrect" else "medium",
                           justification=why, lesson=lesson, category=category,
                           reproduction=_reproduction(case) if v == "bug_application" else "")
            return verdict
        if not (use_llm and self.available() and req_id):
            verdict["justification"] = ("Les règles ne suffisent pas à trancher et aucune clé LLM "
                                        "n'est configurée : décision humaine requise.")
            return verdict

        def validate(d):
            if d.get("verdict") not in VERDICTS:
                raise ValueError("verdict invalide")
            return d
        try:
            answer = self.ask_json(
                test["nodeid"].split("::")[-1][:60], validate, retries=1,
                requirement_id=req_id, requirement=workflow.requirement_text(req_id),
                api_contract=self.contract(), case_json=json.dumps(case, ensure_ascii=False, indent=2),
                test_code=code[:4000], failure=failure[-2500:],
                prechecks="Aucune règle ne s'applique : à toi de trancher.")
        except RuntimeError as exc:
            verdict["justification"] = f"Échec de l'appel LLM : {exc}"
            return verdict
        verdict.update(source=f"LLM ({llm.current_model()})",
                       **{k: answer.get(k, "") for k in
                          ("verdict", "confidence", "justification", "lesson", "reproduction")})
        if verdict["verdict"] == "test_incorrect":
            verdict["category"] = "analyse_llm"
        return verdict

    def run(self, use_llm=True):
        results = json.loads((REPORTS_DIR / "results.json").read_text(encoding="utf-8"))
        case_index = {}
        for req_id in workflow.requirement_ids():
            for case in workflow.validated(req_id)["cases"]:
                case_index[case["id"]] = case
        failed = [t for t in results["tests"] if t["outcome"] in ("failed", "error")]
        verdicts = []
        for test in failed:
            v = self.classify(test, case_index, use_llm=use_llm)
            verdicts.append(v)
            print(f"  {v['verdict']:<16} {test['nodeid'].split('::')[-1]} ({v['source']})")
            if v["verdict"] == "test_incorrect" and v.get("lesson"):
                memory.record_ai_error(v.get("category", "analyse_llm"), v["lesson"], v["failure"],
                                       requirement_id=v["requirement_id"], test=test["nodeid"])
        # ligne de base : les tests réussis (code inchangé) servent à détecter les régressions
        memory.update_baseline({t["nodeid"]: {"hash": fingerprint(test_source(t.get("source") or t["nodeid"])),
                                              "passed_at": memory.now()}
                                for t in results["tests"] if t["outcome"] == "passed"
                                and test_source(t.get("source") or t["nodeid"])})
        summary = {k: sum(v["verdict"] == k for v in verdicts) for k in VERDICTS}
        out = {"generated_at": memory.now(), "failed_tests": len(failed),
               "total_tests": len(results["tests"]), "summary": summary, "verdicts": verdicts}
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        (REPORTS_DIR / "verdicts.json").write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                                   encoding="utf-8")
        return out
