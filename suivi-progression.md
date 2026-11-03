# Suivi de progression — Pharmacie 360

> Le plan (`plan-pharmacie.md`) décliné en tâches **vérifiables et cochables**.
> Règle : on ne commence une tâche que si la précédente est cochée ;
> on ne passe à la phase suivante que si la case « Validation de phase » est cochée.
> Les tests cités renvoient à `plan-tests.md`.

---

## État global

| Phase | Nom | État |
|---|---|---|
| 0 | Socle du projet | ⬜ non commencée |
| 1 | Cœur métier (`serveur/core/`) | ⬜ non commencée |
| 2 | API (`serveur/api/`) | ⬜ non commencée |
| 3 | Client terminal (Textual) | ⬜ non commencée |
| 4 | Client web (mobile) | ⬜ non commencée |
| 5 | Assistant IA | ⬜ non commencée |
| 6 | Mise en service | ⬜ non commencée |

États possibles : ⬜ non commencée · 🔄 en cours · ✅ validée

---

## Phase 0 — Socle du projet

- [ ] **T0.1** Créer le dossier `pharmacie/` avec l'arborescence du plan (`serveur/`, `client-terminal/`, `tests/`, `scripts/`) — *vérif : l'arborescence correspond au plan*
- [ ] **T0.2** Créer l'environnement virtuel `.venv` et installer `requirements.txt` — *vérif : `.venv/bin/python -c "import fastapi, textual, httpx, bcrypt, jwt, dotenv"` ne produit aucune erreur*
- [ ] **T0.3** Créer `.gitignore`, `.env.example`, `README.md`, `pyproject.toml` — *vérif : les 4 fichiers existent ; le README contient présentation, installation, démarrage rapide et renvoi vers le plan ; `.gitignore` exclut `.env`, `*.db` et `.venv/`*
- [ ] **T0.4** `git init` + premier commit — *vérif : `git log` affiche au moins un commit*
- [ ] **T0.5** `serveur/main.py` minimal : route `GET /api/sante` (état + profil monnaie) + page d'accueil web provisoire — *vérif : le serveur démarre, API-01 passe*
- [ ] **T0.6** Validation de phase 0 — *vérif : le critère « ça marche si » du plan est vérifié (serveur qui démarre et répond)*

## Phase 1 — Cœur métier (`serveur/core/`)

- [ ] **T1.1** `config.py` + `base_donnees.py` + `schema.sql` (les 5 tables, WAL, clés étrangères, transactions) — *vérif : la base s'initialise sans erreur (exercé par tous les tests suivants)*
- [ ] **T1.2** `securite.py` : hachage bcrypt, création de compte, authentification, jetons JWT, rôles, journal — *vérif : tests SEC-01 à SEC-10 verts*
- [ ] **T1.3** `stock.py` : ajouter, modifier, supprimer, rechercher, alertes, réapprovisionnement — *vérif : tests STO-01 à STO-12 verts*
- [ ] **T1.4** `ventes.py` : vente transactionnelle, historique, statistiques — *vérif : tests VEN-01 à VEN-10 verts*
- [ ] **T1.5** `tests/conftest.py` (base temporaire isolée) + config pytest dans `pyproject.toml` — *vérif : `pytest` s'exécute depuis la racine sans erreur d'import*
- [ ] **T1.6** `scripts/demo.py` : démonstration de bout en bout sur base temporaire — *vérif : la démo s'exécute et raconte le scénario complet*
- [ ] **T1.7** Validation de phase 1 — *vérif : `pytest` 100 % vert (32 tests) + démo exécutée + commit*

## Phase 2 — API (`serveur/api/`)

- [ ] **T2.1** `schemas.py` : validation Pydantic de toutes les entrées — *vérif : API-12 vert (422 sur entrées invalides)*
- [ ] **T2.2** `dependances.py` : connexion BD, jeton → utilisateur courant, contrôle des rôles — *vérif : API-02 vert (401 sans jeton)*
- [ ] **T2.3** `routes/auth.py` : connexion + création de compte (pharmacien) — *vérif : API-03 à API-07 verts*
- [ ] **T2.4** `routes/stock.py` : CRUD médicaments, alertes, réapprovisionnement — *vérif : API-08 à API-11, API-16 verts*
- [ ] **T2.5** `routes/ventes.py` : ventes, historique, statistiques — *vérif : API-13 à API-15, API-17 verts*
- [ ] **T2.6** `scripts/creer_compte.py` : création du **premier** compte (amorçage) — *vérif : le script crée un compte avec lequel on se connecte*
- [ ] **T2.7** Validation de phase 2 — *vérif : `pytest` 100 % vert (49 tests) + scénario `curl` complet (connexion → ajout → vente → alerte) + commit*

