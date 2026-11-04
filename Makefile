# Commandes courtes du projet Pharmacie 360.
# Usage : make <cible>   (ex. : make test)
# Détail de chaque commande : GUIDE-MAINTENANCE.md
# ⚠ Les recettes utilisent des TABULATIONS (ne pas remplacer par des espaces).
# Certaines cibles (run, demo, terminal, sauvegarde) nécessitent les phases 1 à 6.

PY      := .venv/bin/python
PIP     := .venv/bin/pip
UVICORN := .venv/bin/uvicorn
PYTEST  := .venv/bin/pytest

.PHONY: setup run test demo terminal sauvegarde compte aide

setup:        # crée l'environnement virtuel et installe les dépendances
	python3 -m venv .venv
	$(PIP) install -r requirements.txt

run:          # lance le serveur (127.0.0.1 uniquement ; téléphone via Tailscale, GUIDE-MAINTENANCE §9)
	$(UVICORN) serveur.main:app --reload --host 127.0.0.1 --port 8000

test:         # exécute tous les tests (pytest)
	$(PYTEST)

demo:         # démonstration du cœur métier sur une base temporaire
	$(PY) -m scripts.demo

terminal:     # lance l'interface terminal cliquable (Textual)
	$(PY) -m client_terminal

sauvegarde:   # sauvegarde manuelle de la base (horodatée)
	bash scripts/sauvegarde.sh

compte:       # crée un compte : make compte NOM=dr.konate MDP=secret123 ROLE=pharmacien
	$(PY) -m scripts.creer_compte $(NOM) $(MDP) $(ROLE)

aide:         # liste les commandes disponibles
	@grep -E '^[a-zA-Z_-]+:' Makefile | grep '#' | sed 's/:[^#]*#/ ->/'
