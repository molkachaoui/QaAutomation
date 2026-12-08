"""Orchestrateur des agents (ligne de commande).

    python -m agents status                    état de chaque exigence dans le flux
    python -m agents analyse [REQ-01 ...]      Agent Analyste -> cas proposés (cases/proposed/)
    python -m agents approve REQ-01 [--all]    validation n°1 en ligne de commande (l'interface est conseillée)
    python -m agents generate [REQ-01 ...]     Agent Générateur -> code de test PROPOSÉ (tests_proposed/)
    python -m agents approve-tests [REQ-01 ...] [--reject MOTIF]
                                               validation humaine du code avant toute exécution
    python -m agents verify [--no-llm]         Agent Vérificateur sur reports/results.json
    python -m agents report [--feedback "..."] Agent Rapporteur -> brouillons (validation n°2 dans l'interface)
    python -m agents seed                      initialise la mémoire avec les cas validés existants

La validation humaine (cas, code de test et rapports) se fait de préférence dans l'interface : python -m ui
"""
import argparse
import sys

from pipeline import llm
from pipeline.common import load_dotenv

from . import memory, workflow


def _targets(ids):
    all_ids = workflow.requirement_ids()
    ids = [i.upper() for i in ids]
    unknown = sorted(set(ids) - set(all_ids))
    if unknown:
        sys.exit(f"Exigences inconnues : {', '.join(unknown)}")
    return ids or all_ids


def cmd_status(_args):
    stats = workflow.acceptance_stats()
    print(f"LLM : {llm.current_model() if llm.is_configured() else llm.missing_key_message()}")
    print(f"Mémoire : {len(memory.validated_cases())} cas validés, {len(memory.ai_errors())} erreurs "
          f"de l'IA, {len(memory.decisions())} décisions")
    print(f"Cas acceptés sans modification : {stats['acceptance_rate']} % sur {stats['reviewed']}\n")
    for req_id in workflow.requirement_ids():
        s = workflow.requirement_status(req_id)
        c = s["counts"]
        print(f"{req_id}  {s['stage']:<18} validés={s['validated']:<3} proposés: "
              f"{c['pending']} en attente, {c['accepted']} acceptés, {c['modified']} modifiés, "
              f"{c['rejected']} rejetés")
    return 0


def cmd_seed(_args):
    n = 0
    known = {r["case"]["id"] for r in memory.validated_cases()}
    for req_id in workflow.requirement_ids():
        for case in workflow.validated(req_id)["cases"]:
            if case["id"] not in known:
                memory.remember_validated_case(req_id, case, source="jeu de référence relu")
                n += 1
    print(f"{n} cas ajoutés à la mémoire.")
    return 0


def cmd_analyse(args):
    from .analyst import Analyst
    if not llm.is_configured():
        print(f"{llm.missing_key_message()} : Agent Analyste non lancé.")
        return 0
    agent, failed = Analyst(), []
    for req_id in _targets(args.ids):
        print(f"-> {req_id}")
        try:
            data = agent.run(req_id)
            print(f"   {len(data['cases'])} cas proposés (exemples RAG : "
                  f"{', '.join(r['case'] for r in data['rag_examples']) or 'aucun'})")
        except (RuntimeError, llm.LLMError) as exc:
            print(f"   ÉCHEC : {str(exc)[:300]}")
            failed.append(req_id)
    print("\nÀ valider dans l'interface : python -m ui  (page « Validation des cas »)")
    if failed:
        print(f"Relancer : python -m agents analyse {' '.join(failed)}")
    return 1 if failed else 0


def cmd_approve(args):
    """Validation en ligne de commande : --all accepte tout (décisions marquées « auto »,
    exclues de la métrique d'acceptation)."""
    for req_id in _targets(args.ids):
        data = workflow.proposal(req_id)
        if not data or data.get("finalized_at"):
            continue
        if args.all:
            for case in data["cases"]:
                if case["review"]["status"] == "pending":
                    workflow.review_case(req_id, case["id"], "accept", reviewer="auto")
        try:
            kept = workflow.finalize(req_id, reviewer="auto" if args.all else "humain")
            print(f"{req_id} : {len(kept)} cas validés")
        except ValueError as exc:
            print(f"{req_id} : {exc}")
    return 0