## Phase 3 — Client terminal (`client-terminal/`)

- [ ] **T3.1** `main.py` : application Textual + navigation entre écrans — *vérif : TUI-01*
- [ ] **T3.2** `api_client.py` : client HTTP asynchrone vers l'API — *vérif : TUI-07 (jamais figé)*
- [ ] **T3.3** Écran connexion — *vérif : TUI-02*
- [ ] **T3.4** Écran accueil : menu cliquable — *vérif : TUI-05 (au moins sur cet écran)*
- [ ] **T3.5** Écran stock : tableau, recherche, alertes — *vérif : TUI-03, TUI-04*
- [ ] **T3.6** Écran caisse : panier + encaissement — *vérif : TUI-06*
- [ ] **T3.7** Validation de phase 3 — *vérif : TUI-01 à TUI-08 cochés + commit*

## Phase 4 — Client web (`serveur/web/`)

- [ ] **T4.1** `index.html` : structure mobile-first — *vérif : la page se charge (WEB-01)*
- [ ] **T4.2** `style.css` : design tactile, boutons larges — *vérif : WEB-06*
- [ ] **T4.3** `app.js` : appels `fetch` vers l'API, sans framework — *vérif : WEB-03 (données affichées)*
- [ ] **T4.4** Écrans : connexion, tableau de bord, stock, caisse — *vérif : WEB-02, WEB-04, WEB-05*
- [ ] **T4.5** Temps réel entre le terminal et le web — *vérif : WEB-07*
- [ ] **T4.6** Validation de phase 4 — *vérif : WEB-01 à WEB-07 cochés sur un vrai téléphone + commit*

## Phase 5 — Assistant IA (`serveur/services/`)

- [ ] **T5.1** `assistant.py` : interface abstraite + liste blanche de contexte (règles de confidentialité) — *vérif : IA-01, IA-03*
- [ ] **T5.2** Implémentation **Ollama** (modèle local) — *vérif : IA-02*
- [ ] **T5.3** Chat dans le terminal — *vérif : IA-04*
- [ ] **T5.4** Chat sur le web — *vérif : IA-05*
- [ ] **T5.5** Vérification de la remplaçabilité (Ollama → cloud en un fichier) — *vérif : IA-06*
- [ ] **T5.6** Validation de phase 5 — *vérif : IA-01 à IA-06 cochés + commit*

## Phase 6 — Mise en service

- [ ] **T6.1** Tailscale sur le PC et le téléphone — *vérif : SYS-01 (accès 4G, HTTPS vert)*
- [ ] **T6.2** `scripts/sauvegarde.sh` + tâche cron quotidienne — *vérif : SYS-03*
- [ ] **T6.3** `pharmacie.service` (systemd) : démarrage automatique — *vérif : SYS-02 (test après reboot)*
- [ ] **T6.4** Restauration d'une sauvegarde testée — *vérif : SYS-04*
- [ ] **T6.5** Comptes réels créés + secret `.env` fort + `scripts/reinitialiser_mot_de_passe.py` — *vérif : SYS-05, SYS-06, et le script réinitialise un mot de passe*
- [ ] **T6.6** Validation de phase 6 — *vérif : SYS-01 à SYS-06 cochés + commit final*

---

## Règles de suivi

1. **Qui coche ?** L'utilisateur (après vérification) ou le modèle (uniquement si la vérification a été exécutée sous ses yeux).
2. **Une case cochée sans vérification n'a aucune valeur** — la colonne « vérif » dit comment prouver.
3. **Git suit le travail** : le message de commit reprend l'identifiant de la tâche (ex. `T1.3 stock.py`).
4. **En cas d'imprévu** (bug, choix à faire) : on le note ici sous la tâche concernée et on en discute avant de continuer.
5. **À chaque session** : relire ce fichier, cocher ce qui est fait, annoncer la tâche suivante.

### Bilan des tâches

- Total : **45 tâches** (T0.1 → T6.6)
- Terminées : **0/45**
- Tests vérifiés : **0/76** (voir `plan-tests.md`)
