# Pipeline QA de bout en bout piloté par IA

Projet de synthèse — **Sujet 12**. Le pipeline transforme des exigences rédigées en
Markdown en cas de test (LLM), les exporte vers un outil de gestion de tests (Qase),
génère des tests automatisés (LLM), les exécute en intégration continue contre une API
conteneurisée et produit un rapport de synthèse chiffré.

```mermaid
flowchart LR
    R[requirements/*.md] -->|1. generate_cases<br/>Claude| C[cases/*.json]
    C -->|2. export_cases| Q[(Qase<br/>suites + cas)]
    C -->|3. generate_tests<br/>Claude| T[tests/generated/*.py]
    T -->|3b. contrôle<br/>compilation + collecte| T
    A[app/ API Flask + SQLite<br/>Docker] --- E
    T -->|4. pytest| E[reports/results.json<br/>coverage.json]
    E -->|5. mutmut| M[score de mutation]
    E --> RP[6. report.py<br/>report.html + metrics.json]
    M --> RP
    E -->|7. push_results| Q
    P[prompts/templates/*.md] -.-> R
    L[prompts/prompt_log.jsonl] -.journal.- C
```

## Démarrage rapide (sans clé API)

Prérequis : Python 3.10+ (3.12 conseillé), Git ; Docker facultatif.

```bash
git clone <url-du-depot> && cd QaMariem
python -m venv .venv
# Windows : .venv\Scripts\activate      Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
python run_demo.py
```

Le rapport est écrit dans `reports/report.html`. Sans clé API ni jeton Qase, les étapes
LLM et Qase sont ignorées proprement et le jeu de cas/tests versionné est utilisé.

| Commande | Effet |
|---|---|
| `python run_demo.py` | contrôle des tests, exécution + couverture, rapport (~10 s) |
| `python run_demo.py --mutation` | ajoute le score de mutation (~10 min) |
| `python run_demo.py --docker` | exécute les tests contre l'API dans Docker |
| `python run_demo.py --generate` | régénère cas et tests avec Claude (clé requise) |
| `python -m app` | lance l'API seule sur http://localhost:5000 |

Les mêmes étapes existent en cibles `make` (Linux/macOS/WSL) : `make demo`, `make test`,
`make mutation`, `make report`, `make test-docker`, `make generate`, `make export`.

## Configuration (fichier `.env` ou variables d'environnement)

Copier `.env.example` en `.env` (jamais versionné) :

| Variable | Usage | Défaut |
|---|---|---|
| `ANTHROPIC_API_KEY` | clé de l'API Claude pour les étapes 1 et 3 | — (étapes ignorées) |
| `ANTHROPIC_MODEL` | modèle utilisé | `claude-opus-5-5` |
| `ANTHROPIC_EFFORT` | niveau d'effort (`low` … `max`) | `medium` |
| `QASE_API_TOKEN` | jeton API Qase | — (export ignoré) |
| `QASE_PROJECT_CODE` | code du projet Qase (ex. `LIB`) | — |
| `BASE_URL` | cible des tests ; vide = API démarrée dans le processus pytest | vide |

## Structure du dépôt

```
app/                 Système sous test : API REST « Bibliothèque » (Flask + SQLite)
  rules.py           règles métier pures (validation, pénalités, limites)
  main.py            13 endpoints HTTP
requirements/        13 exigences REQ-01 … REQ-13 avec critères d'acceptation
docs/api.md          contrat d'API injecté dans les prompts
prompts/             templates versionnés + journal des appels LLM (voir prompts/README.md)
cases/               cas de test JSON produits par l'étape 1 (62 cas)
pipeline/
  common.py          appel Claude journalisé, chargement des templates
  generate_cases.py  1. exigences -> cas de test (avec validation + nouvelle tentative)
  export_cases.py    2. cas -> Qase (idempotent : une suite par exigence)
  generate_tests.py  3. cas -> tests pytest ; --check calcule le taux exécutable
  report.py          6. rapport HTML, metrics.json, résumé Markdown
  push_results.py    7. résultats -> run de test Qase
tests/conftest.py    fixtures (API locale ou BASE_URL), export de reports/results.json
tests/generated/     tests générés (un fichier par exigence, marqueur @pytest.mark.case)
.github/workflows/qa.yml   pipeline CI
Dockerfile, docker-compose.yml, Makefile, run_demo.py
```

