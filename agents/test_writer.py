"""Agent Générateur : cas validés -> fichier pytest, avec boucle d'auto-correction.

Outils utilisés dans la boucle (déterministes) :
  1. compilation Python ;
  2. contrôles statiques : un test par cas validé, marqueurs @pytest.mark.case, pas d'URL en dur,
     pas de comparaison du texte exact des messages d'erreur ;
  3. contrôle de sécurité : imports limités à une liste blanche, appels dangereux interdits
     (eval, exec, open, __import__…).
Aucune ligne du code généré n'est exécutée avant la validation humaine : le fichier est écrit
dans tests_proposed/ et n'est collecté par pytest (qui importe le module) qu'une fois approuvé
dans l'interface ou avec `python -m agents approve-tests`.
Le code n'est PAS corrigé en fonction du résultat des tests contre l'application : un test
qui échoue peut révéler un vrai bug, c'est le rôle du Vérificateur de trancher.
"""
import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from pipeline.common import ROOT, strip_code_fences

from . import memory, rag, workflow
from .base import Agent

FIXTURES = {"api", "make_book", "make_member", "unique_isbn", "unique_email"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars",
                   "getattr", "setattr", "delattr", "breakpoint", "input", "exit", "quit"}
ERROR_TEXT = re.compile(r"""\[["']error["']\]\s*==\s*["']|==\s*\{\s*["']error["']\s*:\s*["']""")


def static_issues(code, case_ids):
    """Problèmes détectés sans exécuter le code."""
    issues = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"Erreur de syntaxe ligne {exc.lineno} : {exc.msg}"]
    marked = set(re.findall(r'mark\.case\(\s*["\']([^"\']+)["\']', code))
    missing = sorted(set(case_ids) - marked)
    if missing:
        issues.append(f"Cas validés sans test (marqueur @pytest.mark.case absent) : {', '.join(missing)}")
    unknown = sorted(marked - set(case_ids))
    if unknown:
        issues.append(f"Marqueurs vers des cas inexistants : {', '.join(unknown)}")
    if re.search(r"https?://", code):
        issues.append("URL en dur : utiliser la fixture api avec un chemin relatif")
    if ERROR_TEXT.search(code):
        issues.append("Comparaison du texte exact d'un message d'erreur : vérifier seulement "
                      "la présence du champ 'error'")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            issues.append(f"Appel interdit : {node.func.id}()")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr != "__name__":
            issues.append(f"Accès interdit à un attribut spécial : {node.attr}")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = (node.module if isinstance(node, ast.ImportFrom) else node.names[0].name) or ""
            if mod.split(".")[0] not in ("pytest", "datetime", "re", "json"):
                issues.append(f"Import non autorisé : {mod}")
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            args = {a.arg for a in node.args.args}
            bad = args - FIXTURES - {"request"}
            parametrized = any("parametrize" in ast.unparse(d) for d in node.decorator_list)
            if bad and not parametrized:
                issues.append(f"{node.name} : fixture inconnue {', '.join(sorted(bad))}")
    return issues


def collect_issues(code, module):
    """Collecte pytest sur un fichier temporaire placé dans tests/generated (même conftest)."""
    target_dir = ROOT / "tests" / "generated"
    with tempfile.NamedTemporaryFile("w", suffix=".py", prefix=f"_check_{module}_", dir=target_dir,
                                     delete=False, encoding="utf-8") as fh:
        fh.write(code)
        tmp = Path(fh.name)
    try:
        proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q",
                               "-p", "no:cacheprovider", str(tmp)],
                              cwd=ROOT, capture_output=True, text=True,
                              env={**__import__("os").environ, "MUTANT_UNDER_TEST": "collect"})
    finally:
        tmp.unlink(missing_ok=True)
    if proc.returncode not in (0, 5):
        tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-8:])
        return [f"La collecte pytest échoue :\n{tail}"]
    return []


class TestWriter(Agent):
    name = "test_writer"
    template = "test_writer.v1"
    max_iterations = 3

    def lessons(self, cases):
        query = " ".join(rag.case_text(c) for c in cases)
        hits = rag.relevant_errors(query, memory.ai_errors(), k=6)
        general = memory.lessons(limit=4)
        lessons = list(dict.fromkeys([r["lesson"] for _, r in hits] + general))
        return "\n".join(f"- {l}" for l in lessons) or "Aucune erreur enregistrée pour l'instant."

    def run(self, req_id):
        data = workflow.validated(req_id)
        cases = data["cases"]
        if not cases:
            raise ValueError(f"{req_id} : aucun cas validé")
        ids = [c["id"] for c in cases]
        module = req_id.lower().replace("-", "_")
        fields = dict(api_contract=self.contract(), requirement_id=req_id, module=module,
                      cases_json=json.dumps(cases, ensure_ascii=False, indent=2),
                      lessons=self.lessons(cases))
        feedback, history = None, []
        for iteration in range(1, self.max_iterations + 1):
            code = strip_code_fences(self.ask(req_id, extra=feedback, **fields))
            issues = static_issues(code, ids)  # aucune exécution avant la validation humaine
            history.append({"iteration": iteration, "issues": issues})
            if not issues:
                break
            print(f"  ! {req_id} itération {iteration} : {len(issues)} problème(s), auto-correction")
            feedback = ("Ton fichier précédent présente ces problèmes détectés par les outils de "
                        "contrôle. Renvoie le fichier COMPLET corrigé :\n- " + "\n- ".join(issues))
        header = (f'"""Tests générés par l\'Agent Générateur pour {req_id}.\n\n'
                  f'cases_validated_at: {data.get("validated_at", "référence")}\n"""\n')
        body = re.sub(r'^\s*"""(.|\n)*?"""\s*\n', "", code, count=1) if code.lstrip().startswith('"""') else code
        path = workflow.save_proposed_test(req_id, header + body.rstrip() + "\n", model=self.last_model(),
                                           issues=history[-1]["issues"], iterations=len(history))
        stats_path = ROOT / "reports" / "generator_stats.json"
        stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else {}
        stats[req_id] = {"iterations": len(history), "clean": not history[-1]["issues"],
                         "history": history, "at": memory.now()}
        stats_path.parent.mkdir(parents=True, exist_ok=True)
        stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
        return path, history
