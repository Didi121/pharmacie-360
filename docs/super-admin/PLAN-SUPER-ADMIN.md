# Plan — Super admin multi-officines

> **Statut :** décisions de produit figées, **aucun code applicatif** dans cette livraison.
> **Point d'entrée d'un agent :** [`PASSATION.md`](PASSATION.md). Lire ce fichier-là en premier.
> **Découpage :** [`TICKETS.md`](TICKETS.md).
> **Date :** 2026-11-11. Ancré sur `main` au commit `e916656` (suite **377** tests, `SCHEMA_VERSION = 1`).
> **Public :** Sambo (novice) et tout agent qui reprend une issue sans le fil de la conversation.

Ce document décrit la cible. Il ne modifie ni `serveur/`, ni `client_terminal/`, ni les tests. Tant qu'une question de la [section 16](#questions-ouvertes) n'a pas reçu de réponse de Sambo, l'agent applique le **défaut** indiqué et ne bloque pas le ticket.

---

<a id="vision"></a>

## 1. Vision

Pharmacie 360 reste le logiciel **de l'officine** : la caisse, le stock, les patients et les prix vivent sur le PC de la pharmacie et continuent de fonctionner **sans Internet**.

Sambo va s'en servir dans sa future officine **et** le vendre à d'autres. Il lui faut donc une deuxième pièce, séparée : une **console Super admin**, en ligne, qui suit chaque officine pour la maintenance et les mises à jour.

La console n'est pas un gros serveur de caisse. Elle ne tient pas les ventes. Elle reçoit un **état** : version, santé, sauvegardes, erreurs techniques, copie filtrée du journal d'audit. Le pharmacien de chaque officine reste l'administrateur de ses données. La pharmacie de Sambo est un client comme les autres.

Trois idées à ne pas mélanger :

| Mot | Où ça vit | À quoi ça sert |
|---|---|---|
| **Officine** | PC de la pharmacie (déjà là) | Vendre, stocker, facturer, même hors ligne |
| **Console** | Un petit serveur en ligne, nouveau | Voir le parc, publier une mise à jour, suspendre une licence |
| **Super admin** | Un compte **de la console**, pas un cinquième rôle de l'officine | L'opérateur qui fait ce suivi. Il ne devient jamais pharmacien à distance |

---

<a id="ancrage"></a>

## 2. Ancrage dans le code actuel

Tout le chantier se greffe sur l'existant. Un agent ne réécrit pas ces mécanismes.

| Existant | Où | Conséquence pour ce chantier |
|---|---|---|
| Serveur local FastAPI, une base SQLite par officine | `serveur/`, `serveur/data/pharmacie.db` | La caisse ne déménage pas. Pas de base multi-tenant des ventes. |
| Clients | `client_terminal/` (Textual), `serveur/web/` | Ils parlent déjà à `/api/`. Les écrans nouveaux passent par l'API, jamais par SQLite direct. |
| Accès distant des humains | Tailscale, port 8000 jamais ouvert sur Internet (`SECURITE.md` règle 1) | La console **ne rejoint pas** le Tailscale du client. L'officine **sort** en HTTPS vers la console. |
| Pharmacien = admin de l'officine | Rôles `pharmacien`, `assistant`, `vendeur`, `caissier`. Une seule permission d'admin : `gerer_acces` (`serveur/core/securite.py`) | Le Super admin n'est **pas** ajouté à `ROLES`. |
| Dernier pharmacien actif protégé | `securite.py` | On n'y touche pas. |
| Journal inaltérable | Table `journal`, triggers `journal_append_only_*` dans `base_donnees.py` (tout UPDATE et tout DELETE interdits). `utilisateur_id` + `utilisateur_nom` figés, sans clé étrangère | La copie distante est une **autre** table, sur la console. On n'ajoute pas de trou dans les triggers. |
| Registre des stupéfiants | Table `registre_controles`, triggers append-only, patients et prescripteurs en clair | **Hors remontée.** Aucun ticket ne l'envoie. |
| Schéma versionné | `PRAGMA user_version`, `serveur/core/migrations.py`, `SCHEMA_VERSION = 1` | Chaque ticket qui touche la base de l'officine **ajoute** une migration. Il ne réécrit pas `_migration_1`. |
| Ordre d'init | `initialiser_base()` exécute **tout** `schema.sql`, **puis** `migrations.appliquer()` | Une table nouvelle va dans `schema.sql` **et** dans la migration, avec `CREATE TABLE IF NOT EXISTS`. Le test d'upgrade est décrit au [§6.4](#recette-migration). |
| Santé publique | `GET /api/sante` et `GET /health` (`serveur/main.py`) renvoient `etat` et le profil monnaie (et la fiscalité sur `/api/sante`) | Ces réponses **ne gagnent aucun champ**. La santé détaillée est une route authentifiée nouvelle. |
| Version affichée | FastAPI `version="0.3.0"` dans `main.py`. Le CHANGELOG parle de `0.19.0` « à venir », pas encore publié | Une seule source plus tard (question 12). Défaut : fichier `VERSION` amorcé à `0.3.0`, lu par `main.py`, sans changer le numéro. |
| Sauvegardes | `scripts/sauvegarde.sh` : API `backup()` de SQLite, rotation 30 fichiers, cron 02:00, `timeout=5` | On **trace** le résultat. On n'envoie **pas** le fichier `.db` (il contient toute la pharmacie). |
| Horloge métier | `serveur/core/horloge.py`, `Africa/Porto-Novo`, dates stockées en UTC | Fenêtre de fermeture et expiration de licence se jugent à cette horloge. |
| Sessions | Table `sessions`, `jti`, inactivité 15 min | L'accès maintenance n'est pas un jeton de pharmacien. |
| Secrets | `.env` non versionné, `PHARMACIE_SECRET` ≥ 32 caractères en production | Clés de signature et jetons de maintenance : même règle. `*.db` est déjà ignoré par git. |
| Tests | `pyproject.toml` : `testpaths = ["tests"]`. CI : `.github/workflows/ci.yml` lance `pytest -q` | La suite racine reste verte. Les tests de la console vivent dans `console/tests/` et s'ajoutent à la CI **sans** entrer dans `testpaths` de la caisse. |
| Mise en service réelle | Phase 6 encore ouverte : Tailscale, systemd et comptes réels ne sont pas tous cochés (`suivi-progression.md`) | L'installeur de mise à jour doit marcher **avec ou sans** systemd. Les tests ne dépendent pas d'une machine de pharmacie. |

Actions déjà écrites dans `journal` (relire le code avant de copier une ligne, le texte `details` évolue) :

- Techniques, sans prix ni patient : `connexion`, `deconnexion`, `creation_compte`, `definition_modules`, `definition_permissions`, `activation_compte`, `desactivation_compte`, `changement_mot_de_passe`, `reinitialisation_mot_de_passe`, `ajout_forme`.
- Métier sensible : `vente` (nom du produit, quantité, lot, stock avant/après, mode de paiement, n° de facture — `ventes.py`), `annulation_vente`, `ajout_client` (nom **et** téléphone), `suppression_client`, `modification_medicament` (ancien → nouveau **prix** en unités mineures — `stock.py`), plus entrées, inventaires, commandes, fournisseurs.

---

<a id="decisions"></a>

## 3. Décisions non négociables

Validées par Sambo. Un agent ne les rouvre pas dans une PR.

1. **Architecture.** Chaque officine garde son serveur local, qui fonctionne hors ligne. Une console centrale, en ligne et séparée, reçoit l'état (version, santé, sauvegardes, erreurs, copie du journal d'audit). Il n'y a pas de gros serveur unique qui tiendrait la caisse de tout le monde.
2. **Regard du Super admin.** Il voit le technique et l'audit en lecture seule. Il ne voit pas les ventes, les patients ni les prix détaillés, sauf autorisation explicite du pharmacien de **cette** officine (protection des données, Bénin / APDP).
3. **Mises à jour.** Publiées depuis la console. Installées par chaque officine à l'heure de fermeture. Sauvegarde automatique avant. Retour arrière automatique si l'installation échoue.
4. **Maintenance à distance.** Uniquement par un accès temporaire que **le pharmacien** ouvre. Chaque ouverture et chaque fermeture est écrite dans le journal d'audit **de l'officine**.
5. **Licences tout de suite.** Activation par clé, date d'expiration, suspension depuis la console. La facturation (prix, factures, paiements) vient plus tard.
6. **Pas de passe-droit.** La pharmacie de Sambo est un client comme les autres dans la console. Aucun `if` sur son nom, son identifiant ou sa clé.

