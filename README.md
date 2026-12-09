# Pipeline QA de bout en bout piloté par IA

Projet de synthèse — **Sujet 12**. Une équipe d'**agents IA** (LLM gratuit : Groq ou Gemini)
transforme des exigences Markdown en cas de test, puis en tests automatisés exécutés en
intégration continue contre une API conteneurisée, analyse les échecs et rédige les rapports.
**Un humain valide à deux moments** : les cas de test avant qu'ils partent vers Qase et vers
la génération des tests, puis les rapports avant leur diffusion. Une **mémoire** conserve les
cas validés, les décisions humaines et les erreurs de l'IA, et alimente un **RAG**.

```mermaid
flowchart LR
    R[requirements/*.md] --> AN
    subgraph AGENTS [Agents IA : agents/]
        AN[1. Agent Analyste<br/>cas proposés]
        GE[4. Agent Générateur<br/>tests pytest + auto-correction]
        VE[6. Agent Vérificateur<br/>bug app ou test faux ?]
        RA[7. Agent Rapporteur<br/>rapport dev + synthèse QA]
    end
    AN --> PR[cases/proposed/]
    PR --> H1{{2. Validation humaine n°1<br/>accepter / modifier / rejeter}}
    H1 --> C[cases/*.json<br/>cas VALIDÉS]
    C -->|3. export_cases| Q[(Qase)]
    C --> GE --> TP[tests_proposed/<br/>code JAMAIS exécuté]
    TP --> HC{{4b. Validation humaine du code<br/>approuver / corriger / rejeter}}
    HC --> T[tests/generated/*.py]
    T -->|5. pytest, couverture,<br/>mutmut, CI| E[reports/results.json]
    A[app/ API Flask + SQLite<br/>Docker] --- E
    E --> VE --> V[reports/verdicts.json]
    V --> RA --> D[reports/drafts/]
    D --> H2{{8. Validation humaine n°2<br/>relire / corriger / approuver}}
    H2 --> PUB[reports/published/]
    E -->|9. push_results| Q
    subgraph MEM [Mémoire : memory/]
        M1[cas validés]
        M2[décisions humaines]
        M3[erreurs de l'IA]
    end
    H1 -.-> M1 & M2
    VE -.-> M3
    M1 -.RAG.-> AN
    M2 -.retours.-> AN
    M3 -.leçons.-> GE
```

## Architecture : avant / après

| | Pipeline linéaire (v1, 21/11) | Architecture multi-agents (v2, 08/12) |
|---|---|---|
| Génération des cas | `pipeline/generate_cases.py`, un appel LLM par exigence | **Agent Analyste** : même rôle + exemples retrouvés par **RAG** dans les cas déjà validés + motifs des rejets passés |
| Contrôle des cas | validation de structure JSON uniquement | structure JSON **+ validation humaine n°1** dans l'interface ; seuls les cas validés partent vers Qase |
| Génération des tests | un appel + une nouvelle tentative si le code ne compile pas | **Agent Générateur** : boucle d'auto-correction (compilation, marqueurs de cas, fixtures, imports, collecte pytest) + **leçons** tirées des erreurs passées |
| Exécution | pytest, couverture, mutmut, CI | identique : **outil déterministe**, pas d'IA |
| Analyse des échecs | aucune : un échec = un échec | **Agent Vérificateur** : bug de l'application ou test incorrect, règles puis LLM, arbitrage humain |
| Rapport | `report.py` (HTML des métriques) | conservé + **Agent Rapporteur** : rapport pour les développeurs et synthèse QA, **validation humaine n°2** |
| Mémoire | aucune | `memory/` : cas validés, décisions, erreurs de l'IA, ligne de base des tests |

Ce qui ne change pas : l'API sous test, les exigences, `pipeline/llm.py` (Groq / Gemini),
l'export Qase, la CI, `run_demo.py` utilisable **sans clé**. Les modules v1
`pipeline/generate_cases.py` et `generate_tests.py` restent disponibles pour comparaison.

Un « agent » est ici un rôle délimité : un prompt versionné, des entrées précises, une sortie
validée par le code et, pour le Générateur et le Vérificateur, des outils (compilateur, pytest,
règles). L'orchestration reste écrite en Python (`python -m agents …`) : pas de framework
d'agents, ce qui rend chaque décision traçable et la démo reproductible.

