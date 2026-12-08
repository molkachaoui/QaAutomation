# Raccourcis (Linux/macOS/WSL). Sous Windows sans make : python run_demo.py
PY ?= python
BASE_URL ?= http://localhost:5000

.PHONY: install ui api generate export check test test-docker mutation report push demo demo-full clean

install:            ## installe les dépendances
	$(PY) -m pip install -r requirements.txt

ui:                 ## interface web du pipeline sur le port 8000
	$(PY) -m ui

api:                ## lance l'API en local sur le port 5000
	$(PY) -m app

generate:           ## exigences -> cas -> tests via le LLM (ANTHROPIC_API_KEY)
	$(PY) -m pipeline.generate_cases
	$(PY) -m pipeline.generate_tests

export:             ## export des cas vers Qase (QASE_API_TOKEN)
	$(PY) -m pipeline.export_cases

check:              ## métrique « tests générés exécutables »
	$(PY) -m pipeline.generate_tests --check

test: check         ## tests + couverture, API en processus
	$(PY) -m pytest tests -q --cov=app --cov-branch --cov-report=json:reports/coverage.json --cov-report=term

test-docker:        ## tests contre l'API dans Docker
	docker compose up -d --build
	$(PY) -c "from run_demo import wait_health; wait_health('$(BASE_URL)')"
	BASE_URL=$(BASE_URL) $(PY) -m pytest tests -q; rc=$$?; docker compose down; exit $$rc

mutation:           ## score de mutation (long)
	rm -f .mutmut-cache
	-$(PY) -m mutmut run

report:             ## rapport HTML + metrics.json
	$(PY) -m pipeline.report

push:               ## publication des résultats dans Qase
	$(PY) -m pipeline.push_results

demo:               ## démo rapide en une commande
	$(PY) run_demo.py

demo-full:          ## démo complète : Docker + mutation
	$(PY) run_demo.py --docker --mutation

clean:
	rm -rf reports/*.json reports/*.html reports/*.xml reports/*.md .mutmut-cache .coverage html
