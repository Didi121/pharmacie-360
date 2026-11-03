# Journal de bord du projet — Pharmacie 360

> **Pourquoi ce fichier** : garder la mémoire du projet entre les sessions.
> Le modèle IA ne se souvient pas d'une session à l'autre — ce fichier, si.
> **Règle** : à chaque séance, ajouter une entrée en haut (date, ce qui a été fait,
> décisions, questions). Ne jamais effacer les anciennes entrées : l'historique fait foi.

---

## Séance du 2026-11-03 (nuit) — Phase 2 livrée ✅

**Ce qui a été fait** :
- API complète : `schemas.py` (Pydantic), `dependances.py` (jeton → utilisateur, rôles),
  routes auth / stock / ventes, branchées dans `main.py`.
- 17 tests d'API écrits et **verts** (API-01→17) — suite complète : `pytest` → 56 passed.
- `scripts/creer_compte.py` : création du premier compte (vérifié en conditions réelles).
- Scénario curl complet vérifié : connexion → jeton → ajout (201) → vente (stock décrémenté)
  → alerte automatique ; sans jeton → 401.

**Décisions techniques** :
- Doublon de compte → **409** via une exception dédiée (`NomUtilisateurDejaPris`).
- `base_donnees.py` relit `config.CHEMIN_BASE` à chaque appel → les tests redirigent
  la base vers un fichier temporaire sans toucher aux données réelles.

**Point de vigilance (à traiter plus tard)** : un avertissement de dépréciation
(`httpx` → `httpx2` dans starlette.testclient) apparaît dans les logs de test ;
sans impact aujourd'hui, à suivre lors d'une future mise à jour des dépendances.

**Prochaine étape** :
- Phase 3 — Client terminal (T3.1 → T3.7).

---

## Séance du 2026-11-03 (nuit) — Phase 1 livrée ✅

**Ce qui a été fait** :
- Cœur métier complet : `config.py`, `base_donnees.py`, `schema.sql` (5 tables),
  `securite.py` (bcrypt, JWT, rôles, audit), `stock.py`, `ventes.py`.
- 32 tests écrits et **verts** (SEC-01→10, STO-01→12, VEN-01→10) : `pytest` → 37 passed.
- `scripts/demo.py` : démonstration de bout en bout sur base temporaire (FCFA affiché : « 4 900 FCFA »).
- `serveur/main.py` : la base s'initialise automatiquement au démarrage (vérifié : `serveur/data/pharmacie.db` créée, `/api/sante` OK).

**Décisions techniques appliquées** :
- Montants en **unités mineures entières** (`*_min`), profil monnaie centralisé dans `config.py`.
- Ventes en **transaction unique** : stock insuffisant = rien n'est modifié (testé VEN-04/VEN-05).
- Doublons de panier agrégés avant vérification du stock (pas de stock négatif possible).

**Prochaine étape** :
- Phase 2 — API (T2.1 → T2.7).

---

## Séance du 2026-11-03 (soir) — Phase 0 livrée ✅

**Ce qui a été fait** :
- Vérification du dossier de préparation : 12/12 documents présents, rien ne manque.
- Phase 0 complète : arborescence du projet, environnement virtuel + dépendances,
  `.gitignore` / `.env.example` / `README` / `pyproject.toml`, dépôt git initialisé
  (premier commit), serveur minimal (route `/api/sante` : état + profil monnaie,
  page d'accueil provisoire).
- Serveur testé : `/api/sante` répond `{"etat":"ok","monnaie":{"code":"XOF","symbole":"FCFA","divisions":1}}`
  et la page d'accueil s'affiche. Serveur de test arrêté ensuite.
- Les documents de pilotage ont été copiés dans `pharmacie/` : **ce sont désormais les copies officielles** ;
  celles du dossier parent servent d'archive.

**Décisions prises** :
- Monnaie confirmée : FCFA (XOF) par défaut, euro/dollar possibles (3 valeurs dans `.env`).
- Suivi tenu dans `pharmacie/suivi-progression.md` (6/45 tâches terminées).

**Prochaine étape** :
- Phase 1 — Cœur métier (T1.1 → T1.7).

---

## Séance du 2026-11-03 — Préparation du projet

**Ce qui a été fait** : rédaction de l'ensemble des documents de préparation :
plan d'architecture, plan de tests, suivi de progression, règles du modèle,
guide de maintenance, dépannage, sécurité, glossaire, journal des versions.

**Décisions actées** (à ne pas remettre en question sans bonne raison) :
- Architecture **client-serveur** : un seul serveur, une seule base ; terminal, web et IA s'y connectent.
- **Cœur métier pur** (`serveur/core/`) séparé de l'API et des interfaces : testable et réutilisable.
- Interface terminal : **Textual** (cliquable à la souris, moderne).
- Interface mobile : **web responsive** servi par le serveur (pas de Textual dans le navigateur).
- Base : **SQLite** côté serveur uniquement ; montants **en entiers (unités mineures de la monnaie configurée)** ; dates en UTC.
- API : **FastAPI** ; sécurité : **bcrypt + jetons JWT** ; rôles : pharmacien / vendeur.
- Accès distant : **Tailscale** uniquement (jamais de port ouvert sur Internet).
- IA : interface abstraite, **Ollama local** d'abord, cloud en option (un seul fichier à changer).
- Interface et code commenté **en français** ; le modèle suit strictement `agent.md`.

**Questions en suspens** (à trancher avant/au fil des phases — voir `plan-pharmacie.md` §12) :
- [ ] Nom du projet (par défaut : `pharmacie`)
- [x] Monnaie d'affichage — **résolu le 2026-11-03** : FCFA (XOF) en priorité ; euro/dollar possibles plus tard via 3 valeurs de configuration (voir `plan-pharmacie.md` §5)
- [ ] Matériel serveur (PC de la pharmacie, ordinateur dédié, Raspberry Pi)
- [ ] Nombre d'utilisateurs simultanés attendu
- [ ] Rôles : `pharmacien` et `vendeur` suffisent-ils pour démarrer ?

**Prochaine étape** : Phase 0 — Socle du projet (tâches T0.1 → T0.6 dans `suivi-progression.md`).
Les documents de préparation seront copiés dans le dossier `pharmacie/` à la création.

---

## Modèle d'entrée (à copier-coller pour chaque séance)

```
## Séance du AAAA-MM-JJ — titre court

**Ce qui a été fait** :
- …

**Décisions prises** :
- …

**Problèmes rencontrés et solutions** :
- …

**Questions en suspens** :
- [ ] …

**Prochaine étape** :
- tâche suivante selon `suivi-progression.md`
```