## Démarrage rapide (sans clé API)

Prérequis : Python 3.10+ (3.12 conseillé), Git ; Docker facultatif.

```bash
git clone <url-du-depot> && cd QaMariem
python -m venv .venv
# Windows : .venv\Scripts\activate      Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
python run_demo.py              # flux complet sur le jeu validé versionné
python run_demo.py --demo-bug   # même chose avec un bug injecté dans l'API
python -m ui                    # interface : http://127.0.0.1:8000
```

Sans clé API ni jeton Qase, les étapes LLM et Qase sont ignorées proprement : le Vérificateur
utilise ses règles déterministes et le Rapporteur un texte par défaut, chiffres compris.

| Commande | Effet |
|---|---|
| `python run_demo.py` | export CSV Testiny, contrôle des tests, **campagne RUN-XXX** (instantané figé, exécution + couverture, Vérificateur, rapport HTML), brouillons des rapports (~15 s) |
| `python -m pipeline.campaign run [--demo-bug]` | nouvelle campagne reproductible dans `data/executions/RUN-XXX/` |
| `python -m pipeline.campaign replay RUN-001` | **rejoue** une campagne : mêmes exigences, mêmes cas, même code de test, sans IA |
| `python -m pipeline.campaign compare RUN-001 RUN-002` | différences test par test (régressions, corrections) |
| `python -m pipeline.export_csv` | cas validés -> `reports/testiny_cases.csv` (import Testiny) |
| `python run_demo.py --demo-bug` | supprime le plafond de 20 € des pénalités (`QA_DEMO_BUG=fee_cap`) : le Vérificateur doit classer l'échec en « bug de l'application » |
| `python run_demo.py --mutation` | ajoute le score de mutation (~10 min) |
| `python run_demo.py --docker` | exécute les tests contre l'API dans Docker |
| `python run_demo.py --analyse` | Agent Analyste : nouvelles propositions de cas (clé requise), à valider ensuite |
| `python run_demo.py --generate` | Agent Générateur : tests des exigences validées dont les tests sont périmés (clé requise) |
| `python -m ui` | **interface web** sur http://127.0.0.1:8000 |
| `python -m app` | lance l'API seule sur http://localhost:5000 |

Les mêmes étapes existent en cibles `make` (Linux/macOS/WSL) : `make demo`, `make demo-bug`,
`make status`, `make analyse`, `make generate`, `make verify`, `make agents-report`, `make test`,
`make mutation`, `make report`, `make test-docker`, `make export`.

## Le flux des agents pas à pas

```bash
python -m agents status            # où en est chaque exigence, taux d'acceptation, taille de la mémoire
python -m agents analyse REQ-11    # 1. l'Analyste propose des cas -> cases/proposed/REQ-11.json
python -m ui                       # 2. page « Validation des cas » : accepter / modifier / rejeter, puis Publier
python -m pipeline.export_cases    # 3. seuls les cas validés (cases/REQ-11.json) partent vers Qase
python -m agents generate          # 4. le Générateur PROPOSE le code des tests -> tests_proposed/
python -m ui                       # 4b. page « Cas à valider » : approuver, corriger ou rejeter le code
                                   #     (ou : python -m agents approve-tests REQ-11 [--reject "motif"])
python -m pytest tests             # 5. exécution (outil déterministe)
python -m agents verify            # 6. le Vérificateur classe chaque échec
python -m agents report            # 7. le Rapporteur écrit les brouillons
python -m ui                       # 8. page « Rapports » : relire, corriger, approuver -> reports/published/
```

