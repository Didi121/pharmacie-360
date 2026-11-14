# Plan — Gestion de pharmacie "360" (Python)

> Document de référence du projet. Toute décision technique y est consignée.
> Version : 1.0 — novembre 2026

---

## 1. Objectif

Construire une application de gestion de pharmacie **simple, légère, robuste et évolutive**,
successeur moderne de Cryptoterm (logiciel terminal de l'époque DOS) :

- **Rapide** : interface terminal instantanée sur le PC de la pharmacie.
- **Accessible partout** : téléphone, tablette ou autre système via le navigateur (gestion 360).
- **Sécurisée** : données de santé = données sensibles.
- **Évolutive** : connectable à un modèle d'IA (assistant) via API, sans réécrire le code.
- **Pédagogique** : conçue pour un développeur novice, code commenté en français.

Livres de référence (dossier `~/Bureau/py`) :
- *Learn Python the Hard Way* → bases du langage
- *Coding Projects in Python* → projets pratiques
- *Clean Code in Python* → architecture et bonnes pratiques
- *Fluent Python* → perfectionnement (lecture conseillée plus tard)

Documents d'accompagnement (même dossier) :
- `plan-tests.md` → inventaire des 76 tests (SEC, STO, VEN, API, TUI, WEB, IA, SYS)
- `suivi-progression.md` → les 45 tâches cochables, phase par phase, avec leur vérification
- `agent.md` → règles de conduite du modèle (anti-dérive), à relire à chaque session
- `GUIDE-MAINTENANCE.md` → exploitation au quotidien (démarrage, sauvegardes, restauration, comptes)
- `DEPANNAGE.md` → symptômes, causes probables et solutions
- `SECURITE.md` → secrets, règles permanentes, conduite en cas d'incident
- `CHANGELOG.md` → journal des versions livrées
- `JOURNAL-PROJET.md` → journal de bord des décisions entre sessions
- `GLOSSAIRE.md` → les termes du projet expliqués simplement
- `Makefile` → commandes courtes (`make test`, `make run`, `make sauvegarde`…)
- `tableau-de-bord.html` → vue visuelle interactive du suivi (45 tâches, 76 tests), à ouvrir dans un navigateur

---

## 2. Architecture générale : client-serveur

**Principe fondateur** : un seul serveur ("le cerveau") détient les données.
Tous les appareils s'y connectent ; personne ne touche jamais la base directement.

```
                 ┌───────────────────────┐
   PC pharmacie  │   client_terminal     │  interface terminal cliquable (Textual)
                 └──────────┬────────────┘
                            │ HTTP/HTTPS (API)
   Téléphone /    ┌──────────▼────────────┐
   tablette       │   client-web          │  pages web tactiles (HTML/CSS/JS)
                 └──────────┬────────────┘
                            │ HTTP/HTTPS (API)
                 ┌──────────▼────────────┐
   (plus tard)   │   assistant IA        │  modèle local (Ollama) ou cloud
                 └──────────┬────────────┘
                            │ HTTP (API dédiée)
                 ┌──────────▼────────────┐
                 │        SERVEUR        │  FastAPI
                 │  api/  ──►  core/     │  logique métier pure
                 │            │          │
                 │            ▼          │
                 │      SQLite (WAL)     │  base unique + sauvegardes
                 └───────────────────────┘
```

**Pourquoi ce découpage ?**
- Un seul point de vérité : le stock modifié au PC apparaît instantanément sur le téléphone.
- La logique métier (`core/`) ne connaît ni l'écran, ni le réseau, ni le navigateur :
  elle est **testable, réutilisable et interchangeable** (ajouter une nouvelle interface
  ne touche jamais à la logique).
- Le modèle IA n'a accès qu'à ce qu'on choisit de lui donner.

---

## 3. Arborescence complète du projet

Le projet vivra dans `~/Bureau/py/pharmacie/` :

```
pharmacie/
├── README.md                  # présentation, démarrage rapide
├── plan.md                    # copie de ce document
├── requirements.txt           # dépendances (liste ci-dessous)
├── .env.example               # modèle de configuration (secrets)
├── .gitignore                 # exclut .venv/, *.db, .env, __pycache__/
│
├── serveur/                   # LE CERVEAU — tourne sur le PC de la pharmacie
│   ├── __init__.py
│   ├── main.py                # app FastAPI : monte /api puis les fichiers web
│   ├── core/                  # logique métier PURE (aucune dépendance web)
│   │   ├── __init__.py
│   │   ├── config.py          # lit .env / variables d'environnement
│   │   ├── base_donnees.py    # connexion SQLite (WAL, clés étrangères)
│   │   ├── schema.sql         # création des tables
│   │   ├── securite.py        # hachage bcrypt, jetons JWT, rôles
│   │   ├── stock.py           # CRUD médicaments + alertes de stock
│   │   └── ventes.py          # panier, vente (transaction), historique
│   ├── api/                   # porte d'entrée UNIQUE pour tous les appareils
│   │   ├── __init__.py
│   │   ├── dependances.py     # extrait l'utilisateur courant du jeton
│   │   ├── schemas.py         # modèles Pydantic (validation des entrées)
│   │   └── routes/
│   │       ├── __init__.py
│   │       ├── auth.py        # connexion, création de comptes
│   │       ├── stock.py       # médicaments, alertes
│   │       └── ventes.py      # ventes, historique, statistiques
│   ├── services/
│   │   ├── __init__.py
│   │   └── assistant.py       # interface abstraite du modèle IA (phase E)
│   ├── data/                  # ⚠ créée à l'exécution, JAMAIS versionnée (git)
│   │   ├── pharmacie.db       # base SQLite (une seule copie, côté serveur)
│   │   └── sauvegardes/       # copies horodatées automatiques
│   └── web/                   # client web (téléphone / tablette)
│       ├── index.html         # page unique, responsive mobile-first
│       ├── style.css
│       └── app.js             # JavaScript simple (fetch), sans framework
│
├── client_terminal/           # interface PC : moderne, cliquable, rapide
│   ├── __init__.py
│   ├── __main__.py            # permet : python -m client_terminal
│   ├── main.py                # application Textual
│   ├── api_client.py          # client HTTP asynchrone (httpx) vers l'API
│   ├── ecrans/
│   │   ├── __init__.py
│   │   ├── connexion.py       # écran de connexion
│   │   ├── accueil.py         # menu principal cliquable
│   │   ├── stock.py           # tableau du stock, recherche, alertes
│   │   └── vente.py           # caisse : panier + encaissement
│   └── widgets/
│       └── __init__.py        # composants réutilisables
│
├── tests/                     # tests de la logique et de l'API
│   ├── conftest.py            # base de test temporaire et isolée
│   ├── test_securite.py
│   ├── test_stock.py
│   ├── test_ventes.py
│   └── test_api.py
│
└── scripts/
    ├── __init__.py                 # permet « python -m scripts.… »
    ├── sauvegarde.sh               # sauvegarde manuelle/automatique (cron)
    ├── pharmacie.service           # démarrage automatique du serveur (systemd)
    ├── creer_compte.py             # création du premier compte (amorçage, phase 2)
    ├── reinitialiser_mot_de_passe.py  # réinitialisation d'un mot de passe perdu (phase 6)
    └── demo.py                     # démonstration du cœur métier (base temporaire)
```

> **Note (revue 2026-11-04)** : l'arborescence ci-dessus est le **squelette initial**.
> Le projet a grandi depuis (routes `commandes`/`partenaires`/`journal`/`assistant`,
> modules `core/` `facturation`/`commandes`/`partenaires`, écrans terminal `produits`/
> `assistant`, scripts `importer_bdpm`/`suggestion_journaliere`/`verifier_*`,
> `tableau-de-bord.html`) — tout est consigné au §14. La liste exacte des fichiers :
> `find serveur client_terminal scripts -type f`.

---

## 4. Choix techniques

| Besoin | Choix | Justification |
|---|---|---|
| Langage | Python **3.11+** (3.12 recommandé) | Moderne, lisible, idéal pour débuter |
| API | **FastAPI** + uvicorn | Léger, rapide, validation automatique des entrées |
| Interface terminal | **Textual** | CLI moderne **cliquable à la souris**, boutons, tableaux, thèmes, très actif |
| Interface mobile | HTML/CSS/JS **sans framework** | Léger, zéro dépendance, chargé instantanément |
| Base de données | **SQLite** (module stdlib) | Zéro installation, un seul fichier, largement suffisant pour une pharmacie |
| Mots de passe | **bcrypt** | Hachage lent = résistant aux attaques par dictionnaire |
| Sessions | **PyJWT** (jetons signés) + table **`sessions`** côté serveur | Chaque jeton porte un `jti` dont la ligne en base permet révocation et contrôle d'inactivité |
| Appels HTTP | **httpx** | Client moderne, synchrone + asynchrone |
| Configuration | `python-dotenv` + fichier `.env` | Secrets jamais versionnés dans git |
| Tests | **pytest** (+ TestClient FastAPI) | Garantit la robustesse à chaque évolution |
| Accès distant | **Tailscale** | VPN gratuit, chiffré de bout en bout, configuration minimale |
| Modèle IA (phase E) | **Ollama** (local) puis option cloud | Données de santé restent sur la machine ; gratuit |

### `requirements.txt` prévu

```
fastapi>=0.115
uvicorn[standard]>=0.34
textual>=1.0
httpx>=0.27
bcrypt>=4.2
PyJWT>=2.9
python-dotenv>=1.0
pytest>=8.3
```

### Règle de légèreté
On n'ajoute une dépendance que si elle apporte une vraie valeur :
- interface terminal riche → Textual (oui)
- sécurité correcte → bcrypt, PyJWT (oui)
- base de données → **non**, `sqlite3` est dans la stdlib.

---

## 5. Modèle de données (SQLite)

Deux décisions importantes, motivées par la robustesse :

1. **Les montants sont stockés en entiers, en « unités mineures » de la monnaie**
   (la plus petite unité utilisable) — jamais en nombres à virgule flottante,
   pour éviter toute erreur d'arrondi sur les prix et totaux.
   - **FCFA (XOF), monnaie par défaut** : 1 unité mineure = 1 FCFA (divisions = 1)
     → 2 500 FCFA est stocké `2500`.
   - **Euro / dollar (plus tard)** : 1 unité mineure = 1 centime (divisions = 100)
     → 25,00 € est stocké `2500`.
   La monnaie se règle dans `.env` : `PHARMACIE_MONNAIE=XOF`,
   `PHARMACIE_SYMBOLE_MONNAIE=FCFA`, `PHARMACIE_DIVISIONS=1`. Passer à l'euro ou au
   dollar = changer 3 valeurs, **sans toucher aux données ni au code**. Les clients
   reçoivent le profil monnaie via `GET /api/sante` et affichent tous de la même façon.
2. **Les dates sont stockées en UTC** ; la conversion en heure locale se fait à l'affichage.

```sql
PRAGMA journal_mode=WAL;      -- lectures et écritures simultanées sans blocage
PRAGMA foreign_keys=ON;       -- intégrité des relations

CREATE TABLE IF NOT EXISTS utilisateurs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur   TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT NOT NULL,                 -- jamais le mot de passe en clair
    role              TEXT NOT NULL CHECK (role IN ('pharmacien', 'vendeur', 'caissier')),
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS medicaments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT NOT NULL UNIQUE,               -- code CIP ou référence interne
    nom          TEXT NOT NULL,
    dosage       TEXT NOT NULL DEFAULT '',
    forme        TEXT NOT NULL DEFAULT '',           -- comprimé, sirop, gel...
    prix_achat_min  INTEGER NOT NULL DEFAULT 0,      -- unités mineures (1 FCFA = 1 ; 1 € = 100)
    prix_vente_min  INTEGER NOT NULL DEFAULT 0,      -- unités mineures
    stock        INTEGER NOT NULL DEFAULT 0,
    seuil_alerte INTEGER NOT NULL DEFAULT 5,         -- alerte si stock <= seuil
    cree_le      TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ventes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
    total_min      INTEGER NOT NULL DEFAULT 0,       -- unités mineures
    cree_le        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS lignes_vente (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    vente_id           INTEGER NOT NULL REFERENCES ventes(id) ON DELETE CASCADE,
    medicament_id      INTEGER NOT NULL REFERENCES medicaments(id),
    quantite           INTEGER NOT NULL CHECK (quantite > 0),
    prix_unitaire_min   INTEGER NOT NULL            -- unités mineures
);

CREATE TABLE IF NOT EXISTS journal (                   -- piste d'audit
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER REFERENCES utilisateurs(id),
    action         TEXT NOT NULL,
    details        TEXT NOT NULL DEFAULT '',
    cree_le        TEXT NOT NULL DEFAULT (datetime('now'))
);
```

**Règles métier (implémentées et testées dans `core/`)** :
- Une vente décrémente le stock **dans une transaction** : si un article manque, tout est annulé.
- Stock jamais négatif ; quantité saisie toujours validée (> 0, entier).
- Toute action sensible (connexion, vente, modification de stock) est consignée dans `journal`.
- Un médicament dont le stock passe sous le seuil apparaît dans les **alertes**.

> **Note (revue 2026-11-04)** : le bloc ci-dessus est le **socle initial**. Le schéma
> complet et à jour — tables `fournisseurs`, `clients`, `commandes`/`lignes_commande`,
> `factures`, `avoirs`, `compteurs`, colonnes de traçabilité (`numero_lot`,
> `date_peremption`, `controle`, `tva_taux`, `dci`, `statut`…) et triggers d'audit
> append-only — vit dans `serveur/core/schema.sql`, qui **fait foi**. Les évolutions
> sont consignées au §14.

---

## 6. API — point d'accès unique

Tous les échanges passent par **JSON** sur HTTP(S). Authentification par en-tête
`Authorization: Bearer <jeton>`.

| Méthode | Route | Rôle | Description |
|---|---|---|---|
| GET | `/health` | public | État du serveur (alias de `/api/sante` pour les outils de surveillance) |
| POST | `/api/auth/connexion` | public | Connexion → renvoie un jeton (protégée contre la force brute : 429) |
| POST | `/api/auth/deconnexion` | connecté | Déconnexion → révoque la session courante côté serveur |
| POST | `/api/auth/comptes` | permission `gerer_acces` | Créer un compte utilisateur |
| GET | `/api/auth/comptes` | permission `gerer_acces` | Lister les comptes (jamais les mots de passe) |
| POST | `/api/auth/mot_de_passe` | connecté | Changer SON mot de passe |
| POST | `/api/auth/comptes/{id}/mot_de_passe` | permission `gerer_acces` | Réinitialiser un mot de passe |
| GET | `/api/medicaments` | connecté | Liste + recherche (`?recherche=`) |
| POST | `/api/medicaments` | pharmacien | Ajouter un médicament |
| PUT | `/api/medicaments/{id}` | permission `modifier_produit` | Modifier la fiche. Le stock, le lot et la péremption ne se règlent pas ici (entrée, réception ou inventaire) |
| DELETE | `/api/medicaments/{id}` | pharmacien | Supprimer |
| GET | `/api/alertes` | connecté | Médicaments sous le seuil |
| GET | `/api/peremptions` | connecté | Péremptions (90 jours) |
| POST | `/api/inventaire` | pharmacien | Enregistrer un inventaire (stocks comptés → écarts journalisés) |
| GET/POST/PUT/DELETE | `/api/fournisseurs` | GET connecté, écritures pharmacien | Fiches fournisseurs |
| GET/DELETE | `/api/clients` | pharmacien | Fiches clients |
| POST | `/api/ventes` | connecté | Enregistrer une vente (panier, mode de paiement, client, facture interne) |
| GET | `/api/ventes` | pharmacien | Historique des ventes |
| GET | `/api/ventes/{id}` | pharmacien | Détail d'une vente (facture, avoir, client, lignes) |
| POST | `/api/ventes/{id}/annuler` | pharmacien | Annuler une vente (retour : avoir créé, stock restauré) |
| GET | `/api/analyses/ventes` | module ventes | Analyse des ventes : filtres (période, produit, client, mode de paiement, opérateur), totaux et regroupements |
| GET | `/api/export/ventes` | pharmacien | Export CSV enrichi des ventes (mêmes filtres que l'analyse) |
| GET | `/api/stats` | pharmacien | Chiffres du tableau de bord |
| GET | `/api/rapport-caisse` | module caisse ou tableau | Rapport de caisse du jour (encaissements par mode de paiement + annulations) |
| GET | `/api/journal` | module journal | Journal d'audit (filtrable par auteur/action, paginé : `limite` + `decalage`) |
| POST | `/api/assistant/chat` | connecté | Question au modèle IA (phase E) |
| POST | `/api/auth/comptes/{id}/activation` | permission `gerer_acces` | Activer / désactiver un compte (sessions révoquées ; le dernier pharmacien actif est protégé) |
| POST | `/api/auth/comptes/{id}/modules` | permission `gerer_acces` | Définir les modules (menus) d'un compte — liste explicite, vide = aucun menu |
| POST | `/api/auth/comptes/{id}/permissions` | permission `gerer_acces` | Définir les opérations autorisées — liste explicite, vide = aucune opération |
| GET | `/api/suggestions` | module commandes | Suggestion de commande de fin de journée |
| GET/POST/DELETE | `/api/commandes` | permissions `creer_commande` | Commandes fournisseurs (brouillon → envoyée → reçue) |
| POST | `/api/commandes/{id}/statut` | permissions `envoyer`/`recevoir` | Faire avancer une commande. Le statut « reçue » **n'entre pas** le stock |
| POST | `/api/commandes/{id}/receptionner` | permission `recevoir_commande` | Seule cette action entre le stock : quantités réelles, lot et péremption par ligne |
| GET | `/api/export/commandes/{id}` · `/api/export/suggestions` | module commandes | Exports CSV |

**Règles d'API** :
- Entrées validées par des modèles **Pydantic** avant de toucher au code métier.
- Sans jeton valide → `401` ; sans le bon rôle → `403`.
- Messages d'erreur **en français**, clairs et sans fuite d'information technique.
- L'API est la **seule** porte d'entrée : ni le client terminal, ni le client web ne
  touchent à SQLite directement.

---

## 7. Sécurité

Les données de santé imposent une discipline stricte :

| Menace | Parade |
|---|---|
| Vol de mot de passe | hachage **bcrypt** ; jamais stocké en clair |
| Session volée | jetons **JWT signés** avec expiration (12 h), secret dans `.env`, **table `sessions`** : chaque jeton porte un `jti` révocable à la déconnexion / au changement de mot de passe / à la désactivation, et l'inactivité est jugée par le serveur (`derniere_activite`, 15 min) ; le jeton web vit en `sessionStorage` (il meurt avec l'onglet) |
| Accès non autorisé | **rôles** : `pharmacien` / `assistant` / `vendeur` / `caissier` avec des préréglages de modules et de permissions, remplacés par des listes explicites cochables par compte (appliquées à tous les rôles) ; une seule permission d'administration : `gerer_acces` |
| Espionnage réseau | **HTTPS** partout (assuré par Tailscale à distance) |
| Intrusion silencieuse | **journal d'audit** : qui a fait quoi, quand |
| Perte de données | **sauvegardes automatiques** quotidiennes + avant chaque mise à jour |
| Fuite vers l'IA | l'assistant ne reçoit **que** la question posée + un contexte explicitement autorisé |

Règles d'hygiène :
- `.env` (secrets) et `data/` (base) **jamais** versionnés dans git.
- Le port 8000 n'est **jamais** ouvert directement sur Internet : on passe par Tailscale.
- Tout est commenté pour que le propriétaire comprenne sa propre sécurité.

---

## 8. Phases de réalisation

Chaque phase se termine par des tests qui passent et un **commit git**. On ne passe à la
phase suivante qu'après validation ensemble.

### Phase 0 — Socle du projet
- Créer `pharmacie/`, `venv`, `git init`, `requirements.txt`, `.gitignore`, `.env.example`, `README.md`.
- `serveur/main.py` minimal (page d'accueil + route `/api/sante` : état du serveur + profil monnaie).
- **Ça marche si** : `uvicorn serveur.main:app --reload` démarre et répond.

### Phase 1 — Cœur métier (`serveur/core/`) — la base de tout
- `base_donnees.py` (connexion SQLite, WAL, clés étrangères), `schema.sql`.
- `securite.py` : création de compte, connexion, hachage bcrypt, rôles, jetons JWT.
- `stock.py` : ajouter/modifier/supprimer/rechercher, réapprovisionner, alertes.
- `ventes.py` : enregistrer une vente (transaction + décrément du stock), historique.
- Tests : `test_securite.py`, `test_stock.py`, `test_ventes.py` (base temporaire isolée).
- **Ça marche si** : `pytest` est vert ; un petit script de démonstration gère stock et ventes de bout en bout.

### Phase 2 — API (`serveur/api/`)
- `schemas.py` (validation Pydantic), `dependances.py` (jeton → utilisateur courant).
- Routes auth / stock / ventes / alertes / stats, avec rôles et journal d'audit.
- Tests : `test_api.py` (TestClient : connexion, 401/403, vente complète).
- **Ça marche si** : `pytest` est vert ; un `curl` permet de se connecter, lister le stock, vendre ; sans jeton → 401.

### Phase 3 — Client terminal (`client_terminal/`) — le PC de la pharmacie
- App **Textual** : écrans connexion → accueil → stock → caisse.
- **Cliquable à la souris** (boutons, tableau triable) + navigation clavier.
- `api_client.py` : appels HTTP **asynchrones** (l'interface ne se fige jamais).
- **Ça marche si** : on se connecte au PC, on voit le stock, on vend ; les données sont identiques à celles vues ensuite sur le téléphone.

### Phase 4 — Client web (`serveur/web/`) — téléphone et tablette
- Page unique **mobile-first** : connexion, tableau de bord, stock, caisse.
- JavaScript simple (`fetch`), gros boutons tactiles, affichage des prix en monnaie locale.
- Servi par FastAPI à la racine (`/`), l'API restant sous `/api/`.
- **Ça marche si** : sur le même Wi-Fi, le téléphone ouvre `http://<IP-du-PC>:8000` et tout fonctionne au doigt.

### Phase 5 — Assistant IA (`serveur/services/`)
- `assistant.py` : **interface abstraite** `Assistant` → le reste du code ne sait pas quel modèle répond.
- Première implémentation : **Ollama** (modèle local, gratuit, données privées).
- Seconde implémentation (optionnelle) : modèle cloud (OpenAI/Claude/Mistral) — un seul fichier à changer.
- Écrans de chat ajoutés au terminal et au web.
- **Règles de confidentialité** : seules la question et une liste de médicaments (sans prix ni données personnelles) partent vers le modèle.
- **Ça marche si** : poser une question ("quel sirop contre la toux avons-nous ?") produit une réponse utile sans aucune donnée sensible envoyée.

### Phase 6 — Mise en service et accès partout
- **Tailscale** sur le PC et le téléphone → accès distant chiffré : `https://<machine>.ts.net`.
- Sauvegarde automatique : `scripts/sauvegarde.sh` + tâche cron quotidienne.
- Démarrage automatique du serveur : unité systemd `pharmacie.service`.
- Activation du journal d'audit, création des comptes réels, changement du secret.
- **Ça marche si** : on accède depuis la 4G ; après redémarrage du PC tout se relance seul ; une sauvegarde datée existe chaque jour.

---

## 9. Conventions de code

- **Noms** : modules et fonctions en `snake_case`, classes en `PascalCase` (PEP 8).
- **Français** pour le domaine métier (`ajouter_medicament`, `enregistrer_vente`) ;
  anglais pour les mots techniques imposés (routes, classes Textual).
- **Types** : annotations de type partout (aide à éviter les bugs et documente le code).
- **Erreurs** : exceptions métier dédiées avec messages en français
  (`ErreurStock`, `ErreurAuthentification`) — jamais de message brut de base de données.
- **Tests** : chaque fonction métier est testée ; on n'ajoute pas de fonction sans test.
- **Commentaires** : en français, orientés "pourquoi" plutôt que "quoi".

---

## 10. Risques et points d'attention

| Risque | Réponse |
|---|---|
| Erreurs d'arrondi sur les prix | montants en **entiers (unités mineures)**, dès le départ |
| Deux utilisateurs modifient en même temps | un seul processus écrit (le serveur) + SQLite **WAL** |
| L'interface fige pendant un appel réseau | appels **asynchrones** (httpx async, fetch) |
| Mot de passe faible | règle de longueur minimale à la création, hachage bcrypt |
| Panne du PC | sauvegardes quotidiennes + restauration documentée |
| Le modèle IA reçoit des données sensibles | couche `services/` avec liste blanche stricte |
| Dépendance à un seul appareil | la base est sur le serveur ; n'importe quel navigateur suffit |

---

## 11. Hors périmètre (pour l'instant, non oubliés)

- Impression de tickets de caisse (imprimante thermique ESC/POS) — faisable plus tard
- Lecteur de code-barres — s'intègre comme un clavier, faisable plus tard
- Gestion des ordonnances et des stocks de stupéfiants réglementés
- Interface en langues multiples (défaut : **français**)

---

## 12. Questions ouvertes

1. Nom du projet : `pharmacie` te convient-il (ou un nom de marque) ?
2. ~~Monnaie locale~~ **Résolu le 2026-11-03** : **FCFA (XOF) en priorité** ; euro/dollar possibles plus tard via 3 valeurs de configuration (voir §5).
3. Matériel serveur : le PC de la pharmacie, un petit ordinateur dédié, ou un Raspberry Pi ?
4. Nombre approximatif d'utilisateurs simultanés ? (SQLite tient très bien jusqu'à ~10-20)
5. ~~Rôles suffisants pour démarrer : `pharmacien` et `vendeur` ?~~ **Résolu le 2026-11-04** : trois rôles —
   `pharmacien` (tout), `vendeur` (ventes + lecture), `caissier` (encaissement uniquement, menu minimal).

---

## 13. Prochaine étape

Les phases 0 à 4 sont validées ; la phase 5 est en cours (Ollama reporté par décision de
l'utilisateur) et la phase 6 est en cours (voir `suivi-progression.md`). Le plan d'origine
comptait 45 tâches et 76 tests ; la suite pytest réelle les dépasse (README). Les dernières
actions se font sur les appareils réels (Tailscale, systemd, comptes, téléphone) —
procédures détaillées dans `GUIDE-MAINTENANCE.md` §2, §6, §9 et §10.

## 14. Évolutions du plan (consignées au fil de l'eau)

- **2026-11-14 — Évaluation d'architecture** : synthèse « solide pour une
  officine locale, pas un SaaS national » avec plafonds connus (SQLite, taille
  des modules `core/`, web monolithique). Voir
  [`docs/EVALUATION-ARCHITECTURE.md`](docs/EVALUATION-ARCHITECTURE.md).

- **2026-11-11 — Plan Super admin (aucun code).** Sambo utilisera Pharmacie 360
  dans son officine et le vendra. Décisions figées : serveur local par officine
  (hors ligne conservé), console séparée pour l'état technique et l'audit filtré,
  mises à jour signées à l'heure de fermeture avec sauvegarde et retour arrière,
  maintenance seulement si le pharmacien ouvre un accès temporaire, licences par
  clé dès maintenant (facturation plus tard), la pharmacie de Sambo sans
  passe-droit. Le détail, les tickets et la reprise par un agent sans contexte
  sont dans `docs/super-admin/` (`PASSATION.md` en premier). Le schéma d'officine
  reste en `user_version` 1 tant qu'aucun ticket n'est codé.

- **2026-11-05 (issue #17, chantier G)** — Journal figé, TVA, vente sans prix :
  (1) **journal** : plus de clé étrangère sur `journal.utilisateur_id` + nouvelle
  colonne `utilisateur_nom` (nom recopié au moment de l'écriture) — supprimer un
  compte ne change jamais la ligne d'audit (identifiant + nom figés) ; le trigger
  append-only interdit tout UPDATE de ces colonnes, y compris vers NULL ; migration
  automatique (table reconstruite, noms recopiés depuis les comptes existants).
  (2) **sémantique TVA — décision qui prime** : les `tva_taux = 0` existants sont
  migrés vers **-1 (exonéré)** ; le **défaut d'un médicament neuf est -1** ; la
  facture applique **uniquement le taux saisi sur le produit** : -1 = exonéré, seul
  un taux explicite (18, 5, …) est taxé, 0 est refusé avec un message clair. Les
  lignes de vente figées à 0 reçoivent le taux global en clair (18) : les factures
  déjà émises gardent exactement leurs chiffres. Web et terminal : « vide = exonéré ».
  (3) **vente sans prix refusée** : une ligne dont `prix_vente_min` est 0 est refusée
  avant toute écriture (plus de facture nulle).

- **2026-11-05 (issue #16, chantier F)** — Registre des stupéfiants, append-only :
  la classification réglementaire béninoise remplace le booléen `controle` : champ
  **`liste`** sur le produit (« 1 » = délivrance sur ordonnance, « 2 » = délivrance
  libre, « stupéfiants » = permission `gerer_produits_controles` + registre). **Migration**
  des bases existantes : `controle = 1` → « stupéfiants », `controle = 0` → liste vide
  (décision utilisateur : à classer plus tard), table `medicaments` reconstruite sans la
  colonne. **Vente** : pour `liste = stupéfiants`, la grille officielle complète est
  exigée (date de prescription AAAA-MM-JJ, numéro d'ordonnance, prescripteur
  nom/n° d'Ordre/contact/qualité, formation sanitaire, malade ou mandataire — une zone),
  chaque champ vide refusé avec un message français ; le caissier reste interdit et le
  serveur refuse même si l'écran est contourné. **Table `registre_controles`**, écrite
  DANS la transaction de la vente (si la ligne ne s'écrit pas, la vente n'existe pas et
  le stock ne bouge pas) : numéro séquentiel jamais réutilisé (compteur incrémenté dans
  la transaction), recopies figées (spécialité, DCI, forme, dosage, liste, quantité,
  prix unitaire entier FCFA, lot `lot_id`/`numero_lot`/`date_peremption`, auteur
  identifiant + nom, date de dispensation = date de la vente), aucune clé étrangère vers
  la table (supprimer compte, produit, lot ou vente ne change aucune ligne) ; triggers
  SQLite : tout UPDATE (même vers NULL) et tout DELETE interdits ; annuler une vente
  **ajoute** une seconde ligne liée à la première avec la quantité rendue. **Consultation**
  en lecture seule `GET /api/registre-controles` sous `gerer_produits_controles`
  (écran web « 📒 Registre stupéfiants » + écran terminal), 401/403 sinon. Le comptoir
  (web et terminal) saisit la grille avant l'encaissement de chaque ligne « stupéfiants ».

- **2026-11-05 (issue #30, chantier J)** — Réception multi-lots par produit :
  le backend `receptionner_commande` acceptait déjà plusieurs lignes pour un même
  produit ; **l'écran web** (`ouvrirReception`) propose maintenant, pour chaque ligne
  de commande, un bouton **« + Ajouter un lot »** (lot, péremption, quantité par lot),
  affiche le **total reçu par produit comparé au commandé** (⚠ si différent, jamais
  bloquant tant que chaque quantité > 0) et la validation **envoie une ligne par lot**.
  Le **CSV de réception** (`code;quantite;lot;peremption`) crée **un lot par ligne du
  même code** (plus d'écrasement de la ligne précédente), documenté dans l'aide du
  formulaire. **Terminal** : l'écran d'entrée en stock accepte un lot par entrée
  (répéter pour plusieurs lots du même article, expliqué à l'écran) et vide
  lot/péremption après chaque entrée réussie (pas de re-soumission du lot précédent
  par mégarde). **Fournisseur** : `GET /api/medicaments` renvoie **`fournisseur_nom`**
  (jointure `fournisseurs`) en plus de `fournisseur_id`, affiché dans la liste stock,
  les entrées et le détail produit du web.

- **2026-11-05 (issue #13, chantier C)** — Sessions révocables côté serveur :
  **table `sessions`** (`utilisateur_id`, `jti`, `expire_le`, `revoquee_le`,
  `derniere_activite`), créée automatiquement au démarrage sur les bases existantes
  (retro-compatibilité : chacun se reconnecte une fois, les anciens jetons sans `jti`
  étant refusés). Chaque jeton porte un **`jti`** ; **la connexion** ouvre la ligne (et
  clôture les sessions déjà expirées du compte), **le changement de mot de passe, la
  réinitialisation, la désactivation du compte et la déconnexion** (`POST
  /api/auth/deconnexion`) la **révoquent**. **L'inactivité est contrôlée par le serveur** :
  chaque requête rafraîchit `derniere_activite` et un jti resté sans requête au-delà de
  `PHARMACIE_INACTIVITE` (900 s = 15 min par défaut) est rejeté — le minuteur local du
  web (E6.3) est retiré. Le jeton web passe de `localStorage` à **`sessionStorage`**
  (il disparaît à la fermeture de l'onglet) ; le terminal garde le sien en mémoire,
  inchangé.

- **2026-11-04 (issue #14, chantier D)** — Horloge unique, facture honnête, avoirs :
  (1) **une seule horloge `Africa/Porto-Novo`** (`serveur/core/horloge.py`, UTC+1 sans
  changement d'heure) pour la facture (année du numéro), le rapport de caisse et les
  statistiques — les dates restent stockées en UTC, mais le « jour de caisse » d'une
  vente est relu en heure locale (`date(cree_le, <modificateur>)`) : une vente de
  00 h 30 à Porto-Novo ne tombe plus sur la veille ; (2) **`sqlite3.connect(..., timeout=5)`**
  sur la connexion du serveur et la sauvegarde (la base verrouillée fait attendre 5 s) ;
  (3) **libellé « Facture interne »** : `F-AAAA-NNNNNNNNN` est un compteur local, pas une
  MECeF (ni IFU, ni NIM, ni SECeF, ni QR tant que l'API DGI n'est pas branchée) ;
  (4) **avoir `A-AAAA-NNNNNNNNN`** à l'annulation : table `avoirs` liée à `factures`
  (un seul avoir par facture), séquence distincte de celle des factures — le numéro de
  la facture annulée n'est jamais réutilisé. TVA inchangée (règle « 0 = 18 % » conservée
  jusqu'au chantier G, qui migrera les 0 vers -1).

- **2026-11-04 (issue #8)** — Analyse et export des ventes (E29, périmètre réduit par
  l'utilisateur aux ventes) : `GET /api/analyses/ventes` (filtres période/produit/client/
  mode de paiement/opérateur, totaux et regroupements — ventes validées uniquement, les
  annulées restent listées et marquées) ; `GET /api/export/ventes` enrichi (facture,
  client + téléphone, articles détaillés, marge, référence de paiement, statut — mêmes
  filtres) ; écran web « 🧾 Ventes / factures » enrichi (filtres, totaux, regroupements,
  export filtré). Les entrées en stock et les inventaires attendent le chantier B de
  l'issue #12 (table `lots` + journal avant/après) : aucune table ajoutée ici.

- **2026-11-04 (issue #7)** — Journal d'audit complet (E28) : journalisation de toutes
  les opérations vérifiée (aucune correction nécessaire) ; `GET /api/journal` paginé
  (`limite` 1-1000, `decalage`) avec « Voir plus » sur l'écran web « 🕵️ Audit » ;
  écran terminal « 🕵️ Journal » (Textual) avec filtres personne/action et « Voir plus »,
  accessible selon le module « journal » comme sur le web.

- **2026-11-04 (issue #5)** — Valeur du stock au prix d'achat (E27) : le tableau de bord
  affiche la valeur totale du stock. Chaque article est valorisé à son **prix d'achat
  courant** (`prix_achat_min`), la même référence que les marges qui la figent à la
  vente ; nouveau champ `valeur_stock_achat_min` dans `GET /api/stats` (aucune route
  nouvelle, aucune donnée nouvelle).
- **2026-11-04 (issue #3)** — Rapport de caisse du jour (E26) : route
  `GET /api/rapport-caisse` + bloc imprimable dans l'écran caisse web. Encaissements
  valides du jour par mode de paiement (espèces / MoMo / carte) et annulations du jour
  (nombre + montant remboursé) pour rapprocher le tiroir-caisse à la fermeture.
  Quatre autres évolutions proposées (valeur du stock, relance fournisseurs, produits
  dormants, ordonnances) attendent le choix de l'utilisateur — voir l'issue #3.
- **2026-11-04 (nuit)** — Gestion complète (checklist E6→E12 du suivi, tout livré et vérifié) :
  force brute et révocation de session, déconnexion auto, comptes/audit consultables, lots et
  péremptions (alerte 90 j), fournisseurs, clients, **factures normalisées MECeF local**
  (`F-AAAA-NNNNNNNNN` séquentiel — masque à confirmer lors de l'immatriculation fiscale),
  modes de paiement **espèces/MoMo/carte** (+ référence), annulation de vente, export CSV.
- **2026-11-04** — Demandes utilisateur : profil **caissier** (encaissement dédié, menu minimal),
  module **entrées de stock** (web + terminal), module **inventaire** (comptage → écarts journalisés),
  thème **aion.bio** (monospace, noir sur blanc) appliqué au web, au terminal et au tableau de bord.
- **2026-11-03** — Dossier du client terminal renommé `client-terminal/` → `client_terminal/`
  (un tiret rend le paquet non importable en Python).
- **2026-11-03** — Textual 8 exécute les workers asynchrones sur la boucle d'événements :
  l'interface se met à jour directement (pas de `call_from_thread`).
- **2026-11-03** — SQLite + FastAPI : `check_same_thread=False` (une connexion par requête,
  jamais d'accès concurrent) pour les routes asynchrones.
- **2026-11-03** — `scripts/verifier_tui.py` ajouté : pilotage automatique de l'interface
  terminal (vérification bonus, hors plan des 76 tests).
- **2026-11-03** — 5 tests bonus `tests/test_assistant.py` (liste blanche, modèle factice, route).
