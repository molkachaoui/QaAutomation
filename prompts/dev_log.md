# Journal des prompts de conception

Prompts donnés à l'assistant IA (Claude) pendant la construction du projet.
À compléter par le binôme à chaque nouvelle interaction significative.

| # | Date | Objectif | Prompt (résumé fidèle) | Résultat |
|---|---|---|---|---|
| 1 | 2026-11-21 | Cadrage | « Sujet 12 : pipeline QA de bout en bout piloté par IA : exigences → cas de test (LLM) → export vers un outil de gestion de tests → tests automatisés → exécution CI → rapport de synthèse. Accent sur l'orchestration et la reproductibilité. Livrables : système sous test, au moins une métrique quantitative, journal des prompts, dépôt Git avec README. » | Architecture validée : API Flask/SQLite, Qase, pytest, GitHub Actions, mutmut |
| 2 | 2026-11-21 | Construction | « Je vais créer un dossier, voici le chemin. Tu peux commencer le code. » | Squelette complet du dépôt (app, exigences, pipeline, CI, Docker, README) |
| 3 | 2026-11-21 | Jeu de référence | Application manuelle des templates `generate_cases.v1` puis `generate_tests.v1` aux 13 exigences, par l'assistant, puis relecture et exécution | 62 cas de test, 13 fichiers pytest, 100 % exécutables et réussis |
| 4 | 2026-12-03 | Fournisseur LLM | « Je ne veux pas de code Anthropic ; on doit utiliser une clé API gratuite comme Groq ou Gemini. » | Couche d'abstraction `pipeline/llm.py` (Groq par défaut, Gemini en option), appels HTTP sans SDK propriétaire, contrôle de compilation avec nouvelle tentative |
| 5 | 2026-12-03 | Robustesse Groq | Sortie collée de la première génération (HTTP 404 `model_not_found`, puis plantage sur REQ-11) | Choix automatique d'un modèle Groq disponible, nouvelle tentative sans mode JSON, une exigence en échec n'arrête plus les autres |
| 6 | 2026-12-03 | Interface | « Tout d'abord je pense qu'on doit construire une interface. » (choix : tableau de bord du pipeline) | `ui/` : tableau de bord, traçabilité, journal des prompts ; première génération réelle Groq (`openai/gpt-oss-120b`) : 81 cas, tests REQ-01 à REQ-06, 15 échecs sur 74, tous des tests incorrects |
| 7 | 2026-12-08 | Architecture | « L'agent analyste comprend le système et lit les exigences pour donner des cas de test ; un humain dans la boucle valide les cas ; un agent génère le code des tests ; un outil exécute ; un agent vérificateur vérifie les résultats ; un agent rapporteur écrit un rapport détaillé, avec validation humaine et le choix du public (développeurs ou testeur) ; mémoire et RAG pour les cas et scénarios similaires. » puis « Est-ce que tu valides cette architecture ? Quelle est l'architecture existante ? » puis « Oui, on part avec cette architecture. » | Architecture multi-agents (`agents/`) : Analyste avec RAG, validation humaine n°1, Générateur auto-correcteur, exécution inchangée, Vérificateur (règles + LLM), Rapporteur à deux publics, validation humaine n°2, mémoire ; métrique « cas acceptés sans modification » ; 4 nouveaux templates `*.v1` |
| 8 | 2026-12-08 | Interface conversationnelle | « Lorsque la page s'ouvre, elle voit tous les scénarios de test déjà faits, filtrés par projet, avec les discussions et rapports ; puis « Nouvelle analyse » ouvre une interface de chat avec à droite les exigences, le journal des prompts et les métriques. » puis deux captures d'une application de référence (barre latérale, cartes, chat avec suggestions) : « je veux plutôt quelque chose comme ça » | Barre latérale avec espaces, accueil en cartes d'analyses, chat en langage libre interprété par un Agent Orchestrateur (`orchestrator.v1`, règles sans clé), validations humaines dans le fil, panneau exigences / journal / métriques / verdicts |

## Observations à reporter dans le rapport

- Les critères d'acceptation chiffrés (limites 1/50, 200 caractères, 14 jours, 0,50 €,
  plafond 20 €, seuil 10 €) donnent les cas de valeurs limites les plus utiles.
- Le contrat d'API (`docs/api.md`) et la liste des fixtures sont injectés dans les deux
  prompts : sans eux, les tests générés inventent des URL ou des champs.
- La validation de structure (`validate_cases`) avec nouvelle tentative corrige les
  réponses JSON mal formées sans intervention humaine.
- Première exécution réelle (Groq, pipeline v1) : les 15 échecs sur 74 tests venaient des
  tests générés, pas de l'application (9 messages d'erreur inventés en anglais, 5 erreurs de
  code, 1 attribut inexistant). Sans analyse des échecs, on aurait conclu à 15 bugs : c'est ce
  qui a motivé l'Agent Vérificateur et la mémoire des erreurs de l'IA.
- La validation humaine des cas sert aussi de mesure : le taux de cas acceptés sans
  modification indique la confiance qu'on peut accorder à l'Analyste, exigence par exigence.

## 9. Tableau de bord façon Jira (2026-12-08)