| Agent | Entrées | Sortie | Garde-fous |
|---|---|---|---|
| **Orchestrateur** (`agents/orchestrator.py`, `orchestrator.v1`) | message libre du testeur, exigences existantes | une action (analyser, générer, exécuter, rapports, état) | réponse JSON validée ; sans clé ou en cas d'échec, règles par mots-clés |
| **Analyste** (`agents/analyst.py`, `analyst.v2`) | exigence, contrat d'API, 4 cas validés similaires (RAG BM25), motifs des rejets/modifications passés | `cases/proposed/REQ-XX.json`, chaque cas « en attente » | schéma JSON validé (description, données de test, type positive/negative/boundary/validation) avec nouvelle tentative ; rien n'est publié sans humain |
| **Générateur** (`agents/test_writer.py`, `test_writer.v1`) | cas validés, contrat, fixtures, leçons de la mémoire | `tests_proposed/test_req_xx.py`, puis `tests/generated/` après **validation humaine du code** | jusqu'à 3 itérations de contrôles **statiques**, sans exécuter une seule ligne : compilation, un marqueur par cas, aucune URL en dur, pas de comparaison du texte des messages d'erreur, imports en liste blanche, appels interdits (`eval`, `exec`, `open`, `__import__`…), fixtures connues. Le code n'est importé par `pytest --collect-only` qu'après approbation humaine. Il ne corrige jamais un test d'après les résultats de l'application (ce serait masquer un bug) |
| **Vérificateur** (`agents/verifier.py`, `verifier.v1`) | test en échec, son code, le cas validé, l'exigence | `reports/verdicts.json` | règles d'abord (voir ci-dessous), LLM seulement pour les cas restants, arbitrage humain dans la page « Verdicts » |
| **Rapporteur** (`agents/reporter.py`, `reporter.v1`) | métriques, verdicts, statistiques de revue et du Générateur | `reports/drafts/` : `rapport_developpeurs.md`, `synthese_qa.md` | tous les chiffres et tableaux sont calculés par le code ; le LLM rédige seulement la synthèse et les recommandations |

Règles déterministes du Vérificateur (sans clé) :

| Situation | Verdict |
|---|---|
| erreur Python dans le test (`KeyError`, `TypeError`, fixture inconnue…) | test incorrect (erreur de code) |
| le code HTTP est bon mais le test compare le texte du message d'erreur (non spécifié, en français) | test incorrect (message inventé) |
| un test **inchangé** qui réussissait auparavant échoue sur une assertion (empreinte dans `memory/test_baseline.json`) | bug de l'application (régression) |
| autre | indéterminé : le LLM tranche s'il est configuré, sinon un humain |

Mémoire (`memory/`, versionnée, fichiers JSON Lines lisibles) :

| Fichier | Contenu | Utilisé par |
|---|---|---|
| `validated_cases.jsonl` | cas validés (jeu de référence + revues humaines) | RAG de l'Analyste |
| `decisions.jsonl` | chaque décision humaine : cas accepté / modifié (champs) / rejeté (motif), exigence publiée, verdict arbitré, rapport approuvé (modifié ou non) | métrique d'acceptation, retours à l'Analyste |
| `ai_errors.jsonl` | erreurs de l'IA détectées par le Vérificateur, avec la leçon à retenir | prompt du Générateur |
| `test_baseline.json` | empreinte du code de chaque test déjà vu réussir | règle de régression du Vérificateur |

## Interface web

```bash
python -m ui          # puis ouvrir http://127.0.0.1:8000
```

L'interface reprend la logique d'un assistant conversationnel :

- **Page d'entrée « Mes projets »** : une carte par projet (application testée, exigences, cas validés,
  taux de réussite de la dernière campagne, bugs, cas à valider) et une carte « + Nouveau projet ».
  Un clic sur un projet ouvre son tableau de bord ; « ← Tous les projets » ramène à l'entrée.
- **Menu d'un projet** (6 entrées) : Tableau de bord, Nouvelle analyse, **Scénarios** (onglets
  « Scénarios & traçabilité », « À valider », « Export Testiny »), Campagnes, **Rapports & anomalies**
  (onglets « Anomalies (verdicts) » et « Rapports »), puis les discussions du projet et, en « Avancé »,
  le Journal des prompts.
- **Tableau de bord QA** d'un projet, en gadgets comme un tableau de bord Jira / Xray, filtrable par
  exigence : 5 indicateurs (cas validés, taux de réussite, couverture du code, campagnes, bugs),
  statut d'exécution (anneau), tendance des campagnes, couverture des exigences (OK / NOK / non exécuté),
  anomalies classées par le Vérificateur, validation humaine, cas par type, agents IA et mémoire,
  campagnes récentes avec « Rejouer ».
