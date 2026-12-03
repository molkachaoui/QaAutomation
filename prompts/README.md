# Journal des prompts

Ce dossier rend la partie « IA » du pipeline traçable et reproductible.

| Élément | Rôle |
|---|---|
| `templates/generate_cases.v1.md` | Prompt versionné : exigence → cas de test JSON |
| `templates/generate_tests.v1.md` | Prompt versionné : cas de test → fichier pytest |
| `prompt_log.jsonl` | Une ligne par appel LLM : date, étape, exigence, template + version, fournisseur (Groq/Gemini), modèle, température, empreinte SHA-256 du prompt, tokens, durée |
| `log/AAAAMMJJ-HHMMSS-mmm_<étape>_<REQ>.json` | Détail complet d'un appel : prompt système, prompt utilisateur, réponse brute |
| `dev_log.md` | Prompts utilisés avec l'assistant pendant la conception du projet |

## Règles de versionnement

- Un template n'est jamais modifié en place une fois utilisé : on crée `*.v2.md`
  et on change le nom dans `pipeline/generate_cases.py` ou `pipeline/generate_tests.py`.
- Chaque appel enregistre le template et sa version : on peut donc relier chaque cas
  de test et chaque fichier de test au prompt exact qui l'a produit.
- `prompt_log.jsonl` et `log/` sont alimentés automatiquement par `pipeline/common.py`
  (`call_llm`) à chaque exécution de `make generate` / `python run_demo.py --generate`.

## Jeu de référence versionné

Les fichiers `cases/*.json` et `tests/generated/*.py` versionnés constituent un jeu de
référence **relu**, produit avec l'assistant IA pendant la conception (voir `dev_log.md`), afin
que la démo fonctionne sans clé API. Pour produire un journal d'appels API réel,
lancer la génération avec une clé gratuite (`GROQ_API_KEY` ou `GEMINI_API_KEY`) : `prompt_log.jsonl` sera créé,
puis comparer les nouveaux cas/tests au jeu de référence (`git diff`).