Demande : un accueil qui ressemble aux tableaux de bord créés par les testeurs dans Jira. La page
d'accueil devient un tableau de bord à gadgets (ui/dashboard.py, ui/templates/board.html) ; les
cartes d'analyses passent sur /analyses. Graphiques en SVG côté serveur, sans bibliothèque : couleurs
de statut fixes (vert OK, rouge NOK, gris non exécuté) toujours accompagnées d'un libellé, info-bulles
au survol. pipeline/report.py ajoute chaque exécution à memory/run_history.jsonl pour la courbe de tendance.

## 10. Validation humaine du code de test généré (2026-12-08)

Le cahier des charges interdit d'exécuter directement du code écrit par l'IA. Le Générateur écrit
désormais dans tests_proposed/ ; sa boucle d'auto-correction n'utilise plus que des contrôles statiques
(AST) renforcés : appels interdits (eval, exec, open, __import__…) et attributs spéciaux en plus de la
liste blanche d'imports. Le relecteur approuve, corrige ou rejette le code (chat, page « Cas à valider »
ou `python -m agents approve-tests`) ; la collecte pytest, qui importe le module, n'a lieu qu'après
cette approbation. Décisions et motifs de rejet sont gardés en mémoire (decisions, ai_errors).

## 11. Champs des cas, export Testiny, campagnes reproductibles (2026-12-08)

Alignement sur le cahier des charges du binôme. Prompt analyst.v2 (v1 conservé) : description,
données de test (objet clé -> valeur), type « validation », consignes contre l'invention de
fonctionnalités et les doublons ; validation JSON stricte associée. Les 62 cas de référence ont
été complétés à la main pendant la conception (description, données de test relevées dans le code
des tests ; 8 cas de format d'entrée reclassés « validation »). Export CSV Testiny écrit d'après la
documentation officielle de l'import CSV (aucun point d'accès d'API supposé). Campagnes RUN-XXX :
instantané immuable, exécution sur la copie figée, rejeu sans IA, comparaison test par test.


## 12. Plusieurs projets et application web User Management (2026-12-08)

Demande : une démo cohérente où l'on crée un projet et où tout le flux s'exécute. Second système sous
test `usermgmt/` (login, inscription, profil) d'après le cahier des charges du binôme, avec 12 scripts
Playwright écrits pendant la conception (sélecteurs data-testid, base réinitialisée avant chaque test,
capture + trace en cas d'échec). Plateforme multi-projets : les chemins de pipeline/common.py deviennent
« paresseux » et se résolvent sur le projet courant (variable de contexte par requête ou tâche de fond,
sinon QA_PROJECT), ce qui laisse intact le projet Bibliothèque, la CI et run_demo.py. Prompts ajoutés :
analyst_web.v1 (cas exécutés dans un navigateur) et linker.v1 (association cas -> scripts). Choix :
pour une application web, l'IA ne réécrit pas des scripts qui existent ; elle associe, l'humain valide,
et la correspondance validée (et non la numérotation de l'IA) relie les résultats aux cas.

## 13. Page d'entrée par projets et interface simplifiée (2026-12-09)

Constat de Molka : trop de pages, et un tableau de bord montré avant d'avoir choisi le projet.
L'accueil devient « Mes projets » (une carte par projet) ; le tableau de bord est à /tableau-de-bord.
Le menu passe de 13 à 6 entrées par projet : les pages voisines deviennent des onglets (Scénarios =
traçabilité + à valider + export Testiny ; Rapports & anomalies = verdicts + rapports). Retirés du menu :
Analyses (ancienne page de cartes, redirigée), Pilotage et Métriques (routes conservées, `/pilotage`
sert encore aux relances d'étapes). Tableau de bord : 5 indicateurs et 8 gadgets (suppression des
« exigences couvertes », du score de mutation en tête, des priorités ; fusion activité IA + mémoire).

## 14. Parcours guidé dans le chat pour un projet web (2026-12-09)

Demande de Molka : tout se passe dans « Nouvelle analyse » : on crée le projet (avec son adresse
localhost), on voit l'analyse, on valide les scénarios en cliquant, on voit le temps d'exécution puis les
résultats, le tableau de bord se remplit et un clic génère le rapport. Choix : essai par exigence dans le
chat (aucune campagne) + une campagne finale. Mise en œuvre : session « guidée » (`guided`), actions
chaînées par `sessions.after_publish` / `after_approval`, file d'attente des actions (un agent à la fois),
nouvelle action `trial` (pytest ciblé sur les scripts associés, résultats dans un dossier temporaire),
messages `trial` et `next` (boutons) dans le chat, champ `base_url` du projet. Vérifié de bout en bout
dans un navigateur (création, 3 exigences validées, 3 essais, RUN-001 12/12, tableau de bord, rapports).

## 15. La CI dans la solution (2026-12-09)

Remarque de Molka : distinguer les livrables (dépôt, README, journal de prompts) de ce qui doit faire partie
de la solution, dont le CI/CD. La CI existait mais restait en arrière-plan. Ajouts : `pipeline/ci.py`
(runs GitHub Actions, déclenchement du workflow), gadget « Intégration continue » du tableau de bord
(`/api/ci`, `/api/ci/lancer`), `tests_platform/` (réponses GitHub simulées). Limite connue : jamais essayé
contre le vrai dépôt depuis le conteneur de développement (GitHub non joignable) ; à valider chez Molka.