- **Discussion** : on écrit librement (« Analyse REQ-11 », « Lance les tests avec le bug »,
  « Où en sont les exigences ? », « Rédige les rapports, plus court ») ou on part d'une suggestion.
  L'**Agent Orchestrateur** (`agents/orchestrator.py`, prompt `orchestrator.v1`) choisit l'action ;
  sans clé, des règles par mots-clés prennent le relais. Chaque agent répond dans le fil : les cas
  proposés s'acceptent, se modifient ou se rejettent dans le chat (validation n°1) et les brouillons
  de rapport s'y approuvent (validation n°2). À droite : exigences, journal des prompts de
  l'analyse, métriques, verdicts. Les discussions sont conservées dans `memory/sessions/`.
  Le nom affiché se règle avec `QA_USER_NAME` dans `.env`.

Détail des pages (certaines sont des onglets) :

| Page | Contenu |
|---|---|
| Campagnes | liste des campagnes RUN-XXX, lancement (avec ou sans bug injecté), **rejeu**, détail (commit, Python, dépendances, modèle, versions des prompts, empreintes des entrées, résultats, analyse IA des échecs, rapport HTML), **comparaison** de deux campagnes |
| Export Testiny | aperçu et contrôles des cas validés, téléchargement du CSV, instructions d'import Testiny |
| Pilotage (hors menu, `/pilotage`) | métriques, **flux des agents** (où en est chaque étape), lancement des étapes ou du pipeline complet (avec ou sans bug injecté), journal d'exécution en direct |
| Validation des cas | **validation humaine n°1** : pour chaque exigence, les cas proposés avec les exemples RAG utilisés ; accepter, modifier (titre, description, type, priorité, préconditions, données de test, étapes, résultat attendu) ou rejeter avec un motif, puis publier |
| Verdicts | classement de chaque échec par le Vérificateur, justification, reproduction ; **arbitrage humain** des indéterminés (avec leçon pour le Générateur) |
| Rapports | **validation humaine n°2** : aperçu et texte modifiable des deux rapports, approbation, demande d'une nouvelle version avec consigne ; liste des rapports publiés |
| Exigences & tests | traçabilité exigence → cas validés → fichier pytest → dernier résultat |
| Journal des prompts | chaque appel LLM (agent, version du prompt, modèle, tokens, durée) avec le détail |
| Métriques (hors menu, `/rapport`) | le rapport HTML de `pipeline/report.py`, aussi disponible dans chaque campagne |

L'interface orchestre les mêmes modules en sous-processus (une étape à la fois) : la ligne
de commande et la CI restent utilisables sans elle. Elle écoute uniquement en local
(127.0.0.1) ; le port se change avec `UI_PORT`.

## Configuration (fichier `.env` ou variables d'environnement)

Copier `.env.example` en `.env` (jamais versionné) :

| Variable | Usage | Défaut |
|---|---|---|
| `LLM_PROVIDER` | fournisseur LLM : `groq` ou `gemini` | `groq` |
| `GROQ_API_KEY` | clé gratuite Groq (étapes 1 et 3) | — (étapes ignorées) |
| `GEMINI_API_KEY` | clé gratuite Google AI Studio (si `LLM_PROVIDER=gemini`) | — |
| `LLM_MODEL` | remplace le modèle par défaut du fournisseur | `openai/gpt-oss-120b` / `gemini-2.5-flash` |
| `LLM_TEMPERATURE` | variabilité des réponses (basse = plus reproductible) | `0.2` |
| `QASE_API_TOKEN` | jeton API Qase | — (export ignoré) |
| `QASE_PROJECT_CODE` | code du projet Qase (ex. `LIB`) | — |
| `BASE_URL` | cible des tests ; vide = API démarrée dans le processus pytest | vide |

## Partie IA : un LLM gratuit derrière une couche d'abstraction