---

<a id="architecture"></a>

## 4. Architecture cible

```mermaid
flowchart LR
  subgraph officine [Officine - PC local]
    TUI[Terminal Textual]
    WEB[Web tactile]
    API[FastAPI caisse]
    DB[(SQLite pharmacie.db)]
    FILE[File de remontée]
    AGENT[Agent de remontée]
    TUI --> API
    WEB --> API
    API --> DB
    API --> FILE
    AGENT --> FILE
  end
  subgraph console [Console - en ligne, séparée]
    CAPI[API console]
    CDB[(SQLite console)]
    ECRAN[Écran Super admin]
    CAPI --> CDB
    ECRAN --> CAPI
  end
  AGENT -->|"HTTPS sortant, signatures"| CAPI
```

L'agent de remontée est un fil (ou une tâche cron) **à côté** des routes de vente. Une vente n'attend jamais la console. Si le réseau manque, la ligne reste dans la file et la caisse répond comme aujourd'hui.

```mermaid
sequenceDiagram
  participant P as Officine
  participant C as Console
  P->>C: Activation TLS (clé de licence + clé publique)
  C-->>P: Identité, expiration, clé publique de la console
  P->>C: Remontée signée (file d'attente)
  C-->>P: Accusé signé, même réponse si on renvoie
```

**Sens du réseau.** L'officine ouvre la connexion. Personne n'écoute sur Internet côté pharmacie. Tailscale reste le chemin des **humains** de l'officine (le pharmacien, son téléphone). Le Super admin n'est pas membre permanent du Tailscale du client.

**Deux processus, deux bases, deux secrets.**

| | Officine | Console |
|---|---|---|
| Code prévu | `serveur/` (existant) + modules nouveaux | dossier `console/` dans **ce** dépôt |
| Base | `serveur/data/pharmacie.db` | `console/data/console.db` (gitignoré, comme toute `*.db`) |
| Secret de session | `PHARMACIE_SECRET` | `CONSOLE_SECRET` (fichier `console/.env`, jamais git) |
| Port de dev | 8000, lié à localhost | 8100, lié à localhost |
| Dépendances | `requirements.txt` | `console/requirements.txt` |

Défaut de travail (question 7) : la console reste dans ce dépôt pour qu'un novice voie les deux côtés. Elle n'importe pas `serveur.core` et n'ouvre jamais `pharmacie.db`. L'officine n'ouvre jamais `console.db`.

Défaut de travail (question 8) : la base de la console est aussi du **SQLite** (WAL, sauvegarde par `backup()`). PostgreSQL n'est pas retenu tant que Sambo ne le demande pas : ce serait un logiciel de plus à tenir, pour un volume de quelques kilo-octets par officine et par heure.

---

<a id="donnees-console"></a>

## 5. Modèle de données de la console