def cmd_generate(args):
    from .test_writer import TestWriter
    if not llm.is_configured():
        print(f"{llm.missing_key_message()} : Agent Générateur non lancé.")
        return 0
    agent, failed = TestWriter(), []
    targets = _targets(args.ids)
    if not args.ids and not args.force:
        targets = [r for r in targets if workflow.validated(r)["cases"] and not workflow.tests_up_to_date(r)]
        if not targets:
            print("Tous les tests sont à jour (utiliser --force pour tout régénérer).")
    for req_id in targets:
        print(f"-> {req_id}")
        try:
            path, history = agent.run(req_id)
            left = history[-1]["issues"]
            print(f"   {path.name} : {len(history)} itération(s)"
                  + (f", {len(left)} problème(s) restant(s)" if left else ", contrôles OK")
                  + " -> EN ATTENTE de validation (interface ou `python -m agents approve-tests`)")
        except (RuntimeError, ValueError, llm.LLMError) as exc:
            print(f"   ÉCHEC : {str(exc)[:300]}")
            failed.append(req_id)
    if failed:
        print(f"Relancer : python -m agents generate {' '.join(failed)}")
    return 1 if failed else 0


def cmd_approve_tests(args):
    """Validation humaine du code de test généré, en ligne de commande."""
    pending = {p["requirement_id"]: p for p in workflow.pending_tests()}
    if not pending:
        print("Aucun code de test en attente de validation.")
        return 0
    targets = args.ids or list(pending)
    failed = 0
    for req_id in targets:
        if req_id not in pending:
            print(f"{req_id} : rien en attente")
            continue
        try:
            if args.reject is not None:
                workflow.reject_test(req_id, args.reject)
                print(f"{req_id} : code rejeté")
            else:
                decision, issues = workflow.approve_test(req_id)
                print(f"{req_id} : code approuvé -> {workflow.test_file(req_id)}"
                      + (f" ({len(issues)} remarque(s))" if issues else ""))
        except ValueError as exc:
            print(f"{req_id} : REFUSÉ, {exc}")
            failed += 1
    return 1 if failed else 0


def cmd_verify(args):
    from .verifier import Verifier
    out = Verifier().run(use_llm=not args.no_llm)
    s = out["summary"]
    print(f"\n{out['failed_tests']} échec(s) analysé(s) sur {out['total_tests']} tests : "
          f"{s['bug_application']} bug(s) de l'application, {s['test_incorrect']} test(s) incorrect(s), "
          f"{s['indetermine']} indéterminé(s)")
    return 0


def cmd_report(args):
    from .reporter import Reporter
    meta = Reporter().run(feedback=args.feedback or "")
    print(f"Brouillons écrits dans reports/drafts/ ({meta['model']}).")
    print("À relire et approuver dans l'interface : python -m ui  (page « Rapports »)")
    return 0


def main(argv=None):
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m agents", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("seed").set_defaults(fn=cmd_seed)
    p = sub.add_parser("analyse"); p.add_argument("ids", nargs="*"); p.set_defaults(fn=cmd_analyse)
    p = sub.add_parser("approve"); p.add_argument("ids", nargs="*"); p.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_approve)
    p = sub.add_parser("generate"); p.add_argument("ids", nargs="*"); p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_generate)
    p = sub.add_parser("approve-tests"); p.add_argument("ids", nargs="*")
    p.add_argument("--reject", metavar="MOTIF", default=None); p.set_defaults(fn=cmd_approve_tests)
    p = sub.add_parser("verify"); p.add_argument("--no-llm", action="store_true"); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("report"); p.add_argument("--feedback", default=""); p.set_defaults(fn=cmd_report)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