- **Fournisseurs** : Groq (défaut, modèles open source, offre gratuite) ou Google Gemini
  (offre gratuite d'AI Studio). Le choix se fait avec `LLM_PROVIDER`, sans toucher au code.
- **Couche d'abstraction** : `pipeline/llm.py` expose `complete(system, user, json_mode)`.
  Les agents ne connaissent pas le fournisseur ; en ajouter un (Mistral, Ollama local…)
  revient à écrire une classe de plus. Pas de SDK propriétaire : appels HTTP avec `requests`.
- **Groq** : si le modèle demandé n'existe pas pour la clé, un modèle disponible est choisi
  automatiquement ; si le mode JSON est refusé, l'appel est refait sans.
- **Quotas gratuits** : en cas de HTTP 429, l'appel attend puis réessaie automatiquement.
- **Reproductibilité** : température basse (0,2), prompts versionnés, et chaque appel est
  journalisé avec l'agent, le fournisseur, le modèle, la version du prompt et les tokens.

### Obtenir une clé gratuite

- **Groq** : créer un compte sur https://console.groq.com, menu *API Keys* → *Create API Key*.
- **Gemini** : se connecter avec un compte Google sur https://aistudio.google.com/apikey → *Create API key*.

Coller la clé dans `.env` (`GROQ_API_KEY=...` ou `LLM_PROVIDER=gemini` + `GEMINI_API_KEY=...`),
puis lancer `python -m agents analyse` (ou `python run_demo.py --analyse`).

## Structure du dépôt

```
app/                 Système sous test : API REST « Bibliothèque » (Flask + SQLite)
  rules.py           règles métier pures (validation, pénalités, limites)
  main.py            13 endpoints HTTP
  demo_bugs.py       bug injectable pour la démo du Vérificateur (désactivé par défaut)
requirements/        13 exigences REQ-01 … REQ-13 avec critères d'acceptation
docs/api.md          contrat d'API injecté dans les prompts
agents/              architecture multi-agents
  analyst.py         1. Agent Analyste (RAG sur les cas validés)
  workflow.py        2. validation humaine n°1 : statuts, publication, métrique d'acceptation
  test_writer.py     4. Agent Générateur (boucle d'auto-correction)
  verifier.py        6. Agent Vérificateur (règles + LLM)
  reporter.py        7. Agent Rapporteur + 8. validation humaine n°2
  memory.py, rag.py  mémoire (JSON Lines) et recherche BM25 sans dépendance
  __main__.py        orchestrateur : python -m agents status|analyse|approve|generate|verify|report|seed
cases/proposed/      propositions de l'Analyste, avec le statut de revue de chaque cas
cases/REQ-XX.json    cas VALIDÉS uniquement (62 cas de référence relus)
memory/              mémoire des agents (versionnée)
prompts/             templates versionnés + journal des appels LLM (voir prompts/README.md)
pipeline/
  llm.py             couche d'abstraction LLM : Groq (défaut) ou Gemini, en HTTP
  common.py          appel LLM journalisé, chargement des templates
  export_cases.py    3. cas validés -> Qase (idempotent : une suite par exigence)
  export_csv.py      3b. cas validés -> CSV pour l'import Testiny (contrôles avant export)
  campaign.py        campagnes RUN-XXX : instantané, exécution, rejeu, comparaison
  generate_tests.py  --check : taux de tests exécutables (v1 : génération linéaire)
  generate_cases.py  v1 : génération linéaire des cas (conservée pour comparaison)
  report.py          rapport HTML, metrics.json, résumé Markdown
  push_results.py    9. résultats -> run de test Qase
ui/                  interface web : projets, discussions avec les agents (sessions.py), validations, verdicts, rapports
projects/            un fichier par projet (système sous test)
tests/conftest.py    fixtures (API locale ou BASE_URL), export de reports/results.json
data/executions/     une campagne par dossier RUN-XXX (snapshot/, results.json, ai_analysis.json,
                     execution_metadata.json, report/)
tests_proposed/      code de test proposé par le Générateur, en attente de validation humaine (jamais exécuté)
tests/generated/     tests approuvés (un fichier par exigence, marqueur @pytest.mark.case) : seul code exécuté
.github/workflows/qa.yml   pipeline CI
Dockerfile, docker-compose.yml, Makefile, run_demo.py
```

## Système sous test

API de gestion de bibliothèque : livres, membres, emprunts, retours et pénalités.
Règles métier testées : ISBN de 13 chiffres unique, 1 à 50 exemplaires, 3 emprunts
actifs maximum, échéance à 14 jours, 0,50 € par jour de retard plafonné à 20 €,
emprunt bloqué au-delà de 10 € de pénalités, suppression interdite d'un livre emprunté.
Le détail est dans `docs/api.md` et `requirements/`.

### Second système sous test : application web User Management

`usermgmt/` est une petite application web (Flask, SQLite) : connexion, inscription, tableau de
bord, profil. `python -m usermgmt` la lance sur http://127.0.0.1:5001 (compte de test
`user@test.com` / `Test123!`). Sa description pour les agents est dans `docs/usermgmt.md`.
Ses 12 scripts automatisés Playwright (`automation/usermgmt/`, identifiants stables TC001 à TC012)
démarrent eux-mêmes l'application avec une base réinitialisée avant chaque test ; en cas d'échec,
ils enregistrent une capture d'écran et une trace Playwright.

