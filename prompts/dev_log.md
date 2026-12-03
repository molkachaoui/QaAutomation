# Journal des prompts de conception

Prompts donnés à l'assistant IA (Claude) pendant la construction du projet.
À compléter par le binôme à chaque nouvelle interaction significative.

| # | Date | Objectif | Prompt (résumé fidèle) | Résultat |
|---|---|---|---|---|
| 1 | 2026-11-21 | Cadrage | « Sujet 12 : pipeline QA de bout en bout piloté par IA : exigences → cas de test (LLM) → export vers un outil de gestion de tests → tests automatisés → exécution CI → rapport de synthèse. Accent sur l'orchestration et la reproductibilité. Livrables : système sous test, au moins une métrique quantitative, journal des prompts, dépôt Git avec README. » | Architecture validée : API Flask/SQLite, Qase, pytest, GitHub Actions, mutmut |
| 2 | 2026-11-21 | Construction | « Je vais créer un dossier, voici le chemin. Tu peux commencer le code. » | Squelette complet du dépôt (app, exigences, pipeline, CI, Docker, README) |
| 3 | 2026-11-21 | Jeu de référence | Application manuelle des templates `generate_cases.v1` puis `generate_tests.v1` aux 13 exigences, par l'assistant, puis relecture et exécution | 62 cas de test, 13 fichiers pytest, 100 % exécutables et réussis |
| 4 | 2026-12-03 | Fournisseur LLM | « Je ne veux pas de code Anthropic ; on doit utiliser une clé API gratuite comme Groq ou Gemini. » | Couche d'abstraction `pipeline/llm.py` (Groq par défaut, Gemini en option), appels HTTP sans SDK propriétaire, contrôle de compilation avec nouvelle tentative |

## Observations à reporter dans le rapport

- Les critères d'acceptation chiffrés (limites 1/50, 200 caractères, 14 jours, 0,50 €,
  plafond 20 €, seuil 10 €) donnent les cas de valeurs limites les plus utiles.
- Le contrat d'API (`docs/api.md`) et la liste des fixtures sont injectés dans les deux
  prompts : sans eux, les tests générés inventent des URL ou des champs.
- La validation de structure (`validate_cases`) avec nouvelle tentative corrige les
  réponses JSON mal formées sans intervention humaine.