## Système sous test

API de gestion de bibliothèque : livres, membres, emprunts, retours et pénalités.
Règles métier testées : ISBN de 13 chiffres unique, 1 à 50 exemplaires, 3 emprunts
actifs maximum, échéance à 14 jours, 0,50 € par jour de retard plafonné à 20 €,
emprunt bloqué au-delà de 10 € de pénalités, suppression interdite d'un livre emprunté.
Le détail est dans `docs/api.md` et `requirements/`.

## Métriques

| Métrique | Définition | Source |
|---|---|---|
| Taux de tests générés exécutables | fonctions de test collectées par pytest / fonctions générées | `generate_tests --check` |
| Taux de réussite | tests réussis / tests exécutés | `reports/results.json` |
| Couverture de code | lignes (et branches) de `app/` exécutées | pytest-cov |
| Score de mutation | mutants tués / mutants générés sur `app/rules.py` et `app/main.py` | mutmut 2 |
| Exigences validées | exigences dont tous les cas sont réussis | traçabilité |
| Cas automatisés | cas JSON reliés à au moins un test par `@pytest.mark.case` | traçabilité |

Résultats de référence (exécution locale du 21/11/2026, jeu versionné) :

| Métrique | Valeur |
|---|---|
| Cas de test / exécutions pytest | 62 cas / 76 exécutions (tests paramétrés) |
| Taux de réussite | 100 % (en processus et contre le conteneur Docker) |
| Tests générés exécutables | 100 % (62/62 fonctions, 13/13 fichiers) |
| Couverture lignes / branches | 97,4 % / 94,4 % |
| Score de mutation | 84,7 % (344 mutants tués sur 406) |
| Exigences entièrement validées | 13/13 |

Analyse des 62 mutants survivants (piste pour le rapport) : la majorité modifie le
texte des messages d'erreur (`"XX…XX"`), que les tests ne vérifient que partiellement ;
d'autres sont équivalents (ex. `days_late <= 0` → `< 0` donne la même pénalité nulle)
ou touchent des limites non spécifiées dans les exigences (longueur du nom, de l'email).
Ajouter ces critères aux exigences puis régénérer les tests est une itération naturelle
du pipeline. Liste complète : `python -m mutmut results` puis `python -m mutmut show <id>`.

## Intégration continue

`.github/workflows/qa.yml` s'exécute à chaque push / pull request et manuellement :

1. installation, génération LLM facultative (`workflow_dispatch` + secret) ;
2. export des cas vers Qase si `QASE_API_TOKEN` est défini ;
3. contrôle des tests générés ;
4. démarrage de l'API avec Docker Compose, tests de bout en bout contre le conteneur,
   puis tests en processus pour la couverture ;
5. tests de mutation ;
6. rapport (publié aussi dans le résumé du job GitHub) ;
7. publication des résultats dans un run Qase ;
8. archivage de `reports/` et du journal des prompts comme artefact `rapport-qa`.

Secrets du dépôt : `ANTHROPIC_API_KEY`, `QASE_API_TOKEN`.
Variables du dépôt : `QASE_PROJECT_CODE`, `ANTHROPIC_MODEL` (facultative).

## Reproductibilité

- Dépendances figées dans `requirements.txt` ; image Docker construite depuis `requirements-app.txt`.
- Base SQLite éphémère (fichier temporaire ou `tmpfs` Docker) : chaque exécution part d'un état vide.
- Tests indépendants : chaque test crée ses propres données (ISBN et emails uniques).
- Prompts versionnés et chaque appel LLM journalisé (modèle, version du template, empreinte, tokens).
- Le jeu de cas et de tests relu est versionné : la démo ne dépend ni du réseau ni d'une clé.

## Mettre en place Qase

1. Créer un compte sur https://app.qase.io puis un projet (ex. code `LIB`).
2. Générer un jeton : *Workspace settings → API tokens*.
3. Renseigner `QASE_API_TOKEN` et `QASE_PROJECT_CODE` dans `.env` (ou en secret/variable GitHub).
4. `python -m pipeline.export_cases` crée une suite par exigence et un cas par cas de test ;
   une seconde exécution met à jour les cas existants au lieu de les dupliquer.
5. Après les tests, `python -m pipeline.push_results` crée un run avec les résultats.