Installation de Playwright (une fois) :

```
pip install -r requirements.txt
python -m playwright install chromium
python -m pytest automation -q          # PW_HEADED=1 pour voir le navigateur, PW_SLOWMO=300 pour ralentir
```

Bug de démonstration : `QA_DEMO_BUG=short_password` supprime le contrôle « 8 caractères minimum »
à l'inscription (le script TC008 échoue).

## Projets : plusieurs systèmes sous test

Chaque projet a ses exigences, ses cas, sa mémoire, ses campagnes et son tableau de bord
(`pipeline/projects.py`). Le projet historique « API Bibliothèque » garde ses dossiers à la racine ;
un nouveau projet vit dans `projects/<id>/`. Dans l'interface, **+ Nouveau projet** (barre latérale) :
nom, description, application cible, exigences collées ou importées (.txt, .md ; un titre « ## » par
exigence). Exemple prêt à l'emploi : `docs/exemples/exigences_user_management.md`. Un projet n'est
ni modifié ni supprimé depuis l'interface (les testeurs consultent).

Pour une application web, les scripts sont écrits par l'équipe : l'Agent Générateur ne produit pas
de code, il **propose l'association** « cas validé => scripts » (LLM, ou similarité de texte sans clé),
que le testeur corrige et approuve comme du code (`projects/<id>/mapping.json`). Les campagnes
exécutent alors les scripts Playwright et relient chaque résultat aux cas validés par cette association.
Pour un projet web, le **parcours est guidé dans le chat** : à la création, l'Analyste démarre seul ;
chaque « Publier » déclenche la proposition d'association ; chaque approbation lance un **essai en direct**
des scripts de l'exigence (durée, résultat par script, sortie pytest, sans créer de campagne) ; quand toutes
les exigences sont approuvées, la **campagne finale** se lance seule, puis le chat propose d'ouvrir le tableau
de bord et de rédiger les rapports. Champ facultatif « adresse de l'application » (`base_url`, transmis aux
tests comme `USERMGMT_URL` ; l'application doit tourner en mode test, `USERMGMT_TEST_MODE=1`).
En ligne de commande, `QA_PROJECT=<id>` choisit le projet (ex. `QA_PROJECT=portail-utilisateurs python -m pipeline.campaign run`).

## Intégration continue dans la plateforme

La CI (`.github/workflows/qa.yml`, GitHub Actions) fait partie de la solution, pas seulement du dépôt :
elle rejoue la chaîne (export des cas validés, tests de l'API, scripts Playwright de l'appli web,
couverture, mutation, campagne RUN-XXX, Vérificateur, rapport) et archive `reports/`. Le tableau de bord
affiche le gadget **Intégration continue** : derniers runs (statut, événement, commit, durée, lien) lus par
l'API GitHub à partir du remote `origin` (ou `GITHUB_REPO`), et le bouton **Lancer la CI** (déclenchement
`workflow_dispatch`). Dépôt public : rien à configurer ; dépôt privé ou bouton : `GITHUB_TOKEN` dans `.env`
(jeton limité à ce dépôt, permission « Actions : lecture et écriture », jamais commité). Tests du gadget :
`python -m pytest tests_platform -q`.

### Publication automatique (étape 6 → 7)

Avec `QA_AUTO_PUSH=1` dans `.env`, la validation humaine du code déclenche toute la suite sans geste
supplémentaire : la plateforme commit les seuls fichiers **approuvés** (`tests/generated/…`, `cases/REQ-XX.json`,
ou l'association et les cas d'un projet web) et les pousse sur `main` ; ce push démarre GitHub Actions.
Dans le chat guidé, la publication a lieu une fois, après la dernière exigence. Désactivée par défaut ; refuse
de publier hors de `main` ; ne touche à aucun autre fichier modifié ; un échec de push est affiché, le commit
reste local. Tests : `python -m pytest tests_platform -q`.

## Métriques

