# Tickets — Super admin multi-officines

> Point d'entrée agent : [`PASSATION.md`](PASSATION.md).
> Cible : [`PLAN-SUPER-ADMIN.md`](PLAN-SUPER-ADMIN.md).
> Épique : [#73](https://github.com/Didi121/pharmacie-360/issues/73). Prochain ticket : [#52](https://github.com/Didi121/pharmacie-360/issues/52) (SA-01).
> Les issues existent déjà (compte de Sambo, #52 à #72). **Ne pas relancer** `docs/super-admin/creer-issues.py` : un second passage créerait des doublons.
> Labels : `super-admin`, `taille-S` / `taille-M` / `taille-L`, `phase-A` … `phase-F`. Pas de jalon GitHub : le label de phase le remplace.
> Taille : **S** un seul module et peu de fichiers, **M** une tranche verticale testable, **L** un protocole ou un cycle entier.

L'ordre est celui de l'épique. Parmi les issues **ouvertes et non bloquées**, l'agent prend le plus petit numéro SA.

Règle commune, répétée parce qu'un agent n'ouvre souvent qu'une issue :

- branche `cursor/<sujet>-350c` à partir de `main` à jour, une PR, pas de merge ;
- tests du ticket écrits **avant** le code de production, puis `pytest` racine vert ;
- si le ticket ajoute `console/tests/`, les lancer aussi et les ajouter à la CI ;
- ne pas casser le hors-ligne, les triggers d'audit, `ROLES`, ni `GET /api/sante` ;
- une migration d'officine = +1 à `SCHEMA_VERSION`, recette du plan [§6.10](PLAN-SUPER-ADMIN.md#recette-migration) ;
- cocher ici, dans `suivi-progression.md`, et fermer l'issue avec `Closes #n`.

---

## Carte

| Ticket | Issue | Phase | Taille | Dépend de |
|---|---|---|---|---|
| SA-01 Identité locale | [#52](https://github.com/Didi121/pharmacie-360/issues/52) | A | M | — |
| SA-02 Licence locale | [#53](https://github.com/Didi121/pharmacie-360/issues/53) | A | M | SA-01 |
| SA-03 Instantané de santé | [#54](https://github.com/Didi121/pharmacie-360/issues/54) | A | M | SA-01 |
| SA-04 Trace des sauvegardes | [#55](https://github.com/Didi121/pharmacie-360/issues/55) | A | M | SA-01 |
| SA-05 File de remontée | [#56](https://github.com/Didi121/pharmacie-360/issues/56) | A | M | SA-03, SA-04 |
| SA-06 Socle console | [#57](https://github.com/Didi121/pharmacie-360/issues/57) | B | M | SA-05 |
| SA-07 Données console | [#58](https://github.com/Didi121/pharmacie-360/issues/58) | B | M | SA-06 |
| SA-08 Authentification mutuelle | [#59](https://github.com/Didi121/pharmacie-360/issues/59) | B | L | SA-07 |
| SA-09 Activation de la licence | [#60](https://github.com/Didi121/pharmacie-360/issues/60) | B | L | SA-02, SA-08 |
| SA-10 Remontée santé et sauvegardes | [#61](https://github.com/Didi121/pharmacie-360/issues/61) | B | M | SA-05, SA-09 |
| SA-11 Copie filtrée du journal | [#62](https://github.com/Didi121/pharmacie-360/issues/62) | B | M | SA-10 |
| SA-12 Écran du parc | [#63](https://github.com/Didi121/pharmacie-360/issues/63) | B | M | SA-10, SA-11 |
| SA-13 Paquet signé | [#64](https://github.com/Didi121/pharmacie-360/issues/64) | C | M | SA-12 |
| SA-14 Installation et retour arrière | [#65](https://github.com/Didi121/pharmacie-360/issues/65) | C | L | SA-04, SA-09, SA-13 |
| SA-15 Compte-rendu de mise à jour | [#66](https://github.com/Didi121/pharmacie-360/issues/66) | C | S | SA-10, SA-14 |
| SA-16 Accès maintenance local | [#67](https://github.com/Didi121/pharmacie-360/issues/67) | D | M | SA-15 |
| SA-17 Maintenance côté console | [#68](https://github.com/Didi121/pharmacie-360/issues/68) | D | M | SA-16 |
| SA-18 Consentement | [#69](https://github.com/Didi121/pharmacie-360/issues/69) | E | M | SA-17 |
| SA-19 Plusieurs officines | [#70](https://github.com/Didi121/pharmacie-360/issues/70) | F | M | SA-18 |
| SA-20 Suspension et expiration | [#71](https://github.com/Didi121/pharmacie-360/issues/71) | F | M | SA-09, SA-19 |
| SA-21 Opérateurs Super admin | [#72](https://github.com/Didi121/pharmacie-360/issues/72) | F | S | SA-07, SA-19 |

L'épique qui les liste dans cet ordre : [#73](https://github.com/Didi121/pharmacie-360/issues/73).

---

<a id="phase-a"></a>

## Phase A — Officine autonome

Utile le jour où Sambo ouvre, **sans** console en ligne. Aucune vente n'est bloquée. Aucun appel réseau.

<a id="sa-01"></a>

## SA-01 — Identité locale de l'officine

- **Issue :** [#52](https://github.com/Didi121/pharmacie-360/issues/52)
- **Phase :** A — Officine autonome
- **Taille :** M
- **Dépend de :** aucune
- **Plan :** [identité](PLAN-SUPER-ADMIN.md#identite-officine), [recette de migration](PLAN-SUPER-ADMIN.md#recette-migration)

### Objectif

L'officine a un nom, une ville et un identifiant public stable, enregistrés sur place par le pharmacien.

### Périmètre

- Migration `SCHEMA_VERSION` 1 → 2. Table `officine`, une seule ligne (`id` = 1), colonnes du plan §6.1. `CREATE TABLE IF NOT EXISTS` aussi dans `schema.sql`.
- Fonctions dans un module nouveau `serveur/core/officine.py` : lire, enregistrer (création ou mise à jour de la même ligne).
- `GET` et `PUT /api/officine`, permission `gerer_acces`.
- Journal `identite_officine` (nom, ville ; pas de secret).
- Écran web minimal, visible seulement avec `gerer_acces`.
- Hors périmètre : terminal, réseau, licence, clé cryptographique.

### Critères d'acceptation

- [ ] Une base en version 1 sans table `officine` passe en version 2 par `migrations.appliquer()`, table présente, deuxième appel sans effet.
- [ ] Deux enregistrements ne créent pas une deuxième ligne.
- [ ] `id_public` est un UUID et ne change pas lors d'une correction de nom.
- [ ] Sans jeton : 401. Sans `gerer_acces` : 403. Avec : 200.
- [ ] Une ligne de journal est ajoutée, et un UPDATE sur `journal` est toujours rejeté par le trigger.
- [ ] `GET /api/sante` a les mêmes clés qu'avant ce ticket.
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- `tests/test_officine_identite.py` : migration depuis v1, unicité de la ligne, UUID stable, journal, 401/403.
- Étendre le test de santé publique : les clés `etat`, `monnaie`, `fiscalite` sont exactement celles d'aujourd'hui.

### Risques de régression

- Casser `test_base_ancienne_sans_version_est_marquee` si la migration n'est pas idempotente.
- Poser les triggers du journal avant la migration (interdit : `initialiser_base` les pose après).
- Ajouter un cinquième rôle pour « gérer l'identité ».

---

<a id="sa-02"></a>

## SA-02 — Licence locale, sans bloquer la caisse

- **Issue :** [#53](https://github.com/Didi121/pharmacie-360/issues/53)
- **Phase :** A
- **Taille :** M
- **Dépend de :** SA-01
- **Plan :** [licence locale](PLAN-SUPER-ADMIN.md#licence-locale), [clé](PLAN-SUPER-ADMIN.md#cle)

### Objectif

Le pharmacien saisit une clé. L'officine en garde l'empreinte, un aperçu et un statut `en_attente`. Les ventes continuent.

### Périmètre

- Schéma v3, table `licence_locale` (une ligne) : empreinte SHA-256, 4 derniers caractères, `formule` défaut `essai`, `expire_le` vide, `statut`, `verifiee_le` vide.
- `POST /api/officine/licence` avec la clé en clair dans le corps HTTPS local, permission `gerer_acces`. Refus si l'identité n'existe pas (409, message français).
- Format `P360-XXXX-XXXX-XXXX`, alphabet du plan §11.1. Clé mauvaise : 422, message français, rien n'est écrit.
- Journal `licence_enregistree` avec l'aperçu seulement.
- Écran web : saisie + affichage « clé …ABCD · en attente ».
- Hors périmètre : appel à la console, blocage des ventes, prix.

### Critères d'acceptation

- [ ] La base ne contient pas la clé en clair (recherche du texte saisi dans le fichier sqlite : absente).
- [ ] Le journal ne contient pas la clé en clair.
- [ ] Une vente test réussit alors que le statut est `en_attente`.
- [ ] `PHARMACIE_CONSOLE_URL` n'est pas lue : aucun socket n'est ouvert (test par absence d'URL et par faux DNS si l'agent est tenté d'appeler).
- [ ] 401 / 403 comme SA-01.
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Format refusé, format accepté, empreinte ≠ clé, aperçu = 4 derniers caractères, vente toujours possible, 409 sans identité, clé absente du journal.

### Risques de régression

- Logger le corps HTTP (la clé y est).
- Refuser `POST /api/ventes` « parce que la licence n'est pas active » : interdit avant SA-20, et SA-20 ne le fera pas dans l'état `en_attente`.

---

<a id="sa-03"></a>

## SA-03 — Instantané de santé

- **Issue :** [#54](https://github.com/Didi121/pharmacie-360/issues/54)
- **Phase :** A
- **Taille :** M
- **Dépend de :** SA-01
- **Plan :** [santé](PLAN-SUPER-ADMIN.md#sante), question 12

### Objectif

Le pharmacien voit, sur une route authentifiée, la version, le schéma, la taille de la base et l'espace disque. La route publique ne change pas.

### Périmètre

- Fichier `VERSION` à la racine, contenu `0.3.0`. `serveur/main.py` le lit pour le champ FastAPI `version` (la valeur reste `0.3.0`).
- Schéma v4, table `instantanes_sante` (au plus 48 lignes).
- Fonction qui mesure et enregistre. Elle ne fait aucun appel réseau.
- `GET /api/officine/sante`, permission `gerer_acces`.
- Les codes d'erreur sont une liste fermée. Pas de texte d'exception.
- Hors périmètre : envoi, terminal, modification de `/health`.

### Critères d'acceptation

- [ ] La réponse authentifiée contient `version_application`, `version_schema`, `taille_base_octets`, `espace_disque_libre_octets`, entiers ≥ 0.
- [ ] Elle ne contient aucune clé `prix`, `client`, `vente`, `patient`, `registre`.
- [ ] `GET /api/sante` et `GET /health` gardent exactement leurs clés actuelles.
- [ ] 401 / 403.
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Forme du JSON, plafond de 48 lignes, absence de réseau (monkeypatch `socket` qui échoue si appelé), égalité des clés publiques.

### Risques de régression

- Enrichir `/api/sante` « pour faire simple » et exposer le chemin du disque ou la taille à un visiteur non connecté.
- Changer le numéro de version en `0.19.0` sans accord (question 12).

---

<a id="sa-04"></a>

## SA-04 — Trace locale des sauvegardes

- **Issue :** [#55](https://github.com/Didi121/pharmacie-360/issues/55)
- **Phase :** A
- **Taille :** M
- **Dépend de :** SA-01
- **Plan :** [sauvegardes](PLAN-SUPER-ADMIN.md#sauvegardes)

### Objectif

Chaque sauvegarde laisse une ligne : succès ou échec, taille, empreinte. Le fichier copié reste la référence, comme aujourd'hui.

### Périmètre

- Schéma v5, table `evenements_sauvegarde`.
- Fonction Python appelée par `scripts/sauvegarde.sh` **après** `backup()`.
- Si cette écriture échoue, le script conserve le fichier et sort quand même en succès dès que la copie existe.
- Si `backup()` échoue, code `sauvegarde_echouee`, pas de texte d'exception libre.
- Journal `sauvegarde` (liste blanche future) : succès, taille, empreinte. Pas le chemin absolu s'il contient un nom d'utilisateur ; un nom de fichier relatif suffit.
- Hors périmètre : envoi du fichier, chiffrement, changement de la rotation des 30 copies.

### Critères d'acceptation

- [ ] Sur une base temporaire, l'empreinte enregistrée égale le SHA-256 du fichier produit.
- [ ] Un échec simulé de l'INSERT ne supprime pas la copie.
- [ ] La rotation « garder 30 » se comporte comme avant (test du script ou de la fonction de rotation extraite).
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Empreinte, taille, code d'échec, copie conservée si le journal de sauvegarde est indisponible (base en lecture seule après la copie, ou fonction isolée).

### Risques de régression

- Remplacer `sqlite3.backup()` par un `cp` du fichier WAL (copie incohérente).
- Bloquer le script quand l'identité d'officine n'est pas encore saisie : la sauvegarde du GUIDE doit rester possible.

---

<a id="sa-05"></a>

## SA-05 — File de remontée hors ligne

- **Issue :** [#56](https://github.com/Didi121/pharmacie-360/issues/56)
- **Phase :** A
- **Taille :** M
- **Dépend de :** SA-03, SA-04
- **Plan :** [file](PLAN-SUPER-ADMIN.md#file-remontee), [file et idempotence](PLAN-SUPER-ADMIN.md#file-et-idempotence)

### Objectif

La santé et les sauvegardes s'empilent dans une file locale, rejouable, sans réseau. La vente n'empile rien.

### Périmètre

- Schéma v6, table `file_remontee` (colonnes du plan §6.5).
- `empiler()` : la même `cle_idempotence` n'écrit qu'une ligne.
- À chaque instantané de santé et à chaque événement de sauvegarde, une ligne est empilée dans la **même** transaction que l'événement quand c'est possible.
- `envoyer_file()` : si `PHARMACIE_CONSOLE_URL` est vide, retour immédiat, lignes conservées, aucun socket.
- Variable documentée dans `.env.example`, vide par défaut. Pas de valeur secrète.
- Hors périmètre : HTTP réel (SA-10), audit (SA-11).

### Critères d'acceptation

- [ ] Deux empilements avec la même clé → une ligne.
- [ ] Une vente de test n'augmente pas le nombre de lignes de la file.
- [ ] URL vide → `envoyer_file()` ne lève pas, ne supprime pas, n'ouvre pas de connexion.
- [ ] Charge > 64 Ko refusée avec le code `charge_trop_grosse`, ligne non envoyée (la règle est déjà appliquée localement).
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Idempotence, vente qui n'empile pas, URL vide, charge trop grosse.

### Risques de régression

- Appeler `envoyer_file()` depuis `enregistrer_vente` ou depuis le milieu d'une requête de caisse.
- Rendre `PHARMACIE_CONSOLE_URL` obligatoire au démarrage : le serveur doit démarrer comme aujourd'hui.

---

<a id="phase-b"></a>

## Phase B — Console et remontée

La caisse reste la source des données. La console ne fait qu'écouter ce qu'on lui envoie.

<a id="sa-06"></a>

## SA-06 — Socle de la console

- **Issue :** [#57](https://github.com/Didi121/pharmacie-360/issues/57)
- **Phase :** B
- **Taille :** M
- **Dépend de :** SA-05
- **Plan :** [architecture](PLAN-SUPER-ADMIN.md#architecture), [rôle](PLAN-SUPER-ADMIN.md#role-super-admin)

### Objectif

Un deuxième programme démarre, avec sa propre base vide et un opérateur, sans lire la base de la pharmacie.

### Périmètre

- Dossier `console/` : application FastAPI, port **8100**, lié à `127.0.0.1` dans l'exemple.
- `console/data/` couvert par le `.gitignore` déjà général `*.db` ; ajouter `console/.env` au `.gitignore` s'il n'y est pas par le motif `.env` (le motif actuel est `.env` sans chemin : il ignore déjà tout `.env`).
- `GET /api/sante` de la console : `{"etat": "ok", "service": "console"}`. Ne pas réutiliser le profil monnaie de la caisse.
- Script `console/scripts/creer_operateur.py` : un compte, mot de passe bcrypt, secret `CONSOLE_SECRET` ≥ 32 caractères sinon refus en mode prod. Même idée que `serveur/main.py`.
- `console/requirements.txt` : FastAPI, uvicorn, bcrypt, PyJWT, pytest. **Pas** `cryptography` dans ce ticket.
- `console/tests/` n'est pas dans `testpaths` de la racine. Étape CI séparée qui lance `pytest` dans `console/` (ou `pytest -c console/pyproject` — l'agent choisit la forme la plus petite et l'écrit dans le ticket au moment de la PR).
- La suite racine n'est pas modifiée dans son décompte de comportement : elle reste verte.
- Hors périmètre : officines, réseau vers la caisse, écran joli.

### Critères d'acceptation

- [ ] La console démarre sans `pharmacie.db`.
- [ ] Un test prouve qu'aucun chemin de la console n'ouvre `serveur/data`.
- [ ] Connexion opérateur : bon mot de passe → jeton ; mauvais → 401 uniforme.
- [ ] La CI lance les deux suites. La racine est verte.
- [ ] Aucun secret d'exemple réel : `console/.env.example` avec des valeurs factices.

### Tests à écrire d'abord

- Santé console, création d'opérateur, rejet d'un secret trop court en mode prod, login.

### Risques de régression

- Ajouter `console` à `testpaths` et faire échouer la racine parce qu'une fixture pharmacie manque.
- Importer `serveur.core.base_donnees` depuis la console.

---

<a id="sa-07"></a>

## SA-07 — Données console : officines, licences, journal

- **Issue :** [#58](https://github.com/Didi121/pharmacie-360/issues/58)
- **Phase :** B
- **Taille :** M
- **Dépend de :** SA-06
- **Plan :** [modèle console](PLAN-SUPER-ADMIN.md#donnees-console)

### Objectif

La console a les tables du parc et un journal qu'on ne peut ni modifier ni effacer.

### Périmètre

- Tables du plan §5 qui ne dépendent pas encore du protocole : `operateurs` (si le ticket SA-06 a utilisé une table plus petite, l'aligner), `officines`, `licences`, `journal_console`, `nonces` peut attendre SA-08.
- Triggers append-only sur `journal_console`, testés comme ceux de l'officine.
- Fonctions : créer une licence (clé montrée une fois au retour du script, seule l'empreinte est insérée), lister les officines (vide au début).
- Aucune colonne de vente, de client ou de prix.
- Hors périmètre : HTTP d'activation (SA-09), écran (SA-12).

### Critères d'acceptation

- [x] La clé en clair n'est pas relisible après le script (seule l'empreinte est en base).
- [x] UPDATE et DELETE sur `journal_console` lèvent l'erreur du trigger.
- [x] Deux licences ne partagent pas la même empreinte.
- [x] Le code ne contient pas d'identifiant ou de nom d'officine privilégiée (test ou revue listée dans la PR : recherche de `sambo` dans `console/` sans faux positif dans un commentaire de plan).

### Tests à écrire d'abord

- Émission de clé, unicité, append-only, schéma sans table `ventes` / `clients` / `registre_controles`.

### Risques de régression

- Réutiliser `PHARMACIE_SECRET` de l'officine.
- Copier les triggers en les affaiblissant (clause qui laisserait passer un UPDATE).

---

<a id="sa-08"></a>

## SA-08 — Authentification mutuelle

- **Issue :** [#59](https://github.com/Didi121/pharmacie-360/issues/59)
- **Phase :** B
- **Taille :** L
- **Dépend de :** SA-07
- **Plan :** [messages signés](PLAN-SUPER-ADMIN.md#messages-signes), question 6

### Objectif

La console n'accepte une remontée que si la signature, l'heure et le nonce sont bons. La réponse est signée aussi.

### Périmètre

- Dépendance `cryptography` **dans `console/requirements.txt` seulement** (pas encore dans la racine : l'officine signe à SA-09).
- Chaîne canonique exacte du plan §7.2. Tests avec vecteur fixe (clé, corps, horodatage, nonce, signature attendue) pour que SA-09 reproduise les mêmes octets.
- Table `nonces`. Rejet si écart d'horloge > 5 min, nonce rejoué, mauvaise clé, corps modifié.
- Clé publique de test enregistrée sur l'officine de test. Pas de clé privée dans git : le vecteur de test est généré dans le test (ou une clé de test clairement factice, non utilisée en production).
- Hors périmètre : activation par clé de licence (SA-09), file réelle de l'officine.

### Critères d'acceptation

- [x] Requête bien signée → 200.
- [x] Un octet modifié dans le corps → 401.
- [x] Même nonce renvoyé → 401.
- [x] Horodatage à +10 min → 401.
- [x] Réponse vérifiable avec la clé publique de la console.
- [x] `requirements.txt` de la racine a reçu `cryptography` au ticket SA-09 (prévu ensuite).
- [x] `pytest` racine toujours vert, tests console verts.

### Tests à écrire d'abord

- Les quatre cas ci-dessus, plus le vecteur canonique figé (chaîne de cinq lignes).

### Risques de régression

- Désactiver la vérification TLS « en dev » dans le code de production.
- Accepter une signature sans épingler la clé (n'importe quelle clé fraîche).

---

<a id="sa-09"></a>

## SA-09 — Activation de la licence

- **Issue :** [#60](https://github.com/Didi121/pharmacie-360/issues/60)
- **Phase :** B
- **Taille :** L
- **Dépend de :** SA-02, SA-08
- **Plan :** [activation](PLAN-SUPER-ADMIN.md#activation), [clés](PLAN-SUPER-ADMIN.md#cles)

### Objectif

Le pharmacien active la clé. La console retient la clé publique de l'officine. L'officine épingle la clé publique de la console. On peut réessayer sans créer une deuxième officine.

### Périmètre

- `cryptography` ajoutée à `requirements.txt` racine. La PR le dit explicitement (règle `agent.md` : dépendance nouvelle).
- Clé privée `serveur/data/cles/officine.key` en `0600`, jamais git.
- `POST /api/activation` côté console, règles du plan §7.1, y compris le message unique « Clé refusée » et la limite de 5 essais.
- Côté officine : bouton ou seconde saisie. La clé n'est pas stockée. Succès → `statut = active`, `expire_le`, `verifiee_le`, clé publique console.
- Même clé et même clé publique → même ligne console (idempotent).
- Même clé et **autre** clé publique → 409.
- URL vide : le bouton dit « Console non configurée » et ne bloque pas la caisse.
- Hors périmètre : envoi de la file (SA-10), blocage des ventes à l'expiration (SA-20).

### Critères d'acceptation

- [x] Après succès, la console a la clé publique et l'empreinte, pas la clé de licence.
- [x] Un second appel identique ne crée pas une deuxième officine.
- [x] Une clé inconnue et une clé déjà volée par une autre clé publique ne se distinguent pas par un message différent côté client (le 409 « autre clé » peut être distinct du 401 « refusée » : le plan le permet ; le 401 ne dit pas « clé inconnue » versus « mauvaise empreinte »).
- [x] Vente toujours possible en `en_attente` et juste après activation (l'expiration future ne bloque pas).
- [x] Tests racine verts **avec** la dépendance installée. CI racine installe `requirements.txt` donc voit la nouvelle ligne.

### Tests à écrire d'abord

- Activation heureuse, rejeu idempotent, mauvaise clé, clé liée à une autre clé publique, URL vide, absence de la clé en clair dans les deux bases et dans les journaux.

### Risques de régression

- Écrire la clé dans `journal` ou dans un log uvicorn de test qui finirait dans un fixture versionné.
- Rendre la dépendance obligatoire au point que `pytest` sans réseau d'installation échoue : elle doit être dans `requirements.txt`, pas téléchargée au runtime.

---

<a id="sa-10"></a>

## SA-10 — Remontée de la santé et des sauvegardes

- **Issue :** [#61](https://github.com/Didi121/pharmacie-360/issues/61)
- **Phase :** B
- **Taille :** M
- **Dépend de :** SA-05, SA-09
- **Plan :** [contenu](PLAN-SUPER-ADMIN.md#contenu-remontee), [idempotence](PLAN-SUPER-ADMIN.md#file-et-idempotence)

### Objectif

La file part vers la console quand l'URL est réglée et la licence active. Un échec réseau laisse la file intacte. Un doublon ne crée pas une deuxième ligne console.

### Périmètre

- Envoi signé des types `sante` et `sauvegarde` seulement.
- Réessais du plan (30 s, 2 min, 10 min, 1 h, plafond 6 h). Les tests injectent l'horloge, ils n'attendent pas vraiment 6 h.
- Console : table `remontees`, UNIQUE(officine, clé d'idempotence), réponse 200 identique au rejeu.
- L'envoi n'est pas appelé par `POST /api/ventes`.
- Hors périmètre : lignes d'audit (SA-11), écran (SA-12).

### Critères d'acceptation

- [ ] Console joignable : la ligne locale reçoit `envoye_le` et la console a une `remontees`.
- [ ] Second envoi de la même clé : toujours une seule ligne console.
- [ ] Console coupée (port fermé) : la vente répond, la file conserve la ligne, `tentatives` augmente.
- [ ] Le corps ne contient pas de nom de médicament ni de montant.
- [ ] `pytest` racine vert, tests console verts.

### Tests à écrire d'abord

- Aller-retour avec une console de test (TestClient ou socket local), rejeu, panne, absence de données métier dans le JSON.

### Risques de régression

- Timeout long sur le chemin de la caisse. L'envoi a son propre budget de temps et ne s'exécute pas dans la requête de vente.
- Envoyer le fichier `.db` « pour vérifier l'empreinte ».

---

<a id="sa-11"></a>

## SA-11 — Copie filtrée du journal d'audit

- **Issue :** [#62](https://github.com/Didi121/pharmacie-360/issues/62)
- **Phase :** B
- **Taille :** M
- **Dépend de :** SA-10
- **Plan :** [liste blanche](PLAN-SUPER-ADMIN.md#liste-blanche), [registre](PLAN-SUPER-ADMIN.md#registre-jamais)

### Objectif

La console reçoit une copie lisible des actions techniques, et rien d'autre. Le journal local reste la pièce d'origine, inaltérable.

### Périmètre

- Type de file `audit`. Table console `copies_journal`, UNIQUE(officine, id local du journal).
- Liste blanche **exacte** du plan §8.1. Le code de la liste vit à un seul endroit, couvert par un test.
- Les actions métier ne sont pas empilées, même sous forme de compteur.
- Aucune lecture de `registre_controles` dans le module de remontée (test par revue automatisée : le module n'importe pas le registre et une base qui contient une ligne de registre ne la voit pas apparaître dans la file).
- La copie est en lecture seule côté API console (pas de route DELETE/PUT).
- Hors périmètre : les cases de consentement qui élargissent la liste (SA-18). Sans ce ticket-là, la liste reste fermée.

### Critères d'acceptation

- [ ] Une `connexion` locale se retrouve sur la console avec le même id local, le même nom d'auteur, le même texte.
- [ ] Une `vente`, un `ajout_client` et une `modification_medicament` ne créent aucune ligne de file.
- [ ] Une ligne de `registre_controles` ne crée aucune ligne de file.
- [ ] Rejeu : une seule copie console.
- [ ] UPDATE du journal local toujours interdit.
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Liste blanche, liste noire (vente, client, prix), registre absent, idempotence, trigger local intact.

### Risques de régression

- Copier `SELECT * FROM journal` « temporairement ».
- Envoyer `details` d'une action de la liste blanche qui aurait été enrichie plus tard avec un prix : le test de la liste doit échouer si `modification_medicament` y est ajoutée.

---

<a id="sa-12"></a>

## SA-12 — Écran console : parc et dernière remontée

- **Issue :** [#63](https://github.com/Didi121/pharmacie-360/issues/63)
- **Phase :** B
- **Taille :** M
- **Dépend de :** SA-10, SA-11
- **Plan :** [rôle](PLAN-SUPER-ADMIN.md#role-super-admin)

### Objectif

L'opérateur voit chaque officine : nom, version, âge de la dernière santé, dernière sauvegarde réussie ou non, statut de licence. Il peut ouvrir l'audit filtré. Il ne voit pas de vente.

### Périmètre

- Pages serveur par la console (HTML simple, sans framework lourd, dans l'esprit du client web existant) **ou** JSON + une page unique. Pas de nouveau framework JS.
- Connexion opérateur obligatoire.
- Colonnes affichées limitées au technique. Un test de la route JSON échoue si une clé `prix`, `client`, `patient` ou `registre` apparaît.
- Hors périmètre : édition de l'officine, suspension (SA-20), publication de paquet (SA-13 peut ajouter son bouton plus tard ; cet écran a seulement la liste).

### Critères d'acceptation

- [ ] Deux officines de test apparaissent, isolées (les lignes d'audit de l'une ne sont pas dans le détail de l'autre).
- [ ] Sans jeton opérateur : 401.
- [ ] Le HTML ou le JSON de la liste ne contient pas le mot de passe, la clé de licence, ni un nom de patient de fixture.
- [ ] `pytest` racine vert (cet écran ne doit pas changer la caisse).

### Tests à écrire d'abord

- Liste, isolation des copies d'audit, 401, absence des clés interdites.

### Risques de régression

- Réutiliser le jeton pharmacie pour l'écran console (secrets et tables différents).

---

<a id="phase-c"></a>

## Phase C — Mises à jour

<a id="sa-13"></a>

## SA-13 — Paquet de mise à jour signé

- **Issue :** [#64](https://github.com/Didi121/pharmacie-360/issues/64)
- **Phase :** C
- **Taille :** M
- **Dépend de :** SA-12
- **Plan :** [paquet](PLAN-SUPER-ADMIN.md#paquet)

### Objectif

Le Super admin publie une archive dont l'empreinte et la signature sont vérifiables. Une archive modifiée est refusée.

### Périmètre

- Table `paquets`. Script ou route « publier » qui construit le `.tar.gz` en excluant `.git`, `.venv`, `.env`, `serveur/data`, `console/data`, `*.db`, `captures`.
- Manifeste du plan §9.1. Clé de publication distincte de la clé de session, fichier `0600` ou variable d'environnement, absente de git.
- Route de téléchargement authentifiée par la signature d'officine (l'officine déjà activée peut télécharger). L'écran opérateur liste les paquets.
- Retrait : `retire_le` renseigné, l'officine ne télécharge plus ce paquet. Pas de DELETE physique obligatoire.
- Journal console `publication_paquet` / `retrait_paquet`.
- Le numéro de version est celui du fichier `VERSION` **au moment de la publication**. Ne pas inventer `0.19.0` dans le code : le test publie la version lue dans le fichier.
- Hors périmètre : installer sur l'officine (SA-14).

### Critères d'acceptation

- [ ] L'archive ne contient ni `.env`, ni `pharmacie.db`, ni `console.db`.
- [ ] Signature valide → empreinte conforme au manifeste.
- [ ] Un octet changé → vérification refusée.
- [ ] Opérateur non connecté → 401. Officine non activée → 401.
- [ ] `pytest` racine vert, tests console verts.

### Tests à écrire d'abord

- Contenu de l'archive, signature, octet modifié, 401.

### Risques de régression

- Committer la clé privée de publication ou un paquet de test qui embarque `.env`.
- Signer avec la clé de session d'un opérateur (un changement de mot de passe casserait la confiance des paquets).

---

<a id="sa-14"></a>

## SA-14 — Installation à la fermeture, sauvegarde, retour arrière

- **Issue :** [#65](https://github.com/Didi121/pharmacie-360/issues/65)
- **Phase :** C
- **Taille :** L
- **Dépend de :** SA-04, SA-09, SA-13
- **Plan :** [fenêtre](PLAN-SUPER-ADMIN.md#fenetre), [étapes](PLAN-SUPER-ADMIN.md#etapes-maj)

### Objectif

L'officine installe un paquet vérifié à l'heure de fermeture, après une sauvegarde, et revient en arrière toute seule si la nouvelle version ne répond pas.

### Périmètre

- Heure par défaut 22 h 30 `Africa/Porto-Novo`, fenêtre 2 h, réglable par `gerer_acces`.
- Report si une session a `derniere_activite` dans les 15 dernières minutes.
- Bouton « Installer maintenant » pour le pharmacien, même séquence.
- Étapes du plan §9.3 sur un répertoire temporaire dans les tests (pas le dépôt de développement).
- Sauvegarde dédiée hors rotation des 30.
- Échec injecté de migration ou de santé → symlink `courant` restauré, fichier de base restauré, `user_version` revenu, journal `mise_a_jour_retour_arriere`.
- Santé réussie → plus de retour automatique. Le test qui « vend » après la santé prouve que la sauvegarde d'avant n'écrase pas cette vente.
- systemd est optionnel : les tests appellent une fonction, pas `systemctl`.
- Hors périmètre : compte-rendu réseau (SA-15), retour arrière manuel plusieurs jours après.

### Critères d'acceptation

- [ ] Signature invalide : rien n'est extrait, la base est inchangée.
- [ ] Échec de santé : la base d'après contient les mêmes ventes que la base d'avant, l'ancien code est de nouveau `courant`.
- [ ] Succès : `user_version` égale la cible du manifeste, journal `mise_a_jour_reussie`.
- [ ] Une session active reporte l'installation automatique.
- [ ] Le dossier qui contient `pharmacie.db` n'est pas vidé par l'extraction (test avec un fichier sentinelle).
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Signature refusée, rollback migration, rollback santé, pas de rollback après vente post-santé, report si session active, sentinelle de base intacte.

### Risques de régression

- Lancer la mise à jour dans le processus qui sert la caisse et couper les tests en cours.
- Restaurer un `.db` sans supprimer les fichiers `-wal` / `-shm` (le GUIDE §4 le demande : le test de restauration le fait).
- Migrer la base **réelle** du développeur. Les tests utilisent `tmp_path` uniquement.

---

<a id="sa-15"></a>

## SA-15 — Compte-rendu de mise à jour

- **Issue :** [#66](https://github.com/Didi121/pharmacie-360/issues/66)
- **Phase :** C
- **Taille :** S
- **Dépend de :** SA-10, SA-14
- **Plan :** [contenu de la remontée](PLAN-SUPER-ADMIN.md#contenu-remontee)

### Objectif

La console affiche, pour chaque officine, si la mise à jour a réussi, a échoué ou est revenue en arrière.

### Périmètre

- Type de file `mise_a_jour`, empilé à la fin de SA-14.
- Table `deploiements` mise à jour.
- L'écran de SA-12 gagne une colonne ou une ligne de statut.
- Hors périmètre : nouvel écran complet.

### Critères d'acceptation

- [ ] Un succès local devient un déploiement `reussi` sur la console.
- [ ] Un retour arrière local devient `retour_arriere` avec un code, pas une pile d'exception.
- [ ] Rejeu idempotent.
- [ ] `pytest` racine vert.

### Tests à écrire d'abord

- Les deux statuts et le rejeu.

### Risques de régression

- Envoyer le journal d'exception brut (peut contenir un chemin ou une donnée).

---

<a id="phase-d"></a>

## Phase D — Maintenance temporaire

<a id="sa-16"></a>

## SA-16 — Accès maintenance ouvert par le pharmacien

- **Issue :** [#67](https://github.com/Didi121/pharmacie-360/issues/67)
- **Phase :** D
- **Taille :** M
- **Dépend de :** SA-15
- **Plan :** [maintenance](PLAN-SUPER-ADMIN.md#maintenance)

### Objectif

Le pharmacien ouvre une porte temporaire. Le jeton n'est pas un jeton de caisse. Il expire tout seul. Le journal local l'écrit.

### Périmètre

- Schéma : table `acces_maintenance` (version suivante, une seule migration).
- `POST /api/maintenance/acces` : motif ≥ 10 caractères, durée ≤ 120 minutes, permission `gerer_acces`.
- Réponse : jeton en clair **une fois**. Base : empreinte seulement.
- Journal `ouverture_acces_maintenance` et, à l'échéance ou au `POST` de fermeture, `fermeture_acces_maintenance`.
- Les routes de maintenance acceptent ce jeton et refusent vente, stock en écriture, registre, export, comptes.
- Elles acceptent : santé détaillée, lecture du journal filtré par la liste blanche, déclenchement de la sauvegarde.
- Un vendeur reçoit 403.
- Hors périmètre : transport jusqu'à la console (SA-17). L'écran local montre le code même si la console est absente.

### Critères d'acceptation

- [x] Le jeton n'est pas dans la base ni dans le journal (recherche du texte).
- [x] À expiration, la même requête de santé maintenance passe de 200 à 401.
- [x] Le jeton ne peut pas `POST /api/ventes` (403 ou 401, jamais 201).
- [x] Motif trop court : 422, aucune ligne.
- [x] Trigger du journal intact.
- [x] `pytest` racine vert.

### Tests à écrire d'abord

- Ouverture, secret absent de la base, expiration (horloge injectée), refus de vente, 403 vendeur, motif court.

### Risques de régression

- Réutiliser la table `sessions` et mélanger le jeton avec un `jti` de pharmacien.
- Laisser la durée à 0 « illimitée ».

---

<a id="sa-17"></a>

## SA-17 — Maintenance côté console

- **Issue :** [#68](https://github.com/Didi121/pharmacie-360/issues/68)
- **Phase :** D
- **Taille :** M
- **Dépend de :** SA-16
- **Plan :** [maintenance](PLAN-SUPER-ADMIN.md#maintenance)

### Objectif

Quand le pharmacien ouvre l'accès, la console le sait. L'opérateur s'en sert jusqu'à l'échéance, et chaque usage est écrit des deux côtés.

### Périmètre

- Annonce signée (type `maintenance`) : motif, échéance, empreinte. Pas le jeton dans `journal_console`.
- Le jeton est transmis à la console par ce canal pour qu'elle puisse appeler l'officine **pendant** l'ouverture. Stockage console : mémoire ou colonne chiffrée avec une clé de la console, **effacé** à la fermeture. Le plan interdit qu'il reste en clair dans un log.
- L'opérateur ne peut pas ouvrir l'accès lui-même (pas de route console « forcer »).
- Action autorisée de bout en bout dans le test : demander la santé détaillée. Action interdite : export des ventes.
- Hors périmètre : shell SSH, Tailscale du client.

### Critères d'acceptation

- [x] Sans ouverture du pharmacien, la console n'a aucun jeton et l'appel maintenance échoue.
- [x] Avec ouverture, la santé détaillée est lisible par l'opérateur, puis ne l'est plus après fermeture ou expiration.
- [x] `journal` de l'officine et `journal_console` ont chacun une ligne d'ouverture et une ligne de fermeture.
- [x] Aucun passe-droit si le nom de l'officine contient « Sambo ».
- [x] `pytest` racine vert.

### Tests à écrire d'abord

- Refus sans ouverture, succès puis expiration, journaux des deux côtés, export ventes refusé.

### Risques de régression

- Journaliser le jeton « pour dépanner ».
- Ouvrir un port d'écoute nouveau sur l'officine. L'opérateur passe par l'URL déjà utilisée (Tailscale de l'officine **ou** canal sortant). Le ticket documente le canal retenu dans la PR : défaut, l'officine continue d'appeler la console (les actions sont des demandes en attente que l'agent de remontée va chercher), pour ne pas écouter un port nouveau. C'est le défaut à coder : **pas de port entrant**.

---

<a id="phase-e"></a>

## Phase E — Consentement

Le refus par défaut existe depuis SA-11. Cette phase ajoute le oui explicite.

<a id="sa-18"></a>

## SA-18 — Consentement explicite du pharmacien

- **Issue :** [#69](https://github.com/Didi121/pharmacie-360/issues/69)
- **Phase :** E
- **Taille :** M
- **Dépend de :** SA-17
- **Plan :** [consentement](PLAN-SUPER-ADMIN.md#consentement)

### Objectif

Le pharmacien peut autoriser, pour une durée, la copie des audits `ventes`, `clients` ou `prix`. Sans case cochée, rien de tout cela ne part. Il peut révoquer tout de suite.

### Périmètre

- Table locale `consentements` + table console. Migration d'officine +1.
- Trois catégories seulement. Durée 1 à 30 jours. Permission `gerer_acces`.
- Journal `consentement_accorde` et `consentement_revoque` (liste blanche : ils partent).
- L'empilement des actions métier suit la case. Case absente, échue ou révoquée : pas d'empilement, et la console répond 403 si une charge de cette catégorie arrive quand même.
- Le registre reste exclu. Un test tente de consentir `registre` et reçoit 422.
- L'opérateur console ne peut pas créer le consentement.
- Hors périmètre : facturation de cette option.

### Critères d'acceptation

- [x] Sans case, une `vente` ne part toujours pas (le test de SA-11 reste vert).
- [x] Avec case `ventes` non échue, la ligne `vente` part ; la ligne `ajout_client` ne part pas.
- [x] Après révocation, une nouvelle `vente` ne part plus. La copie déjà reçue reste (on n'efface pas l'audit console) mais est marquée d'un indicateur « consentement terminé » si l'écran l'affiche ; le minimum est : plus aucun nouvel envoi.
- [x] Case `prix` : `modification_medicament` qui contient un montant part ; sans la case, elle ne part pas.
- [x] Durée 31 jours → 422.
- [x] `pytest` racine vert.

### Tests à écrire d'abord

- Refus par défaut, une catégorie n'entraîne pas les autres, révocation, durée, catégorie inconnue, 403 console si la charge arrive hors consentement.

### Risques de régression

- Élargir la liste blanche « pour que le test passe » au lieu d'ajouter la catégorie.
- Effacer `copies_journal` à la révocation (l'audit déjà reçu fait partie du journal console : on arrête, on n'efface pas).

---

<a id="phase-f"></a>

## Phase F — Plusieurs clients

<a id="sa-19"></a>

## SA-19 — Plusieurs officines, sans passe-droit

- **Issue :** [#70](https://github.com/Didi121/pharmacie-360/issues/70)
- **Phase :** F
- **Taille :** M
- **Dépend de :** SA-18
- **Plan :** décision 6, [non-régression](PLAN-SUPER-ADMIN.md#non-regression)

### Objectif

Deux officines coexistent sur la console sans se voir. Le code qui servirait la pharmacie de Sambo est le même que pour n'importe quel client.

### Périmètre

- Jeu de tests : officine A et officine B, deux clés, deux clés publiques, deux files.
- Un opérateur voit les deux dans la liste (c'est son métier) mais une route « détail » ne mélange pas les journaux.
- Une officine qui présente l'identité de l'autre est refusée (signature).
- Test explicite : aucune fonction de licence ne prend un paramètre « privilégiée ». Recherche automatisée dans `serveur/` et `console/` : pas de comparaison au nom `sambo` ni à un UUID en dur qui court-circuiterait la licence. Les documents `docs/super-admin/` ont le droit de citer Sambo.
- Hors périmètre : écran commercial, prix, paiement.

### Critères d'acceptation

- [x] La remontée de A n'apparaît pas dans le détail de B.
- [x] La signature de A refusée sur l'URL de B.
- [x] Suspendre A (préparation de SA-20 : le statut console de A peut déjà être écrit) ne change pas le statut de B.
- [x] Le test « pas de passe-droit » est vert.
- [x] `pytest` racine vert.

### Tests à écrire d'abord

- Isolation, signature croisée, absence de constante privilégiée.

### Risques de régression

- Filtrer `WHERE nom !=` dans un test pour le faire passer, au lieu de supprimer le passe-droit.
- Partager une clé privée de test entre les deux officines.

---

<a id="sa-20"></a>

## SA-20 — Suspension et expiration effectives

- **Issue :** [#71](https://github.com/Didi121/pharmacie-360/issues/71)
- **Phase :** F
- **Taille :** M
- **Dépend de :** SA-09, SA-19
- **Plan :** [états de licence](PLAN-SUPER-ADMIN.md#etats-licence), questions 1 et 2

### Objectif

Une licence échue ou suspendue empêche les **nouvelles** ventes, pas la lecture ni la sauvegarde. Sans console configurée, rien ne change. L'état `en_attente` ne bloque pas.

### Périmètre

- Bouton console « Suspendre » / « Rétablir », motif obligatoire, journal console, annonce dans la prochaine réponse signée.
- Côté officine : à chaque réponse, mise à jour de `licence_locale`.
- Règle de vente : refus français si `active` est faux **et** que l'état n'est pas `en_attente` **et** que l'URL console est non vide. Expiration jugée avec l'horloge Porto-Novo.
- Grâce : si `verifiee_le` a plus de 14 jours **et** qu'une activation a déjà eu lieu, même refus.
- Bandeau 7 jours avant `expire_le` (champ dans la santé authentifiée ou la réponse de connexion du pharmacien).
- Lecture du stock, sauvegarde, connexion pharmacien : toujours possibles.
- Hors périmètre : paiement, suppression de données, blocage de la connexion.

### Critères d'acceptation

- [x] URL vide + licence absente → vente 201 (comportement historique).
- [x] `en_attente` + URL vide ou console muette **avant** toute activation → vente 201.
- [x] `expire_le` hier → vente refusée, `GET /api/medicaments` encore 200, sauvegarde encore possible.
- [x] Suspension vue au prochain échange → vente refusée. L'autre officine vend toujours.
- [x] 15 jours sans contact après activation → vente refusée. 13 jours → vente acceptée.
- [x] Aucune ligne de `ventes` ou de `journal` en trop quand la vente est refusée (transaction non commencée, ou annulée).
- [x] `pytest` racine vert, y compris tous les tests de vente existants (ils n'ont pas d'URL console).

### Tests à écrire d'abord

- Les six cas d'acceptance ci-dessus, plus « le refus n'écrit rien ».

### Risques de régression

- Activer le refus dans les tests historiques qui ne règlent pas la variable d'environnement.
- Bloquer aussi `GET` et empêcher le pharmacien de travailler ou de sauver ses données.
- Couper le serveur au milieu d'une journée parce que l'horloge UTC a été utilisée à la place de Porto-Novo.

---

<a id="sa-21"></a>

## SA-21 — Opérateurs Super admin

- **Issue :** [#72](https://github.com/Didi121/pharmacie-360/issues/72)
- **Phase :** F
- **Taille :** S
- **Dépend de :** SA-07, SA-19
- **Plan :** [rôle](PLAN-SUPER-ADMIN.md#role-super-admin), question 9

### Objectif

Il peut y avoir plusieurs opérateurs. On peut en désactiver un. Chacun signe ses actes dans le journal console. Aucun n'est un utilisateur de l'officine.

### Périmètre

- Création d'un deuxième opérateur par un opérateur déjà connecté.
- Désactivation : ses jetons ne marchent plus.
- Impossible de désactiver le dernier opérateur actif (même idée que le dernier pharmacien, mais table `operateurs` seulement).
- `ROLES` de l'officine inchangé. Un test importe `serveur.core.securite` et vérifie l'égalité avec `("pharmacien", "vendeur", "caissier", "assistant")`.
- Journal console sur création et désactivation.
- Hors périmètre : droits fins entre opérateurs (tout opérateur actif est Super admin).

### Critères d'acceptation

- [x] Deux opérateurs se connectent. Le désactivé reçoit 401.
- [x] Le dernier actif ne peut pas être désactivé.
- [x] `ROLES` est exactement les quatre rôles historiques.
- [x] Un jeton d'opérateur est refusé par `GET /api/officine` de la caisse (ce n'est pas le même serveur ; le test le montre en n'acceptant pas ce jeton sur l'app pharmacie).
- [x] `pytest` racine vert.

### Tests à écrire d'abord

- Deux opérateurs, dernier actif, `ROLES`, jeton rejeté par l'app pharmacie.

### Risques de régression

- Ajouter `super_admin` dans le `CHECK` SQL de `utilisateurs.role` « pour simplifier ».
- Partager `PHARMACIE_SECRET` et `CONSOLE_SECRET`.
