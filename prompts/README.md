# Journal des prompts

Ce dossier rend la partie « IA » du pipeline traçable et reproductible.

| Élément | Rôle |
|---|---|
| `templates/orchestrator.v1.md` | Agent Orchestrateur : message libre du testeur dans le chat → action du flux (JSON) |
| `templates/analyst.v1.md` | Agent Analyste, version 1 (conservée pour la traçabilité des anciens appels) |
| `templates/analyst.v2.md` | Agent Analyste : exigence + exemples RAG + retours humains → cas proposés (JSON) avec description, données de test et type « validation » |
| `templates/test_writer.v1.md` | Agent Générateur : cas validés + leçons de la mémoire → fichier pytest |
| `templates/verifier.v1.md` | Agent Vérificateur : test en échec → `bug_application` / `test_incorrect` / `indetermine` (JSON) |
| `templates/reporter.v1.md` | Agent Rapporteur : métriques et verdicts → synthèses pour développeurs et QA (JSON) |
| `templates/generate_cases.v1.md` | Pipeline v1 (linéaire) : exigence → cas de test JSON |
| `templates/generate_tests.v1.md` | Pipeline v1 (linéaire) : cas de test → fichier pytest |
| `prompt_log.jsonl` | Une ligne par appel LLM : date, étape, exigence, template + version, fournisseur (Groq/Gemini), modèle, température, empreinte SHA-256 du prompt, tokens, durée |
| `log/AAAAMMJJ-HHMMSS-mmm_<étape>_<REQ>.json` | Détail complet d'un appel : prompt système, prompt utilisateur, réponse brute |
| `dev_log.md` | Prompts utilisés avec l'assistant pendant la conception du projet |

## Règles de versionnement

- Un template n'est jamais modifié en place une fois utilisé : on crée `*.v2.md`
  et on change l'attribut `template` de l'agent concerné (`agents/*.py`).
- Chaque appel enregistre le template et sa version : on peut donc relier chaque cas
  de test et chaque fichier de test au prompt exact qui l'a produit.
- `prompt_log.jsonl` et `log/` sont alimentés automatiquement par `pipeline/common.py`
  (`call_llm`) à chaque appel d'un agent (`python -m agents analyse|generate|verify|report`) ;
  le champ `step` contient le nom de l'agent.

## Jeu de référence versionné

Les fichiers `cases/REQ-*.json` et `tests/generated/*.py` versionnés constituent un jeu de
référence **relu**, produit avec l'assistant IA pendant la conception (voir `dev_log.md`), afin
que la démo fonctionne sans clé API. Pour produire un journal d'appels API réel,
lancer les agents avec une clé gratuite (`GROQ_API_KEY` ou `GEMINI_API_KEY`) : `prompt_log.jsonl`
est complété. Les 20 appels déjà journalisés sont ceux de la première génération réelle avec
Groq (pipeline v1) ; les cas qu'elle a produits sont dans `cases/proposed/`, en attente de relecture.