| Métrique | Définition | Source |
|---|---|---|
| Taux de tests générés exécutables | fonctions de test collectées par pytest / fonctions générées | `generate_tests --check` |
| Taux de réussite | tests réussis / tests exécutés | `reports/results.json` |
| Couverture de code | lignes (et branches) de `app/` exécutées | pytest-cov |
| Score de mutation | mutants tués / mutants générés sur `app/rules.py` et `app/main.py` | mutmut 2 |
| Exigences validées | exigences dont tous les cas sont réussis | traçabilité |
| Cas automatisés | cas JSON reliés à au moins un test par `@pytest.mark.case` | traçabilité |
| **Cas acceptés sans modification** | cas proposés par l'IA acceptés tels quels / cas relus par un humain (dernière décision par cas ; les validations automatiques `approve --all` sont exclues) | `memory/decisions.jsonl` |
| Classement des échecs | bugs de l'application / tests incorrects générés par l'IA / indéterminés | `reports/verdicts.json` |
| Itérations du Générateur | nombre moyen de passes d'auto-correction par fichier, fichiers sans problème résiduel | `reports/generator_stats.json` |

Résultats de référence (exécution locale du 21/11/2026, jeu versionné) :

| Métrique | Valeur |
|---|---|
| Cas de test / exécutions pytest | 62 cas / 76 exécutions (tests paramétrés) |
| Taux de réussite | 100 % (en processus et contre le conteneur Docker) |
| Tests générés exécutables | 100 % (62/62 fonctions, 13/13 fichiers) |
| Couverture lignes / branches | 97,4 % / 94,4 % |
| Score de mutation | 84,7 % (344 mutants tués sur 406) |
| Exigences entièrement validées | 13/13 |