Base **nouvelle**, vide de ventes. Les montants, s'il y en a un jour dans une formule de licence, restent des entiers. Les dates sont en UTC. Le schéma de la console a son propre numéro ; il ne partage pas `SCHEMA_VERSION` avec l'officine.

Noyau proposé (les tickets précisent les colonnes ; ne pas ajouter de table « au cas où ») :

| Table | Rôle | Contrainte utile |
|---|---|---|
| `operateurs` | Comptes Super admin | mot de passe bcrypt, jamais un rôle de `ROLES` |
| `officines` | Une ligne par pharmacie | `id_public` (UUID choisi **par l'officine**) UNIQUE |
| `licences` | Clé, formule, expiration, suspension | empreinte SHA-256 de la clé, UNIQUE ; pas la clé en clair |
| `remontees` | Boîte de réception | UNIQUE(`officine_id`, `cle_idempotence`) |
| `copies_journal` | Audit filtré, lecture seule | UNIQUE(`officine_id`, `journal_id_local`) |
| `paquets` | Mises à jour publiées | version UNIQUE, empreinte SHA-256, signature |
| `deploiements` | Où en est chaque officine | statut : proposé, téléchargé, réussi, échec, retour arrière |
| `consentements` | Autorisations du pharmacien | catégorie `ventes`, `clients` ou `prix` ; date de fin obligatoire |
| `acces_maintenance` | Copie des accès ouverts | empreinte du jeton, pas le jeton |
| `nonces` | Anti-rejeu | PRIMARY KEY (`officine_id`, `nonce`) |
| `journal_console` | Audit des gestes du Super admin | triggers append-only, même esprit que l'officine |

`journal_console` reçoit au minimum : publication ou retrait d'un paquet, émission ou suspension de licence, consultation d'une donnée sous consentement, usage d'un accès maintenance. Nom de l'opérateur **copié dans la ligne**. Pas de suppression.

La console ne stocke pas : lignes de `ventes`, fiches `clients`, `registre_controles`, prix du catalogue, fichier `pharmacie.db`.

---

<a id="donnees-officine"></a>

## 6. Ajouts côté officine

Toutes ces tables sont **locales**. Elles ne remplacent aucune table métier. Chaque vague incrémente `SCHEMA_VERSION` de 1 (aujourd'hui 1, donc la première vague est la version 2).

<a id="identite-officine"></a>

### 6.1 Identité (ticket SA-01, schéma v2)

Table `officine`, **une seule ligne** (`id` contraint à 1).

- `id_public` : UUID généré sur place, stable pour toujours. C'est l'identité que la console reconnaîtra.
- `nom`, `ville`, `pays` (défaut `Bénin`).
- Pas de clé privée, pas de clé de licence, pas de secret.

Écriture réservée à `gerer_acces`. Action de journal : `identite_officine`.

<a id="licence-locale"></a>

### 6.2 Licence locale (SA-02, schéma v3)

Table `licence_locale`, une seule ligne.

- Empreinte SHA-256 de la clé, et les 4 derniers caractères pour l'affichage (« clé …K7QM »).
- `formule` (texte : `essai` ou `annuelle`, **sans prix**).
- `expire_le` (vide tant que la console n'a pas répondu).
- `statut` : `absente`, `en_attente`, `active`, `expiree`, `suspendue`.
- `verifiee_le` : dernière réponse réussie de la console.

La clé en clair n'est ni en base, ni dans le journal, ni dans un log. Tant que la console n'est pas configurée, le statut reste `en_attente` et **la caisse n'est pas bloquée** (défaut des questions 1 et 2, appliqué vraiment au ticket SA-20).

<a id="sante"></a>

### 6.3 Santé (SA-03, schéma v4)

Table `instantanes_sante` : au plus 48 lignes (environ 12 h si l'instantané est pris toutes les 15 minutes). Charge JSON **technique** :

- version d'application (fichier `VERSION`), `user_version`, `etat` ;
- taille du fichier base, octets libres sur le disque ;
- nombre de lignes encore dans la file ;
- code d'erreur récent **choisi dans une liste** (`sauvegarde_echouee`, `envoi_refuse`, …), jamais `str(exception)` (une exception SQLite peut contenir une donnée métier).

Route nouvelle : `GET /api/officine/sante`, permission `gerer_acces`. `GET /api/sante` et `GET /health` restent identiques.

<a id="sauvegardes"></a>

### 6.4 Sauvegardes (SA-04, schéma v5)

Table `evenements_sauvegarde` : date, succès, taille, empreinte SHA-256, code d'erreur. `scripts/sauvegarde.sh` appelle une fonction Python **après** la copie. Si l'écriture du journal de sauvegarde échoue, **le fichier copié reste** et le script ne le détruit pas.

On ne change pas la rotation des 30 fichiers ni l'API `backup()`.

<a id="file-remontee"></a>

### 6.5 File de remontée (SA-05, schéma v6)

Table `file_remontee` :

- `cle_idempotence` UNIQUE (UUID) ;
- `type` (`sante`, `sauvegarde`, `audit`, `licence`, `mise_a_jour`, `maintenance`) ;
- `charge_json`, `cree_le`, `envoye_le` (vide tant que la console n'a pas accusé), `tentatives`, `prochaine_tentative`, `derniere_erreur_code`.

`PHARMACIE_CONSOLE_URL` vide (défaut, et donc tous les tests actuels) : la file se remplit ou non selon le ticket, et **aucun appel réseau** n'est tenté. La fonction d'envoi retourne tout de suite.

La route `POST /api/ventes` ne doit pas appeler la file. Un test le prouve.

<a id="cles"></a>

### 6.6 Clés et activation (SA-08, SA-09)

- Paire Ed25519 générée sur l'officine. Clé privée : fichier `serveur/data/cles/officine.key`, droits `0600`. Ce dossier est sous `serveur/data/`, déjà ignoré par git.
- Clé publique envoyée **une fois** à l'activation.
- Clé publique de la console, épinglée dans `officine.cle_publique_console` à la première réponse. Les réponses suivantes qui ne portent pas cette signature sont refusées.

<a id="maj-locale"></a>

### 6.7 Mises à jour locales (SA-14)

Table `etat_mise_a_jour` (une ligne) : version installée, version proposée, statut, chemin de la sauvegarde d'avant mise à jour, code de résultat. Le code et les données se séparent : `PHARMACIE_BASE` désigne la base (déjà le cas dans `config.py`). L'installeur n'efface jamais un dossier qui contient `pharmacie.db` ou `.env`.

<a id="maintenance-locale"></a>

### 6.8 Accès maintenance (SA-16)

Table `acces_maintenance` : auteur (id + nom figés), motif, ouverture, expiration, fermeture, empreinte du jeton. Le jeton en clair n'est pas stocké.

<a id="consentement-local"></a>

### 6.9 Consentements (SA-18)

Table miroir `consentements` : catégorie, auteur figé, début, fin, révocation. La console n'est pas la source de vérité : **l'officine** décide, puis informe la console.

<a id="recette-migration"></a>

### 6.10 Recette de migration (tous les tickets de schéma)

`schema.sql` est rejoué en entier au démarrage. Un test qui appelle seulement `initialiser_base()` ne prouve donc pas que la migration met à niveau une vieille base. Chaque ticket de schéma ajoute un test de cette forme :

1. Créer une base avec le schéma **courant**, puis `DROP TABLE` de la table nouvelle.
2. `PRAGMA user_version` = version d'avant ce ticket.
3. Appeler `migrations.appliquer()` (pas seulement `initialiser_base`).
4. Vérifier que la table existe et que `user_version` a avancé d'un cran.
5. Rappeler `appliquer()` : rien ne change (idempotent).

Le test historique `test_base_ancienne_sans_version_est_marquee` doit rester vert : les migrations sont rejouables sur une base déjà complète.

---

<a id="protocole"></a>

## 7. Protocole officine → console

<a id="activation"></a>

### 7.1 Activation (première fois)

Il n'y a pas encore de clé publique connue de la console. L'activation est donc l'exception : elle est protégée par **TLS** et par la **clé de licence**, pas par la signature de l'officine.

`POST /api/activation` :

- corps : clé de licence, clé publique Ed25519, `id_public`, nom, ville ;
- la console compare l'empreinte de la clé à `licences` ;
- clé inconnue ou déjà liée à **une autre** clé publique → `401` ou `409`, message unique « Clé refusée » (on ne dit pas si la clé existe) ;
- même clé + même clé publique renvoyées → **même** `id_public` et même réponse (idempotent) ;
- succès → statut, `expire_le`, formule, clé publique de la console.

Limite : 5 échecs par adresse en 15 minutes, sur le modèle de `PHARMACIE_MAX_ECHECS`. La clé ne réapparaît dans aucun journal.

<a id="messages-signes"></a>

### 7.2 Messages suivants

Chaque requête (et chaque réponse) est signée. TLS reste obligatoire en plus : la signature protège même si un jour le certificat est mal vérifié, et TLS protège le contenu sur le câble.

Chaîne canonique UTF-8, cinq lignes, sans espace en trop :

```
POST
/api/remontees
1700000000
6f0c3e1a-7b2d-4e5f-9a1c-2d3e4f5a6b7c
<hex sha256 du corps brut>
```

Signature Ed25519 de ces octets, en-tête `X-Signature` (base64). En-têtes compagnons : `X-Officine-Id`, `X-Horodatage` (secondes Unix), `X-Nonce` (UUID).

La console refuse si :

- l'horloge s'écarte de plus de **5 minutes** ;
- le nonce a déjà été vu pour cette officine (table `nonces`, oubli après 24 h) ;
- la signature ne correspond pas à la clé publique enregistrée ;
- l'empreinte du corps ne correspond pas.

La réponse porte `X-Signature-Console`, calculée de la même façon. L'officine refuse une réponse signée par une autre clé que celle épinglée à l'activation.

Défaut cryptographique (question 6) : bibliothèque `cryptography`, introduite au ticket SA-08 (console) et SA-09 (officine), pas avant. Elle n'est **pas** dans le dépôt aujourd'hui. Un agent ne l'ajoute pas « en passant » dans un autre ticket.

Pourquoi pas un simple secret partagé (HMAC, déjà dans Python) : la console devrait garder le secret. Une copie volée de `console.db` permettrait alors de se faire passer pour l'officine. Avec Ed25519, la console ne garde que la clé publique.

<a id="file-et-idempotence"></a>

### 7.3 File, reprises, idempotence

- Envoi par lots d'au plus **50** lignes, corps ≤ **64 Ko** par ligne. Au-delà, la ligne reste locale avec le code `charge_trop_grosse` et n'est pas coupée en silence.
- Échec réseau : la ligne reste, `tentatives` augmente, nouvel essai à 30 s, 2 min, 10 min, 1 h, puis toutes les 6 h.
- La console répond `200` avec le **même** accusé si `cle_idempotence` est déjà là. Elle n'écrit pas une deuxième copie d'audit.
- `401` « licence suspendue » : on **garde** la file, on met à jour `licence_locale`, on n'efface rien, on affiche l'alerte au pharmacien.
- Aucun de ces essais ne s'exécute dans la requête HTTP d'une vente.

<a id="contenu-remontee"></a>

### 7.4 Ce qui part

| Type | Contenu | Ne contient pas |
|---|---|---|
| `sante` | version, schéma, disque, taille de la base, profondeur de la file, statut de licence | noms de médicaments, totaux de ventes, nombre de clients |
| `sauvegarde` | date, succès, taille, empreinte | le fichier `.db` |
| `audit` | lignes de la liste blanche, [§8](#separation) | le reste du journal, le registre |
| `mise_a_jour` | version visée, statut, code | le paquet lui-même (il va dans l'autre sens) |
| `maintenance` | ouverture / fermeture, motif, échéance, empreinte du jeton | le jeton en clair dans les logs de la console |

---

<a id="separation"></a>

## 8. Séparation des données et consentement

Le pharmacien de l'officine est responsable de ses données de santé et de gestion. La console, tant qu'elle ne reçoit que le technique, est un outil de maintenance. Ce n'est pas un avis juridique : avant de vendre le logiciel, Sambo fait relire ce partage par quelqu'un qui connaît le code du numérique béninois et l'APDP (question 15).

<a id="liste-blanche"></a>

### 8.1 Liste blanche (sans consentement)

Une ligne de `journal` est copiée **seulement** si `action` est dans cette liste. Le texte `details` part tel quel, parce que ces actions ne portent ni prix, ni téléphone, ni nom de patient :

`connexion`, `deconnexion`, `creation_compte`, `definition_modules`, `definition_permissions`, `activation_compte`, `desactivation_compte`, `changement_mot_de_passe`, `reinitialisation_mot_de_passe`, `ajout_forme`, `identite_officine`, `licence_enregistree`, `licence_activee`, `licence_suspendue`, `sauvegarde`, `mise_a_jour_demarree`, `mise_a_jour_reussie`, `mise_a_jour_echec`, `mise_a_jour_retour_arriere`, `ouverture_acces_maintenance`, `fermeture_acces_maintenance`, `consentement_accorde`, `consentement_revoque`.

Toute autre action (`vente`, `annulation_vente`, `ajout_client`, `modification_medicament`, commandes, stocks, fournisseurs, …) **ne part pas**. On n'envoie même pas « une vente a eu lieu » : le rythme des ventes est déjà une donnée commerciale.

`avant` / `apres` ne partent qu'avec la ligne. Sur la liste blanche ils sont vides.

<a id="registre-jamais"></a>

### 8.2 Registre des stupéfiants

`registre_controles` ne fait partie d'aucune remontée et d'aucune catégorie de consentement. Défaut de la question 5 : ça reste vrai même si Sambo veut plus tard un consentement « patients ». Un agent qui ajoute cette table dans une charge JSON a cassé le plan.

<a id="consentement"></a>

### 8.3 Consentement explicite (SA-18)

Trois cases, séparées, cochées par un compte qui a `gerer_acces` :

| Catégorie | Ce que la console peut alors recevoir en plus |
|---|---|
| `ventes` | Lignes d'audit `vente` et `annulation_vente`, y compris le détail déjà écrit (produit, quantité, lot, paiement, facture, stock avant/après) |
| `clients` | Lignes `ajout_client` et `suppression_client` (nom, téléphone) |
| `prix` | Lignes dont le détail porte un prix (`modification_medicament`, et toute action future du même genre). L'agent relit le code : si une action de stock copie un prix dans `details`, elle entre dans cette catégorie, pas dans la liste blanche |

Règles :

- Défaut : les trois cases sont **refusées**.
- Durée obligatoire, **30 jours maximum**.
- Révocation immédiate, écrite dans les deux journaux (`consentement_revoque`).
- Une case échue ou révoquée : la console refuse la charge correspondante (test négatif) et l'officine cesse de l'empiler.
- Le consentement d'une officine n'éclaire pas les autres.

Le Super admin ne peut pas cocher à la place du pharmacien.

---

<a id="mises-a-jour"></a>

## 9. Cycle des mises à jour

<a id="paquet"></a>

### 9.1 Paquet signé (SA-13)

Un paquet est une archive `.tar.gz` du code **sans** `.git`, `.venv`, `.env`, `serveur/data/`, `console/data/`, `*.db`, `captures/`.

À côté, un manifeste JSON : `version`, `version_schema_cible` (entier `user_version` attendu **après** migrations), empreinte SHA-256 de l'archive, notes en français, date. La console signe le manifeste avec sa clé Ed25519 de **publication** (une clé dédiée, distincte de la clé de session des opérateurs ; la privée reste dans `console/.env` ou un fichier `0600`, jamais dans git).

L'officine vérifie la signature **avant** de décompresser. Signature fausse → on jette le fichier, code `signature_invalide`, la version en cours continue.

<a id="fenetre"></a>

### 9.2 Fenêtre de fermeture (SA-14)

Défaut (question 3) : **22 h 30**, heure `Africa/Porto-Novo`, fenêtre de **2 heures**. C'est déjà l'heure du cron de suggestion de commande. Chaque officine peut régler l'heure (compte `gerer_acces`).

L'installation automatique ne démarre que si **aucune** session n'a eu de `derniere_activite` dans les 15 dernières minutes. Sinon elle se reporte au lendemain. Un bouton « Installer maintenant » reste disponible pour le pharmacien, avec la même sauvegarde et le même retour arrière.

<a id="etapes-maj"></a>

### 9.3 Étapes

1. Télécharger, vérifier empreinte et signature.
2. Sauvegarde **dédiée** `pharmacie-avant-maj-<version>-<horodatage>.db` (même API `backup()` que `scripts/sauvegarde.sh`). Elle n'entre pas dans la rotation des 30, pour ne pas être effacée pendant l'opération.
3. Arrêter le serveur (systemd si l'unité est là, sinon le processus indiqué dans la doc du ticket).
4. Extraire dans `releases/<version>/`. Le lien `courant` désigne la version qui tourne. `.env` et la base ne sont pas dans l'archive.
5. Lancer le **nouveau** code le temps d'appliquer les migrations (`initialiser_base`). Les migrations restent **en avant seulement**. Il n'y a pas de migration descendante : le retour arrière restaure le **fichier** de l'étape 2, et `user_version` revient avec lui.
6. Redémarrer. Santé : le processus répond, `GET /api/sante` donne `etat = ok`, `user_version` égale `version_schema_cible`.
7. Succès → journal `mise_a_jour_reussie`, on peut effacer la sauvegarde dédiée au bout de 7 jours. La version précédente reste sur le disque pour un retour manuel ultérieur, hors de ce ticket.
8. Échec **avant** cette santé → retour arrière automatique (lien `courant` vers l'ancienne version, copie du fichier de base, redémarrage, journal `mise_a_jour_retour_arriere`).

Dès que la santé a réussi, le retour arrière **automatique** est interdit : une vente a pu être encaissée. La console affiche l'échec s'il survient plus tard ; un humain décide. Les tests simulent un échec de migration et un échec de santé, sur une base temporaire, sans systemd.

`migrations.py` refuse déjà d'écrire dans une base **plus récente** que le code (`version > SCHEMA_VERSION`). Le retour arrière par fichier est cohérent avec cette règle. Démarrer un vieux code sur une base déjà migrée sans restaurer le fichier est un état interdit : l'installeur ne le produit pas.

---

<a id="maintenance"></a>

## 10. Accès maintenance temporaire

Le Super admin n'a pas de compte dormant sur l'officine. Le pharmacien (`gerer_acces`) ouvre l'accès.

1. Il saisit un motif (au moins 10 caractères) et une durée. Défaut plafonné à **120 minutes** (question 10).
2. Le serveur tire un jeton (32 octets, `secrets`), n'en garde que l'empreinte, écrit `ouverture_acces_maintenance` (motif, échéance, **pas** le jeton).
3. Le jeton est montré une fois à l'écran. Il est aussi poussé à la console par le canal déjà signé, pour éviter de le dicter sur WhatsApp. La console n'écrit dans son journal que l'empreinte.
4. Les requêtes de maintenance présentent ce jeton. Ce n'est pas un JWT de caissier : elles ne peuvent pas vendre, modifier le stock, lire le registre, exporter les ventes, ni changer les mots de passe.
5. Liste autorisée : santé détaillée, journal filtré (même liste blanche), déclencher `sauvegarde.sh`, lire les codes d'erreur récents, demander le redémarrage **déjà prévu** par le ticket (pas un shell).
6. À l'échéance, ou si le pharmacien ferme, le jeton cesse de marcher et le journal reçoit `fermeture_acces_maintenance`. Un oubli ne laisse pas la porte ouverte.
7. Nouveau délai = nouveau geste du pharmacien. Pas de renouvellement silencieux.

Si la console est injoignable, l'écran local suffit : le pharmacien peut lire le code. L'accès local fonctionne hors ligne ; seule l'annonce à la console attend le réseau.

---

<a id="licences"></a>

## 11. Licences

<a id="cle"></a>

### 11.1 Clé

Format affiché : `P360-XXXX-XXXX-XXXX`. Alphabet sans caractères ambigus : `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`. Générée par la console (`secrets`), montrée **une fois** à l'opérateur, stockée seulement en SHA-256.

La facturation n'existe pas. Le champ `formule` (`essai`, `annuelle`) est là pour ne pas migrer la table le jour où un prix existera. Aucun montant.

<a id="etats-licence"></a>

### 11.2 États

| État | Qui le pose | Effet sur la caisse (SA-20) |
|---|---|---|
| `en_attente` | L'officine a enregistré une clé, la console n'a jamais répondu | **Aucun blocage.** Rappel à l'écran du pharmacien. Indispensable pour ouvrir la pharmacie de Sambo avant que la console existe. |
| `active` | Console, et `expire_le` est dans le futur | Vente normale |
| `expiree` | La date locale `expire_le` est atteinte (horloge Porto-Novo), même hors ligne | Nouvelles ventes refusées, message français. Lecture, sauvegarde, journal, connexion du pharmacien : oui |
| `suspendue` | La console, vu à la prochaine remontée réussie | Même effet que `expiree` |
| Console muette après une activation | `verifiee_le` plus vieux que **14 jours** (question 1) | Même refus des nouvelles ventes. Avant la **première** activation, ce délai ne s'applique pas |

`PHARMACIE_CONSOLE_URL` vide : aucun de ces refus ne s'applique. Les 377 tests et le développement local ne dépendent pas d'un serveur distant.

Avertissement : 7 jours avant `expire_le`, bandeau pour le pharmacien, ventes encore possibles (question 2).

Une suspension ne détruit aucune donnée et ne révoque pas les sauvegardes locales.

---

<a id="role-super-admin"></a>

## 12. Rôle Super admin et ses limites

Le Super admin est un **opérateur de la console**.

Il peut :

- voir la liste des officines, leur version, leur santé, l'âge de la dernière remontée, le succès des sauvegardes ;
- lire la copie d'audit **déjà filtrée** ;
- émettre une clé, suspendre ou rétablir une licence (le rétablissement est journalisé) ;
- publier ou retirer un paquet signé ;
- utiliser un accès maintenance **pendant** qu'il est ouvert ;
- voir une donnée `ventes` / `clients` / `prix` **pendant** un consentement valide.

Il ne peut pas :

- se connecter comme pharmacien, vendeur, caissier ou assistant ;
- ouvrir lui-même un accès maintenance ;
- modifier ou effacer `journal`, `copies_journal`, `journal_console`, `registre_controles` ;
- télécharger `pharmacie.db` ;
- obtenir un traitement spécial pour une officine, y compris celle de Sambo ;
- apparaître dans `ROLES` ni dans `PERMISSIONS_DISPONIBLES`.

Amorçage : un script `console/scripts/creer_operateur.py`, sur le modèle de `scripts/creer_compte.py`. Un seul opérateur au début (question 9). Ses actions portent son nom dans `journal_console`.

---

<a id="hebergement"></a>

## 13. Hébergement de la console et coûts

**Estimations, novembre 2026, hors taxes, à revérifier le jour de l'achat.** Ce ne sont pas des devis.

| Poste | Ordre de grandeur | Commentaire |
|---|---|---|
| Petit VPS 2 vCPU, 2 à 4 Go de RAM (Hetzner CX22 ou équivalent européen) | **4 à 8 € / mois** | La console et son SQLite tiennent là pour des dizaines d'officines |
| Nom de domaine | **10 à 20 € / an** | Un `.com` suffit. Un `.bj` est souvent plus cher ; à chiffrer à part |
| Certificat TLS | **0 €** | Let's Encrypt, renouvelé tout seul |
| Copies de la base console (disque du VPS + un objet externe) | **1 à 5 € / mois** | La console a aussi besoin d'une sauvegarde. Ce n'est pas la base des pharmacies |
| **Total pour démarrer** | **environ 10 à 25 € / mois** | Jusqu'à une cinquantaine d'officines, la remontée pèse quelques kilo-octets par heure et par officine |

Non retenu au démarrage, pour ne pas payer ni opérer un service de plus : base managée type PostgreSQL (**souvent 15 à 30 € / mois** en plus), Kubernetes, stockage objet des fichiers `.db` des clients.

Mise en ligne minimale :

- la console écoute en HTTPS public (Caddy ou équivalent) **uniquement** pour l'API signée et l'écran opérateur ;
- l'écran opérateur exige le compte Super admin ;
- le port d'administration (SSH) n'est pas ouvert au monde entier : clé SSH, ou le Tailscale **de Sambo** sur ce VPS seulement (ce Tailscale-là n'est pas celui des clients) ;
- sauvegarde quotidienne de `console.db` par `backup()`, copie hors de la machine ;
- les paquets de mise à jour vivent sur le disque du VPS tant qu'ils restent petits.

Les officines n'ouvrent aucun port. Elles appellent `https://console.exemple` en sortant.

---

<a id="non-regression"></a>

## 14. Non-régression

Chaque ticket, et cette PR de plan, respectent ceci :

| Promesse | Preuve |
|---|---|
| La caisse marche sans console et sans Internet | `PHARMACIE_CONSOLE_URL` vide par défaut. Aucun appel réseau sur le chemin d'une vente. Test dédié dès SA-05 |
| Les 377 tests restent verts | `pytest` depuis la racine. Cette PR n'ajoute ni ne modifie de test : le décompte collecté reste 377 |
| Le journal reste inaltérable | Les triggers ne sont pas affaiblis. Les tests existants d'append-only restent. Les actions nouvelles sont des INSERT |
| Le registre des stupéfiants reste local et inaltérable | Aucune charge JSON ne le contient. Ses triggers ne changent pas |
| Les quatre rôles restent les quatre rôles | `ROLES` inchangé. Pas de permission « super admin » côté officine |
| `/api/sante` et `/health` ne fuient rien de nouveau | Test d'égalité des clés déjà renvoyées |
| Les secrets ne vont pas dans git | Clés, jetons, `.env`, `*.db`, `serveur/data/`, `console/data/` |
| Une base plus récente que le code n'est pas migrée « vers le bas » | Comportement déjà codé dans `migrations.appliquer` |
| Sambo n'a pas de passe-droit | Test de SA-19 : deux officines, le même code, aucun identifiant en dur |

Le tableau de bord HTML (`tableau-de-bord.html`) décrit les 45 tâches d'origine. Le suivi du Super admin est dans `suivi-progression.md`, pas dans ce HTML.

---

<a id="risques"></a>

## 15. Risques et mesures

| Risque | Mesure |
|---|---|
| Le détail du journal contient déjà des prix et des téléphones | Liste blanche fermée, test qui échoue si une autre action part. Relire `details` à chaque ticket qui journalise |
| Le registre des stupéfiants quitte la pharmacie | Interdit, [§8.2](#registre-jamais). Test « la file ne contient pas la table » |
| Une mise à jour casse la caisse le matin | Sauvegarde dédiée, santé avant d'ouvrir, retour arrière par fichier, report si quelqu'un est encore connecté |
| Le retour arrière efface des ventes | Il est interdit dès que la santé a réussi |
| La licence bloque Sambo le jour de l'ouverture, console pas prête | `en_attente` ne bloque pas. URL vide ne bloque pas |
| Une officine coupée d'Internet ignore une suspension | Grâce de 14 jours après la dernière vérification, puis refus des **nouvelles** ventes seulement. Les données restent |
| Le Super admin devient une porte dérobée | Jeton séparé, 2 h maximum, liste d'actions, journal des deux côtés, pas de shell, pas de copie de la base |
| Rejeu d'une remontée ou double audit | Nonce + `cle_idempotence` UNIQUE |
| Fuite de `console.db` | Empreintes de clés, clés publiques seulement, pas de patients. La clé privée de l'officine n'y est pas |
| Fuite de la clé privée d'une officine | Elle ne signe que pour cette officine. On révoque la clé publique côté console et on en génère une nouvelle (geste du pharmacien, journalisé) |
| Dépendance nouvelle non assumée | `cryptography` seulement à SA-08 / SA-09, écrite dans la PR. Pas d'autre bibliothèque |
| Deux agents migrent le schéma en parallèle | Un ticket = une version. `PASSATION.md` : prendre la première issue ouverte non bloquée |
| L'installeur supprime la base en décompressant | L'archive exclut `serveur/data` et `.env`. Test sur répertoire temporaire |
| Horloge du PC fausse | Signature : fenêtre de 5 min. Métier : `Africa/Porto-Novo`, déjà le projet |
| La console est piratée et publie un mauvais code | Paquet signé. La clé de publication n'est pas sur le VPS en clair si Sambo la garde hors ligne et signe sur sa machine (recommandé dès la première vraie publication, SA-13 le décrit) |
| Conformité APDP mal calibrée | Pas d'envoi de données de santé par défaut. Relecture humaine avant la vente à un tiers (question 15) |

---

<a id="questions-ouvertes"></a>

## 16. Questions ouvertes pour Sambo

Chaque question a un défaut. **Sans réponse, l'agent suit le défaut** et le note dans `JOURNAL-PROJET.md`. Il ne réouvre pas les six décisions de la section 3.

1. **Grâce hors ligne.** Après une activation réussie, combien de jours sans nouvelle de la console avant de refuser les nouvelles ventes ? **Défaut : 14 jours.** Lecture et sauvegarde continuent. Avant la première activation, pas de refus.
2. **Jour d'expiration.** Que se passe-t-il le jour `expire_le` ? **Défaut : bandeau 7 jours avant ; le jour dit, nouvelles ventes refusées ; aucune donnée effacée.** La date est jugée à Porto-Novo, donc elle s'applique même hors ligne.
3. **Heure des mises à jour.** **Défaut : 22 h 30, heure `Africa/Porto-Novo`, fenêtre de 2 h, report au lendemain si une session a parlé au serveur dans les 15 dernières minutes.** Bouton manuel pour le pharmacien.
4. **Faut-il envoyer le fichier de sauvegarde ?** **Défaut : non.** Seulement la date, la taille, l'empreinte et le succès. Le fichier contient les patients, les ventes, les prix et le registre. Une copie chiffrée dont seul le pharmacien a la clé serait un autre projet.
5. **Le registre des stupéfiants peut-il partir un jour ?** **Défaut : non, jamais**, même avec un consentement « clients ». Il reste dans la base locale.
6. **Bibliothèque de signatures.** **Défaut : `cryptography` (Ed25519)**, ajoutée à SA-08 et SA-09 seulement. Alternative si Sambo refuse toute dépendance nouvelle : HMAC-SHA256 de la bibliothèque standard, en sachant que la console devrait alors stocker un secret capable d'imiter l'officine. L'agent ne choisit pas une troisième voie.
7. **Où vit le code de la console ?** **Défaut : dossier `console/` dans ce dépôt**, processus séparé, tests séparés, CI en plus de `pytest`.
8. **Quelle base pour la console, et quel hébergeur ?** **Défaut : SQLite sur un petit VPS**, coûts estimés en [section 13](#hebergement). PostgreSQL seulement si Sambo le demande.
9. **Qui est le premier Super admin ?** **Défaut : un seul compte, créé par script sur le VPS, tenu par Sambo.** Le mot de passe n'est pas dans git. Ce compte n'est pas un compte de son officine.
10. **Durée maximale d'une maintenance.** **Défaut : 120 minutes**, motif d'au moins 10 caractères, pas de prolongation automatique.
11. **Découpage du consentement.** **Défaut : trois cases `ventes`, `clients`, `prix`, 30 jours maximum, révocables, refusées au départ.** Pas de case « registre ».
12. **Quel numéro de version fait foi ?** Le code dit `0.3.0`, le CHANGELOG prépare `0.19.0`. **Défaut : créer un fichier `VERSION` contenant `0.3.0` et le faire lire par `main.py` (SA-03), sans changer le numéro.** Le jour du premier paquet signé (SA-13), Sambo choisit le numéro publié ; on ne le devine pas dans le plan.
13. **La formule de licence a-t-elle un nom dès maintenant ?** **Défaut : champ texte `essai` ou `annuelle`, sans prix et sans paiement.**
14. **Combien d'officines dans l'année qui vient ?** **Défaut de dimensionnement : le schéma accepte des centaines de lignes, le VPS acheté reste le petit modèle tant qu'on est sous environ 50 officines.**
15. **Relecture APDP.** **Défaut : aucun envoi de données de santé ni de gestion commerciale tant que Sambo n'a pas fait relire les sections 8 et 13 par une personne compétente, et au plus tard avant la première officine qui n'est pas un essai qu'il contrôle.** Le défaut technique (liste blanche) s'applique tout de suite ; cette question ne retarde pas SA-01.

---

<a id="ordre"></a>

## 17. Ordre de réalisation

Le détail, les critères et les tests sont dans [`TICKETS.md`](TICKETS.md). L'ordre est celui qui sert **d'abord** l'ouverture de l'officine de Sambo.

| Phase | Tickets | But |
|---|---|---|
| A — Officine autonome | SA-01 → SA-05 | Identité, clé, santé, sauvegardes, file locale. Aucun serveur distant. La caisse ne change pas de comportement |
| B — Console et remontée | SA-06 → SA-12 | Console, signatures, activation, envoi de la santé et de l'audit filtré, écran de parc |
| C — Mises à jour | SA-13 → SA-15 | Paquet signé, installation à la fermeture, retour arrière, compte-rendu |
| D — Maintenance | SA-16 → SA-17 | Accès temporaire ouvert par le pharmacien |
| E — Consentement | SA-18 | Cases explicites. Le refus par défaut est déjà là dès SA-11 |
| F — Plusieurs clients | SA-19 → SA-21 | Isolation, pas de passe-droit, suspension et expiration effectives, plusieurs opérateurs |

Vingt et un tickets : 16 de taille M, 3 de taille L (SA-08, SA-09, SA-14), 2 de taille S (SA-15, SA-21).