Première génération réelle avec Groq (`openai/gpt-oss-120b`, 08/12/2026, pipeline v1) :
81 cas proposés pour 13 exigences ; tests générés pour REQ-01 à REQ-06 : **15 échecs sur 74
tests, tous dus à des tests incorrects** et aucun à un bug de l'application. Rejoués avec le
Vérificateur (`python -m agents verify --no-llm`), les règles en classent 14 sans LLM :
9 comparent le texte anglais d'un message d'erreur que l'API renvoie en français, 5 sont des
erreurs de code (ex. `KeyError: 'id'` après avoir recréé un livre déjà existant). Le dernier
(utilisation d'un attribut `api.client` inexistant) reste « indéterminé » pour un humain.
Ces leçons sont dans `memory/ai_errors.jsonl` et sont injectées dans le prompt du Générateur.
C'est la justification directe des agents Vérificateur et Générateur, et de la validation humaine.
Les 81 cas Groq sont conservés dans `cases/proposed/` comme propositions à relire.

Démonstration d'un vrai bug : `python run_demo.py --demo-bug` supprime le plafond de 20 € ;
le test `test_fee_capped_at_20` échoue et le Vérificateur le classe « bug de l'application »
(régression d'un test inchangé qui réussissait), avec les étapes de reproduction du cas validé.

Analyse des 62 mutants survivants (piste pour le rapport) : la majorité modifie le
texte des messages d'erreur (`"XX…XX"`), que les tests ne vérifient que partiellement ;
d'autres sont équivalents (ex. `days_late <= 0` → `< 0` donne la même pénalité nulle)
ou touchent des limites non spécifiées dans les exigences (longueur du nom, de l'email).
Ajouter ces critères aux exigences puis régénérer les tests est une itération naturelle
du pipeline. Liste complète : `python -m mutmut results` puis `python -m mutmut show <id>`.

## Intégration continue

`.github/workflows/qa.yml` s'exécute à chaque push / pull request et manuellement :

1. installation ; Agent Analyste facultatif (`workflow_dispatch`, case « analyse ») : ses
   propositions sont seulement archivées, la CI ne valide jamais de cas à la place d'un humain ;
2. export des cas **validés** vers Qase si `QASE_API_TOKEN` est défini ;
3. Agent Générateur facultatif (case « generate »), puis contrôle des tests générés ;
4. démarrage de l'API avec Docker Compose, tests de bout en bout contre le conteneur,
   puis tests en processus pour la couverture ;
5. tests de mutation ;
6. Agent Vérificateur (règles, et LLM si une clé est en secret) ;
7. rapport des métriques (publié aussi dans le résumé du job GitHub), puis brouillons de
   l'Agent Rapporteur ;
8. publication des résultats dans un run Qase ;
9. archivage de `reports/` (dont `verdicts.json` et `drafts/`), `cases/proposed/`, `memory/`
   et du journal des prompts comme artefact `rapport-qa`. La validation n°2 des rapports se
   fait ensuite dans l'interface.

Secrets du dépôt : `GROQ_API_KEY` (ou `GEMINI_API_KEY`), `QASE_API_TOKEN`.
Variables du dépôt : `QASE_PROJECT_CODE`, `LLM_PROVIDER`, `LLM_MODEL` (facultatives).

## Reproductibilité

- Dépendances figées dans `requirements.txt` ; image Docker construite depuis `requirements-app.txt`.
- Base SQLite éphémère (fichier temporaire ou `tmpfs` Docker) : chaque exécution part d'un état vide.
- Tests indépendants : chaque test crée ses propres données (ISBN et emails uniques).
- Prompts versionnés et chaque appel LLM journalisé (modèle, version du template, empreinte, tokens).
- Le jeu de cas et de tests relu est versionné : la démo ne dépend ni du réseau ni d'une clé.
- La mémoire des agents est versionnée ; chaque décision humaine y est horodatée.

## Mettre en place Qase

1. Créer un compte sur https://app.qase.io puis un projet (ex. code `LIB`).
2. Générer un jeton : *Workspace settings → API tokens*.
3. Renseigner `QASE_API_TOKEN` et `QASE_PROJECT_CODE` dans `.env` (ou en secret/variable GitHub).
4. `python -m pipeline.export_cases` crée une suite par exigence et un cas par cas de test **validé** ;
   une seconde exécution met à jour les cas existants au lieu de les dupliquer.
5. Après les tests, `python -m pipeline.push_results` crée un run avec les résultats.

## Cas de test : champs et export Testiny

Chaque cas validé contient : identifiant (`TC-REQ-11-04`, qui porte l'exigence d'origine),
titre, **description**, type (`positive`, `negative`, `boundary`, `validation`), priorité
(`high`, `medium`, `low`), préconditions, **données de test** (valeurs concrètes), étapes avec
résultat attendu, résultat global. Le **statut d'automatisation** est calculé : « Automatisé »
si un test approuvé de `tests/generated/` porte le marqueur `@pytest.mark.case` du cas.

L'export CSV (`python -m pipeline.export_csv` ou page « Export Testiny ») suit la documentation
officielle de Testiny : colonnes `folder`, `title`, `precondition`, `steps`, `expected_result`
reconnues à l'import, étapes une par ligne (paramètre *Steps Delimiter = newlines*), dossiers
`API Bibliothèque > REQ-XX …` séparés par `>`. Les colonnes `test_id`, `requirement_id`,
`description`, `test_data`, `priority`, `test_type`, `automation_status` s'associent à des
champs personnalisés Testiny (ou sont ignorées). Avant export, chaque cas est contrôlé
(champs obligatoires, identifiant unique, exigence existante, priorité et type valides,
étapes présentes, statut de validation humaine) ; un cas rejeté ou en attente n'est jamais exporté.

## Campagnes reproductibles

Une campagne `RUN-XXX` fige ses entrées avant de s'exécuter : copie des exigences, des cas
validés et du code de test approuvé dans `data/executions/RUN-XXX/snapshot/`, puis pytest est
lancé **sur cette copie**. Sont enregistrés : résultats (décidés par pytest, jamais par l'IA),
analyse IA des échecs, métriques et rapport HTML, commit Git, version de Python et des
dépendances, fournisseur et modèle IA, versions des prompts, empreintes des entrées, dates,
durée, bug de démonstration éventuel, environnement local ou CI.

**Rejouer** une campagne relance exactement le code de son instantané, sans appeler l'IA, et crée
une nouvelle campagne liée (`replay_of`) ; la page de comparaison montre test par test les
régressions et corrections, et indique si les entrées (exigences, cas, code, commit,
configuration) sont identiques. Régénérer des cas ou des tests avec l'IA reste une opération
séparée (agents Analyste et Générateur). Le code de sortie distingue une campagne réussie (0),
des échecs fonctionnels (1) et une erreur d'infrastructure (2).

