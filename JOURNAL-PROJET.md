# Journal de bord du projet — Pharmacie 360

> **Pourquoi ce fichier** : garder la mémoire du projet entre les sessions.
> Le modèle IA ne se souvient pas d'une session à l'autre — ce fichier, si.
> **Règle** : à chaque séance, ajouter une entrée en haut (date, ce qui a été fait,
> décisions, questions). Ne jamais effacer les anciennes entrées : l'historique fait foi.

---

## Séance du 2026-11-14 — Relance des commandes fournisseurs

**Ce qui a été fait** : une commande au statut « envoyée » depuis 7 jours ou
plus, et non reçue, apparaît dans `GET /api/commandes/relances` et est marquée
« à relancer » sur le web et le terminal.

---

## Séance du 2026-11-14 — Revue Super admin : sync maintenance et audit unique

**Ce qui a été fait** : fermetures automatiques (nouvel accès, expiration)
annoncées à la console ; secret `PHARMACIE_CONSOLE_WRAP` vérifié avant
ouverture ; règles d'audit dans `partage/politique_audit.py` ; tests journaux,
export, expiration et pharmacie « Sambo ».

**Vérification** : racine **534 passed**, console **73 passed**.

---

## Séance du 2026-11-14 — Super admin, ticket SA-21 : opérateurs console

**Ce qui a été fait (SA-21, issue #72)** :
- `console/securite.py` : `creer_operateur_journalise`, `desactiver_operateur`,
  protection du dernier actif, écritures `journal_console`.
- Routes `POST /api/auth/operateurs` et
  `POST /api/auth/operateurs/{id}/desactivation` (jeton requis).
- Tests : `console/tests/test_operateurs.py` (+4), `tests/test_operateurs_console_sa21.py` (ROLES + jeton refusé sur la caisse).

**Vérification** : racine **531 passed**, console **69 passed**.

**Base de branche** : `cursor/sa-19-multi-officines-d63f`.

---

## Séance du 2026-11-14 — Super admin, ticket SA-19 : plusieurs officines

**Ce qui a été fait (SA-19, issue #70)** :
- Pas de passe-droit dans `serveur/` ni `console/` (recherche automatisée).
- Tests d'isolation : remontées, copies_journal, signature croisée, suspension
  ciblée, deux files locales distinctes.
- Fichier : `tests/test_multi_officines.py` (6).

**Vérification** : racine **531 passed**, console **69 passed**.

**Suite** : SA-21 (#72) opérateurs console ; SA-20 déjà couvert ailleurs.

---

## Séance du 2026-11-14 — Super admin, ticket SA-18 : consentement explicite

**Ce qui a été fait (SA-18, issue #69)** :
- Schéma officine **v12** : table `consentements` ; schéma console **v10** (miroir).
- `serveur/core/consentements.py` : accorder / révoquer / actif, remontée
  `consentement` ; `empiler_audit` élargi (plan §8.3).
- API `POST /api/consentements/accorder|revoquer`, `GET /api/consentements`.
- `console/consentements.py` : refus **403** sur audits métier sans consentement.
- Tests : `tests/test_consentement.py` (8).

**Vérification** : racine **523 passed**, console **69 passed**.

**Suite** : SA-19 (#70) plusieurs officines.

---

## Séance du 2026-11-14 — Revue Super admin : sync maintenance et audit unique

**Ce qui a été fait** : fermetures automatiques (nouvel accès, expiration)
annoncées à la console ; secret `PHARMACIE_CONSOLE_WRAP` vérifié avant
ouverture ; règles d'audit dans `partage/politique_audit.py` ; tests journaux,
export, expiration et pharmacie « Sambo ».

---

## Séance du 2026-11-14 — Super admin, ticket SA-17 : maintenance côté console

**Ce qui a été fait (SA-17, issue #68)** :
- `serveur/core/maintenance_console.py` : remontée signée `maintenance`, jeton
  chiffré Fernet (`PHARMACIE_CONSOLE_WRAP`).
- `console/maintenance_console.py` + schéma **v9** (`acces_maintenance`).
- `console/routes/maintenance.py` : santé détaillée pour l'opérateur (callback
  `CONSOLE_URL_OFFICINE`).
- Branchement ouverture/fermeture dans `serveur/core/acces_maintenance.py` et
  `console/routes/remontees.py`.
- Tests : `tests/test_maintenance_console.py` (2).

**Vérification** : racine **517 passed**, console **69 passed**.

**Suite** : SA-18 (#69) consentement explicite.

---

## Séance du 2026-11-14 — Correctifs évaluation A→R (PR #49)

**Ce qui a été fait** : rebase sur `main` (perf v11, SA-16…) — jour Porto-Novo
dans l'analyse des ventes, TVA client entière, stock lots dans l'assistant,
exports CSV protégés, modules sur alertes/péremptions/fournisseurs, hôte client
absent à la connexion.

**Non tranché** : retour stock annulation, suppression client, TVA fournisseur 0,
dates UTC à l'affichage, assistant 200 produits.

**Tests** : suite complète après fusion (objectif 515+).

---

## Séance du 2026-11-14 — Super admin, ticket SA-16 : accès maintenance local

**Ce qui a été fait (SA-16, issue #67)** :
- `serveur/core/migrations.py` + `serveur/core/schema.sql` : schéma serveur
  **v10**, table `acces_maintenance` (auteur figé, motif, empreinte du jeton).
- `serveur/core/acces_maintenance.py` : ouverture, expiration (horloge
  injectable), fermeture et validation du jeton.
- `serveur/api/routes/maintenance.py` : `POST /api/maintenance/acces`,
  `…/fermer`, `GET …/sante`, `GET …/journal`, `POST …/sauvegarde`.
- `serveur/api/dependances.py` : schéma `Authorization: Maintenance …` et
  refus explicite sur les routes de session.
- `serveur/core/sauvegardes.py` : `declencher_sauvegarde_locale` pour la
  route maintenance.
- Tests : `tests/test_maintenance_acces.py` (8).

**Vérification** : suite racine **485 passed**.

**Suite** : SA-17 (#68) maintenance côté console.

---

## Séance du 2026-11-14 — Super admin, ticket SA-20 : suspension et expiration effectives

**Ce qui a été fait (SA-20, issue #71)** :
- `serveur/core/licence.py` : règle de vente unique (`etat_vente`,
  `vente_autorisee`, `verifier_vente`) — statut `active`, expiration jugée
  avec l'horloge Porto-Novo, grâce de 14 jours après la dernière confirmation
  console, bandeau 7 jours et messages français.
- `serveur/core/ventes.py` + `serveur/api/routes/ventes.py` : contrôle **avant**
  la transaction ; refus **403** sans écrire vente, stock ni journal.
- `serveur/core/file_remontee.py` : envoi maintenu pour une licence
  `suspendue` ou `expiree`, application du bloc `licence` de la réponse signée
  (statut, formule, expiration, `verifiee_le`) et journalisation des
  changements.
- `console/parc.py` + `console/routes/officines.py` : `suspendre_licence` et
  `retablir_licence` avec motif obligatoire, journal
  `licence_suspendue` / `licence_retablie`, routes
  `POST /api/officines/{id_public}/licence/suspendre` et `.../retablir`.
- `console/routes/remontees.py` : accepte les remontées d'une licence
  suspendue ou expirée et renvoie son état dans la réponse signée.
- `serveur/api/routes/officine.py`, `serveur/api/routes/auth.py`,
  `serveur/api/schemas.py` : état de licence dans la santé authentifiée et la
  réponse de connexion.
- `serveur/web/` : bandeau `#bandeau-licence` (HTML, style, affichage JS).
- `serveur/core/securite.py` : message « Connexion refusée : nom d'utilisateur
  ou mot de passe incorrect. », distinct de la session expirée.
- Tests : `tests/test_licence_effective.py` (14),
  `console/tests/test_licence_effective_console.py` (5) et 2 tests d'intégration dans
  `tests/test_remontee_envoi.py`.

**Décisions prises** :
- Une licence suspendue ou expirée **continue d'envoyer** ses remontées
  techniques : c'est le seul canal qui peut annoncer son rétablissement. Le
  bloc `licence` de la réponse signée fait foi.
- Le refus de vente est prononcé avant l'ouverture de la transaction : un
  refus ne laisse aucune trace métier.
- `en_attente` et URL console vide ne bloquent jamais, y compris après
  activation : le développement local et les tests restent indépendants.

**Problèmes rencontrés et solutions** :
- Le premier test d'intégration posait la licence locale avant l'identité de
  l'officine ; l'ordre a été corrigé (identité, licence, puis console).
- Les comptes et produits de test étaient réutilisés entre deux ventes ;
  chaque tentative utilise désormais un suffixe unique.

**Vérification** : console **69 passed**, suite racine **477 passed**.

**Suite** : SA-16 (#67), sauf nouvelle priorité. SA-19 (#70) reste ouvert.

---

## Séance du 2026-11-13 — Super admin, ticket SA-15 : compte-rendu de mise à jour

**Ce qui a été fait (SA-15, issue #66)** :
- `serveur/core/file_remontee.py` : les lignes `mise_a_jour` sont désormais
  envoyées avec la file technique existante.
- `serveur/core/mise_a_jour.py` : succès et rollback empilent un compte-rendu
  idempotent (`version`, `statut`, `code`) ; aucun texte d'exception n'est
  transmis.
- `console/schema.sql` + `console/base_donnees.py` : schéma console **v8** et
  table `deploiements`.
- `console/routes/remontees.py` + `console/parc.py` : réception validée,
  rejeu idempotent et dernier déploiement dans le résumé du parc.
- Tests : compte-rendu succès/rollback, envoi signé, rejeu et affichage.

**Vérification** : console **64 passed**, suite racine **461 passed**.

**Suite** : SA-16 (#67) accès maintenance ouvert par le pharmacien.

---

## Séance du 2026-11-12 — Super admin, ticket SA-14 : installation à la fermeture, sauvegarde, retour arrière

**Ce qui a été fait (SA-14, issue #65)** :
- `serveur/core/mise_a_jour.py` : protocole complet de mise à jour
  (téléchargement signé, vérification empreinte/signature, sauvegarde hors
  rotation, extraction, migrations, basculement `courant`, vérification de
  santé, retour arrière automatique).
- `serveur/core/activation.py` + `console/activation.py` : transmission et
  épinglage de `cle_publique_publication_console` à l'activation.
- `serveur/core/schema.sql` + `serveur/core/migrations.py` : schéma serveur
  **v9**, colonne `officine.cle_publique_publication_console`.
- `serveur/api/routes/maj.py` : `POST /api/maj/installer` (bouton
  « Installer maintenant »), protégé par `gerer_acces`.
- `serveur/main.py` : enregistrement du routeur maj.
- Tests : `tests/test_mise_a_jour.py` (14 tests) + mise à jour des tests
  d'activation pour la clé de publication.

**Vérification** : console **61 passed**, suite racine **460 passed**.

**Suite** : SA-15 (#66) compte-rendu de mise à jour.

---

## Séance du 2026-11-12 — Super admin, ticket SA-13 : paquet de mise à jour signé

**Ce qui a été fait (SA-13, issue #64)** :
- `console/config.py` : `CONSOLE_CLE_PUBLICATION` et `CONSOLE_DOSSIER_PAQUETS`
  (clé dédiée et dossier de stockage) ; `CONSOLE_RACINE_CODE` surchargeable.
- `console/cles.py` : création/chargement de la clé de publication Ed25519 et
  export de sa clé publique.
- `console/paquets.py` : construction de l'archive `.tar.gz` avec exclusions,
  manifeste JSON signé, empreinte SHA-256, helpers `lister_paquets`,
  `obtenir_paquet`, `retirer_paquet`, vérification de la signature et de
  l'empreinte.
- `console/schema.sql` + `console/base_donnees.py` : schéma console **v7**,
  table `paquets` avec `version` UNIQUE et `retire_le`.
- `console/routes/paquets.py` : `POST /api/paquets`, `GET /api/paquets`,
  `POST /api/paquets/{version}/retirer` (opérateur) ;
  `GET /api/paquets/{version}/telecharger` (officine signée, licence active).
- `console/main.py` : enregistrement du routeur paquets.
- Tests : `console/tests/test_paquets.py` (10 tests) + mise à jour des tests
  de migration console pour v7.

**Vérification** : console **61 passed**, suite racine **446 passed**.

**Suite** : SA-14 (#65) installation à la fermeture.

---

## Séance du 2026-11-12 — Super admin, ticket SA-12 : écran console, parc et dernière remontée

**Ce qui a été fait (SA-12, issue #63)** :
- `console/routes/officines.py` : `GET /api/officines` (liste) et
  `GET /api/officines/{id_public}` (détail avec copies d'audit), protégées par
  jeton opérateur.
- `console/parc.py` : `resume_officines()` — nom, ville, statut/formule/expiration
  de licence, date de la dernière remontée `sante`, date et résultat de la
  dernière sauvegarde, nombre de copies de journal. Aucune donnée métier.
- Isolation garantie : une officine ne voit que ses propres copies de journal.
- Tests : `console/tests/test_officines.py` (4 tests).

**Vérification** : console **51 passed**, suite racine **446 passed**.

**Suite** : SA-13 (#64) paquet de mise à jour signé.

---

## Séance du 2026-11-12 — Super admin, ticket SA-11 : copie filtrée du journal d'audit

**Ce qui a été fait (SA-11, issue #62)** :
- Liste blanche exacte du plan §8.1 dans `serveur/core/file_remontee.py` ;
  aucune action métier (`vente`, `ajout_client`, `modification_medicament`,
  …), aucune ligne du registre des stupéfiants ne part.
- Colonne `journal.remonte_le` (schéma **v8**) et migration idempotente ;
  trigger append-only du journal conservé.
- `file_remontee.empiler_audit(conn)` : empile les lignes blanches non
  remontées dans `file_remontee` avec `journal_id`, auteur, action, détails et
  `cree_le`.
- `file_remontee.envoyer_file()` envoie aussi les lignes `audit`, marque
  `journal.remonte_le` après un accusé 200 vérifié.
- Console : schéma **v6**, table `copies_journal` avec
  `UNIQUE(officine_id, journal_id)` ; `POST /api/remontees` accepte et stocke
  le type `audit` ; rejeu idempotent.
- API console en lecture seule : `GET /api/journal/{id_public}`, protégée par
  jeton opérateur ; pas de modification ni suppression.
- Tests : `tests/test_remontee_audit.py` (5 tests) et
  `console/tests/test_remontees_audit.py` (3 tests).

**Vérification** : console **47 passed**, suite racine **446 passed**.

**Suite** : SA-12 (#63) écran console : parc et dernière remontée.

---

## Séance du 2026-11-12 — Super admin, ticket SA-10 : remontée santé / sauvegardes

**Ce qui a été fait (SA-10, issue #61)** :
- `serveur/core/signature.py` : chaîne canonique et signatures Ed25519 pour les
  requêtes de la caisse vers la console (même format que `console/signature.py`).
- `serveur/core/file_remontee.py` :
  - la charge JSON empilée inclut désormais `type` et `cle_idempotence` ;
  - `envoyer_file()` envoie les lignes `sante` et `sauvegarde` signées à
    `POST /api/remontees` quand l'URL est renseignée, la clé publique de la
    console est épinglée et la licence locale est `active` ;
  - vérification de la signature de réponse, échecs réseau → réessais
    programmés (30 s, 2 min, 10 min, 1 h, 6 h), 401 « Licence suspendue » →
    licence locale passée en `suspendue` ;
  - URL vide / console non prête / licence inactive → retour immédiat sans
    appel réseau.
- `console/routes/remontees.py` : vérifie la signature, l'horodatage, le nonce,
  la licence active, puis enregistre la remontée dans `remontees`. Rejeu
  idempotent : `200 {"recu":true}`.
- `console/schema.sql` + `console/base_donnees.py` : schéma console **v5**,
  table `remontees` avec `UNIQUE(officine_id, cle_idempotence)`.
- `console/parc.py` : helper `licence_pour_officine`.
- Tests : `tests/test_remontee_envoi.py` (7 tests) + mises à jour de
  `tests/test_file_remontee.py`, `console/tests/test_signature.py` et
  `console/tests/test_activation.py` (version 5 et table `remontees`).

**Vérification** : console **44 passed**, suite racine **441 passed**.

**Suite** : SA-11 (#62) copie filtrée du journal d'audit.

---

## Séance du 2026-11-12 — Super admin, ticket SA-09 : activation de la licence

**Ce qui a été fait (SA-09, issue #60)** :
- `console/activation.py` : activation d'une officine par sa clé de licence,
  message unique **« Clé refusée. »**, idempotence (même clé + même clé
  publique → même réponse, aucune deuxième officine), conflit **409** si la
  licence est déjà liée à une autre clé publique.
- `console/limites.py` et `POST /api/activation` : 5 échecs par adresse en
  15 minutes, succès = compteur remis à zéro ; schéma console **v4**
  (`officines.ville`, migration idempotente depuis la v3).
- `serveur/core/cles.py` : clé privée Ed25519 de l'officine dans
  `serveur/data/cles/officine.key` (32 octets bruts, `0600`, dossier `0700`,
  chemin ignoré par git), clé publique base64.
- `serveur/core/activation.py` : seconde saisie de la clé de licence (jamais
  stockée en clair), appel HTTP à `POST /api/activation`, validation de la
  réponse, passage de la licence en `active` avec formule, expiration et
  `verifiee_le`, épinglage de la clé publique de la console dans
  `officine.cle_publique_console`. Une clé déjà épinglée ne peut pas être
  remplacée par une réponse différente.
- `POST /api/officine/activation` (permission `gerer_acces`) : URL vide →
  « Console non configurée. » sans réseau, console injoignable → 503, clé
  refusée → 401, conflit → 409, limite → 429.
- Client web : formulaire de seconde saisie dans Comptes → Mon officine ;
  champ masqué et vidé après chaque tentative. La clé n'est pas mémorisée.
- Transport : HTTPS exigé pour une console distante ; HTTP n'est toléré que
  sur loopback.
- Schéma officine **v7** : colonne `officine.cle_publique_console`,
  migration idempotente depuis la v6.
- `requirements.txt` racine : **`cryptography>=43`** ajoutée explicitement
  (elle était déjà côté console depuis SA-08).

**Décisions prises** :
- La clé de licence n'est **jamais** écrite dans les deux bases, dans le
  journal local ni dans `journal_console` ; l'activation la redemande.
- Le 401 « clé inconnue » et le 409 « licence déjà liée à une autre clé »
  portent le **même message** « Clé refusée. » : le client ne peut pas
  distinguer une clé inexistante d'une clé volée.
- Une clé publique déjà épinglée n'est jamais remplacée : la même clé est
  idempotente, une autre est refusée. Un fichier `officine.key` perdu oblige
  à contacter le Super admin, jamais à écraser la clé en silence.
- La clé publique de console épinglée est revérifiée dans la transaction
  locale avant écriture, afin qu'une réactivation concurrente ou une console
  dont la clé aurait été régénérée ne change pas le pin.
- La réponse d'activation n'est pas encore signée (le plan §7.1 protège
  cette étape par TLS + clé de licence) ; les messages suivants le seront
  avec la clé épinglée (SA-10).
- La vente reste possible en `en_attente` et juste après l'activation :
  aucun contrôle de licence n'est branché sur la caisse à ce ticket.

**Vérification** : 12 tests console dans `console/tests/test_activation.py`
(activation heureuse, idempotence, 401/409, limite 5/15 min, absence de clé
en clair, expiration de la fenêtre, nom/ville jusqu'à 128 caractères,
migration v3 → v4) et 14 tests racine dans
`tests/test_activation_locale.py` (clé `0600`, migration v6 → v7, URL vide
sans réseau, HTTPS distant obligatoire, console injoignable, clé locale
différente, activation réelle via une console uvicorn temporaire, rejeu,
conflit, pin non remplaçable, ventes avant/après et formulaire web).
Console **44 passed**, suite racine **434 passed**.

**Suite** : SA-10 (#61) remontée de la santé et des sauvegardes, en signant
les requêtes avec la clé épinglée à ce ticket.

---

## Séance du 2026-11-12 — Super admin, ticket SA-08 : authentification mutuelle

**Ce qui a été fait (SA-08, issue #59)** :
- `console/signature.py` : chaîne canonique de cinq lignes (méthode, chemin,
  horodatage, nonce, SHA-256 hex du corps brut), signature **Ed25519** en
  base64 standard, vérification et fenêtre d'horloge de ±5 minutes.
- `console/cles.py` : clé privée de la console en fichier de 32 octets bruts
  `console/data/cles/console.key` (droits `0600`, dossier `0700`, créé au
  premier usage), encodage/décodage base64 de la clé publique.
- Schéma console **v3** : colonne `officines.cle_publique` (base64, vide
  avant activation) et table `nonces` (clé primaire `officine_id` + `nonce`,
  `vu_le`, purge après 24 h). Migration idempotente depuis la v2.
- `POST /api/remontees` : vérifie l'horodatage, la clé publique épinglée, la
  signature et le nonce, puis signe la réponse `{"recu":true}` dans
  `X-Signature-Console`. **401 uniforme** pour tous les refus.
- `console/requirements.txt` : `cryptography>=43` côté console seulement.

**Décisions prises** :
- La chaîne canonique n'ajoute **pas** de fin de ligne après l'empreinte ; le
  vecteur figé de `console/tests/test_signature.py` fait foi pour SA-09.
- Les en-têtes `X-Horodatage` et `X-Nonce` entrent dans la chaîne **tels
  qu'envoyés** ; le nonce est stocké sous forme UUID canonique pour l'unicité.
- La réponse est signée avec les mêmes méthode, chemin, horodatage et nonce
  que la requête, et l'empreinte du corps de la réponse : l'officine peut
  vérifier avec les valeurs qu'elle vient d'envoyer.
- Le nonce n'est inséré qu'après validation de la signature : une tentative
  falsifiée ne peut pas consommer le nonce d'une requête légitime.
- Une clé publique déjà épinglée ne peut pas être remplacée silencieusement :
  la même clé est idempotente, une autre est refusée. SA-09 appliquera cette
  règle à l'activation.
- `base_donnees.connexion` ouvre SQLite avec `check_same_thread=False` : les
  dépendances et routes synchrones de FastAPI peuvent s'exécuter dans deux
  threads du pool, sans usage concurrent de la connexion.
- Aucune clé privée réelle n'est versionnée : le vecteur utilise une graine
  factice de 32 octets, et `console/data/cles/` est ignoré par git.

**Vérification** : 15 tests dédiés dans `console/tests/test_signature.py`
(vecteur canonique et signature figés, requête 200 et réponse vérifiable,
corps modifié, nonce rejoué, horodatage ±10 min, mauvaise clé, officine sans
clé, clé `0600`, purge 24 h, migration v2 → v3, racine sans `cryptography`).
Console **32 passed**, suite racine **420 passed**.

**Suite** : SA-09 (#60) activation de la licence, avec `cryptography` côté
officine et la même chaîne canonique.

---

## Séance du 2026-11-12 — Super admin, ticket SA-06 : socle de la console

**Ce qui a été fait (SA-06, issue #57)** :
- Dossier `console/` : deuxième application FastAPI, port **8100**, base
  SQLite propre `console/data/console.db`, secret propre `CONSOLE_SECRET`.
  Aucun import de `serveur`, aucun chemin vers `serveur/data`.
- `GET /api/sante` renvoie exactement `{"etat": "ok", "service": "console"}`.
- Table `operateurs` (schéma console v1) : nom unique, mot de passe **bcrypt**,
  actif, date. Aucun rôle de la caisse.
- `console/securite.py` : hachage bcrypt, authentification, jetons JWT signés
  par `CONSOLE_SECRET` (12 h par défaut), refus uniforme des identifiants.
- `POST /api/auth/connexion` et `GET /api/auth/moi` ; 401 uniforme pour compte
  inconnu, mot de passe faux ou compte désactivé.
- `console/scripts/creer_operateur.py` : amorçage d'un opérateur ; refuse un
  `CONSOLE_SECRET` absent ou trop court en mode `prod`.
- `console/requirements.txt` (FastAPI, uvicorn, bcrypt, PyJWT, python-dotenv,
  httpx, pytest ; **pas** `cryptography`), `console/.env.example` avec des
  valeurs factices, `console/README.md`.
- CI : job séparé `tests-console` (`cd console && pytest -q`) ; la suite
  racine n'est pas modifiée.

**Vérification** : 9 tests console dans `console/tests/` (santé exacte,
isolation de `serveur/data`, import sans `serveur`, création bcrypt, login +
jeton, 401 uniforme, secret trop court en prod, script d'amorçage, refus du
script en prod). Suite racine : **420 passed**, inchangée.

**Suite** : SA-07 (#58) données console : officines, licences, journal.

---

## Séance du 2026-11-12 — Super admin, ticket SA-07 : officines, licences et journal

**Ce qui a été fait (SA-07, issue #58)** :
- Tables `officines`, `licences` et `journal_console` (schéma console **v2**,
  migration idempotente depuis la v1). Aucune table ni colonne de vente, de
  client, de prix ou de registre des stupéfiants.
- `console/parc.py` : création et liste des officines (`id_public` UUID
  UNIQUE), émission d'une licence (`P360-XXXX-XXXX-XXXX` générée avec
  `secrets`, empreinte SHA-256 UNIQUE, aperçu des 4 derniers caractères),
  fonctions de journalisation.
- `journal_console` est **append-only** : deux triggers refusent UPDATE et
  DELETE ; le nom de l'opérateur est copié dans chaque ligne.
- `console/scripts/creer_licence.py` : émet une licence pour une officine
  existante, affiche la clé **une seule fois**, vérifie que l'opérateur existe
  et est actif. La clé n'apparaît ni en base ni dans le journal.
- README : exemple d'opérateur neutre (`admin`) et procédure d'émission.

**Décisions prises** :
- L'empreinte SHA-256 porte sur la clé affichée en majuscules avec tirets,
  exactement comme `serveur/core/licence.py` : SA-09 pourra comparer les deux.
- Le script exige une officine déjà enregistrée ; l'enregistrement par
  activation viendra avec SA-09, sans passe-droit pour une pharmacie
  particulière.
- Le journal ne stocke que le geste et l'identifiant de la licence, jamais la
  clé en clair.

**Vérification** : 8 tests dédiés dans `console/tests/test_donnees.py`
(liste vide, création, empreinte/aperçu, unicité, append-only, schéma sans
tables métier, aucun nom privilégié, script complet). Console **17 passed**,
suite racine **420 passed**.

**Suite** : SA-08 (#59) authentification mutuelle.

---

## Séance du 2026-11-12 — Super admin, ticket SA-05 : file de remontée hors ligne

**Ce qui a été fait (SA-05, issue #56)** :
- Table `file_remontee`, schéma **v6** avec migration idempotente depuis la
  v5 : `cle_idempotence` UUID UNIQUE, type fermé, `charge_json`, `cree_le`,
  `envoye_le`, `tentatives`, `prochaine_tentative`, `derniere_erreur_code`.
- Module `serveur/core/file_remontee.py` : `empiler` / `empiler_sans_commit`
  (même clé = une seule ligne), `compter_en_attente`, `compter_bloquees` et
  `envoyer_file`.
- `sante.enregistrer_instantane` et `sauvegardes.enregistrer_evenement`
  empilent leur charge technique dans la **même transaction** que l'événement.
  La santé mesure la profondeur de file avant son propre empilement.
- `PHARMACIE_CONSOLE_URL` vide par défaut (`.env.example`, `config.CONSOLE_URL`) :
  `envoyer_file()` retourne `console_non_configuree`, ne supprime rien et
  n'ouvre aucun socket. URL renseignée : `envoi_non_implemente` pour l'instant,
  sans réseau (SA-10 branchera l'envoi réel).
- Charge de plus de **64 Ko** : ligne conservée localement avec le code
  `charge_trop_grosse`, exclue des lignes à envoyer.
- Aucun changement dans `POST /api/ventes` : la vente n'empile rien.

**Vérification** : 9 tests dédiés dans `tests/test_file_remontee.py`
(migration v5 → v6, idempotence, types/clés invalides, charge trop grosse, URL
vide sans socket, empilement santé, même transaction, sauvegarde sans chemin
absolu, vente API sans empilement). `pytest -q` → **420 passed**.

**Suite** : SA-06 (#57) socle de la console, débloqué par SA-05.

---

## Séance du 2026-11-12 — Super admin, ticket SA-04 : trace locale des sauvegardes

**Ce qui a été fait (SA-04, issue #55)** :
- Table `evenements_sauvegarde`, schéma **v5** avec migration idempotente
  depuis la v4 : nom de fichier relatif, succès (0/1), taille, empreinte
  SHA-256, code d'erreur fermé, date.
- Module `serveur/core/sauvegardes.py` : `empreinte_fichier` (lecture par
  blocs) et `enregistrer_evenement` (vérifie le fichier, écrit la ligne et le
  journal `sauvegarde` dans la même transaction). Un fichier annoncé mais
  absent est tracé comme `sauvegarde_echouee`.
- `scripts/enregistrer_sauvegarde.py` : point d'entrée appelé par le script de
  sauvegarde ; `--echec` trace une copie impossible.
- `scripts/sauvegarde.sh` : trace après la copie, conserve la copie si la trace
  échoue, trace `sauvegarde_echouee` si la copie échoue, rotation des 30 copies
  inchangée. Variables `PHARMACIE_BASE`, `PHARMACIE_SAUVEGARDES` et
  `PHARMACIE_PYTHON` surchargeables pour les tests.
- Aucun chemin absolu en base ni au journal, aucun texte d'exception.

**Vérification** : 7 tests dédiés dans `tests/test_sauvegardes_trace.py`
(migration v4 → v5, empreinte et taille, journal, code d'erreur fermé, copie
conservée si l'écriture échoue, script complet avec rotation, échec de copie
tracé). `pytest -q` → **411 passed** sur une copie propre du commit (421 dans
l'espace de travail, qui contient les travaux terminal en cours, non touchés).

**Suite** : SA-05 (#56) file de remontée hors ligne, désormais débloqué
(SA-03 et SA-04 faits).

---

## Séance du 2026-11-12 — Correction : création d'un brouillon de commande

**Ce qui a été fait** :
- `client_terminal/ecrans/commandes.py` : un sélecteur de fournisseur vide
  renvoie `Select.NULL` avec Textual 8 ; la vérification accepte maintenant
  cette valeur et affiche l'avertissement « Choisissez d'abord un
  fournisseur » au lieu de planter sur `int(valeur)`.
- Deux tests TUI : sélecteur vide (aucun appel réseau) et création réelle
  d'un brouillon avec un fournisseur choisi.
- Vérification : suite complète **423 passed**.

**Décisions prises** :
- Ne pas toucher à la base réelle : le parcours est vérifié avec l'API
  factice des tests TUI.

**Prochaine étape** :
- La modification d'un brouillon (bouton ✏️ côté web) n'existe pas encore
  dans le terminal : à proposer comme tâche séparée.

---

## Séance du 2026-11-12 — Caisse : stock et prix visibles sans défilement

**Ce qui a été fait** :
- `client_terminal/widgets/texte.py` : fonction `tronquer()` (coupe avec « … »)
  et tests dédiés.
- **Caisse** (`ecrans/vente.py`) : largeurs fixes Code / Nom / Stock / Prix et
  quatre paliers selon la largeur réelle du terminal (120, 100, 88, plus
  étroit). Sous 88 colonnes, Code est masqué ; Nom, Stock et Prix restent.
- La ligne sélectionnée s'affiche **en entier** sous le tableau (`#article`) :
  code, nom, quantité, prix et seuil.
- **Stock** et **Produits** : mêmes largeurs fixes et même troncature ; Stock a
  aussi sa ligne de détail.
- Vérification visuelle par captures SVG à 100 et 88 colonnes : le stock et le
  prix restent dans le cadre, le nom est tronqué, le détail donne le nom complet.

**Décisions prises** :
- Le nom ne doit **jamais** déterminer la largeur des colonnes : c'est lui qui
  pousse les chiffres hors écran. On fixe les colonnes et on tronque.
- Les paliers sont calculés sur la largeur de l'application et recalculés si la
  fenêtre change de taille (`on_resize`).
- Le nom complet reste accessible sans élargir le tableau : une ligne de détail
  suit le curseur.

**Prochaine étape** :
- Reprendre les modules encore absents du terminal : entrées dédiées,
  inventaire, fournisseurs, tableau de bord chiffré.

---

## Séance du 2026-11-11 — Terminal : commandes, ventes et comptes

**Ce qui a été fait** :
- `client_terminal/ecrans/commandes.py` : liste, détail, création depuis les
  suggestions (un grossiste), envoi, suppression et écran de réception avec
  lot + péremption **par ligne**.
- `client_terminal/ecrans/ventes.py` : historique, détail et annulation (avoir).
- `client_terminal/ecrans/comptes.py` : comptes, rôles, modules, opérations,
  activation ; changement de son propre mot de passe pour tous.
- `client_terminal/widgets/confirmation.py` : confirmation avant toute action
  destructrice (suppression, annulation, désactivation).
- `client_terminal/api_client.py` : appels fournisseurs, commandes, ventes et
  comptes ; `navigation.py` / `accueil.py` : raccourcis **8, 9, 0**.
- Tests : 5 tests TUI supplémentaires + 4 tests de troncature des colonnes ;
  suite complète **422 passed**.

**Décisions prises** :
- Le terminal reste un client HTTP : aucun import du cœur métier, le serveur
  reste l'autorité (permissions, stock, journal).
- La réception demande lot et péremption **par ligne** : un même article livré
  en plusieurs lots ne se mélange pas.
- Les boutons d'écriture sont masqués quand la permission manque ; le serveur
  refuse de toute façon un appel direct.

**Prochaine étape** :
- Éventuellement les modules encore absents du terminal : entrées dédiées,
  inventaire, fournisseurs, tableau de bord chiffré.

---

## Séance du 2026-11-11 — Prix et stock de simulation pour tous les articles

**Ce qui a été fait** :
- Sauvegarde préalable : `serveur/data/sauvegardes/pharmacie-2026-11-11_20-30-41.db`.
- `scripts/ajouter_stock.py` avec `--prix-simulation` et `--sans-stock` :
  prix de vente déterministe selon la forme (500–10 000 FCFA pour les formes
  courantes, 5 000–50 000 pour les injectables/perfusions), prix d'achat
  calculé avec le coefficient 1,31 de l'application.
- Base de démonstration complétée : **12 354 / 12 354 articles** ont désormais
  un prix de vente, un prix d'achat et du stock. **4 086 prix de vente** et
  **12 350 prix d'achat** renseignés ; **4 086 articles × 50 unités** ajoutés
  (lot `STOCK-DEMO`, péremption `2028-12-31`) — stock total **413 571 → 617 871**.
- Un seul article reste bloqué à la vente : « Sirop toux », premier lot FEFO à
  J-9 (2026-11-20), à écarter par inventaire. Les 85 stupéfiants exigent la
  permission et la grille d'ordonnance.

**Vérification** : 6 tests dédiés au script ; `pytest -q` → **422 passed**
sur la branche terminal, avec les autres travaux en attente.

**Suite** : SA-03 (#54) instantané de santé.

---

## Séance du 2026-11-11 — Super admin, ticket SA-03 : instantané de santé

**Ce qui a été fait (SA-03, issue #54)** :
- Fichier `VERSION` à la racine (contenu `0.3.0`), lu par `serveur/main.py`
  pour le champ FastAPI `version` : le numéro affiché ne change pas.
- Table `instantanes_sante`, schéma **v4** avec migration idempotente depuis la
  v3. Plafond de **48 lignes** appliqué à chaque écriture.
- Module `serveur/core/sante.py` : `version_application`, `mesurer`,
  `enregistrer_instantane`. Mesures purement locales (taille du fichier de
  base, espace disque libre, version du schéma), aucun socket, aucun appel
  réseau.
- `GET /api/officine/sante` sous la permission `gerer_acces` (401 sans jeton,
  403 sans permission). Un appel mesure **et** enregistre un instantané.
- Liste fermée des codes d'erreur (`sauvegarde_echouee`, `envoi_refuse`) :
  aucun texte d'exception n'entre en base. Aucune clé `prix`, `client`,
  `vente`, `patient` ou `registre` dans la réponse.
- `GET /api/sante` et `GET /health` conservent exactement leurs clés.

**Décisions suivies (défauts du plan)** : le numéro de version reste `0.3.0`
(question 12) ; la route détaillée est séparée de la santé publique ; le
nombre de lignes en attente vaut 0 tant que la file n'existe pas (SA-05).

**Vérification** : 9 tests dédiés dans `tests/test_sante_instantane.py`
(VERSION, migration v3 → v4, forme du JSON, plafond de 48 lignes, codes
d'erreur fermés, aucun socket, 401/403, clés publiques inchangées). Vérification
sur un serveur réel avec une copie de la base : migration v3 → v4 et réponse
technique. `pytest -q` → **404 passed** sur une copie propre du commit
(408 dans l'espace de travail, qui contient 4 tests de script non commités).

**Suite** : SA-04 (#55) trace locale des sauvegardes. SA-05 (#56) attendra
SA-03 **et** SA-04.

---

## Séance du 2026-11-11 — Stock de démonstration en masse

**Ce qui a été fait** :
- Sauvegarde préalable de la base :
  `serveur/data/sauvegardes/pharmacie-2026-11-11_20-20-37.db`.
- Nouveau script `scripts/ajouter_stock.py` : simulation par défaut,
  `--appliquer` pour écrire, quantité / lot / péremption paramétrables.
  Par défaut, seuls les articles avec un **prix de vente > 0** reçoivent du
  stock ; `--tous` inclut les articles sans prix (invendables).
- Base locale de démonstration alimentée : **8 268 articles × 50 unités**,
  lot `STOCK-DEMO`, péremption `2028-12-31` — stock total **171 → 413 571**.
  Les 4 086 articles sans prix restent à 0 (vente refusée à 0 FCFA).
- Un seul article reste bloqué à la vente : « Sirop toux », dont le premier
  lot FEFO périme dans 9 jours (2026-11-20) — à écarter par un inventaire.
- L'opération est tracée en une ligne de journal
  (`reapprovisionnement`, avant/après), auteur `dr.demo`.

**Vérification** : `pytest -q` → **399 passed** (4 tests dédiés au script).

**Suite** : SA-03 (#54) instantané de santé.

---

## Séance du 2026-11-11 — Super admin, ticket SA-02 : licence locale

**Ce qui a été fait (SA-02, issue #53)** :
- Table `licence_locale` (une ligne, `id = 1`), schéma **v3** avec migration
  idempotente depuis la v2. Aucun prix, aucun appel réseau.
- Module `serveur/core/licence.py` : validation du format
  `P360-XXXX-XXXX-XXXX` (alphabet sans I, O, 0, 1), normalisation en
  majuscules, empreinte SHA-256, aperçu = 4 derniers caractères. Une nouvelle
  clé remplace l'ancienne et remet le statut à `en_attente`.
- API : `GET` et `POST /api/officine/licence`, permission `gerer_acces`.
  409 si l'identité de l'officine manque, 422 si le format est invalide.
  Journal `licence_enregistree` avec l'aperçu seul.
- Écran web : section « 🔑 Licence de l'officine » dans Comptes, saisie de la
  clé et affichage « clé …ABCD · en attente ». La clé n'est jamais réaffichée.
- La caisse n'est pas touchée : une vente testée réussit avec le statut
  `en_attente`.

**Décisions suivies (défauts du plan)** : formule `essai` par défaut, statut
`en_attente`, `expire_le` et `verifiee_le` vides tant que la console n'a pas
répondu. Aucun socket ouvert, `PHARMACIE_CONSOLE_URL` non utilisée.

**Vérification** : 11 tests dédiés dans `tests/test_licence_locale.py`
(migration v2 → v3, format refusé / accepté, empreinte, aperçu, une seule
ligne, journal sans clé, 401/403/409/422, clé absente du fichier SQLite,
aucun socket, vente toujours possible). Navigateur réel sur copie de la base :
migration v2 → v3, « Aucune clé enregistrée » puis « clé …JKLM · en attente »,
empreinte correcte en base, clé en clair absente du fichier, vente 201.
`pytest -q` → **395 passed**.

**Suite** : SA-03 (#54) instantané de santé et SA-04 (#55) trace des
sauvegardes sont débloqués ; SA-05 (#56) attend les deux. Une branche et une
PR par ticket, sans merge.

---

## Séance du 2026-11-11 — Super admin, ticket SA-01 : identité de l'officine

**Demande** : les 21 tickets du chantier « Super admin multi-officines » sont
ouverts (#52 à #72, épique #73). Il faut prendre le premier ticket non bloqué
et le régler selon la procédure de passation.

**Ce qui a été fait (SA-01, issue #52)** :
- Table `officine` : une seule ligne (`id = 1`), `id_public` UUID, `nom`,
  `ville`, `pays` (défaut `Bénin`), dates de création / modification.
  `SCHEMA_VERSION` passe de 1 à 2 ; la migration est idempotente et
  `schema.sql` porte le même `CREATE TABLE IF NOT EXISTS`.
- Module `serveur/core/officine.py` : `lire_officine` et
  `enregistrer_officine` (création ou mise à jour de la même ligne). L'UUID
  est généré une fois et ne change jamais ; nom et ville sont obligatoires.
- API : `GET` et `PUT /api/officine`, permission `gerer_acces` (401 sans
  jeton, 403 sans la permission). Journal `identite_officine` avec le nom et la
  ville, jamais de secret. `GET /api/sante` garde exactement ses clés.
- Écran web : section « 🏥 Mon officine » dans Comptes, visible seulement avec
  `gerer_acces`, avec affichage de l'identifiant public.
- Documentation : CHANGELOG 0.19.1, `suivi-progression.md` (E61).

**Décisions suivies (défauts du plan)** : le pays vaut `Bénin` par défaut ;
la ville est obligatoire comme le nom ; avant le premier enregistrement, la
lecture renvoie une fiche vide avec `id_public: null` plutôt qu'une erreur.

**Vérification** : 7 tests dédiés dans `tests/test_officine_identite.py`
(migration v1 → v2, unicité de la ligne, UUID stable, journal append-only,
401/403, aller-retour API) ; `pytest -q` → **384 passed**.

**Suite** : SA-02 (#53) licence locale, SA-03 (#54) instantané de santé,
SA-04 (#55) trace des sauvegardes, puis SA-05 (#56). Une branche et une PR par
ticket, sans merge.

---

## Séance du 2026-11-11 — Plan Super admin (documents seulement)

**Demande** : préparer une couche Super admin pour que Sambo utilise l'application
dans sa future officine et la commercialise. Plusieurs officines, suivies à
distance, sans gros serveur de caisse. Aucun code applicatif dans cette séance.

**Décisions de Sambo, non rediscutées** : serveur local par officine ; console
séparée (technique + audit en lecture seule, pas les ventes / patients / prix
sans accord du pharmacien) ; mises à jour à la fermeture, sauvegarde puis retour
arrière ; maintenance seulement sur accès temporaire ouvert par le pharmacien ;
licences par clé dès maintenant, facturation plus tard ; la pharmacie de Sambo
est un client comme les autres.

**Ce qui a été écrit** : `docs/super-admin/PASSATION.md`, `PLAN-SUPER-ADMIN.md`,
`TICKETS.md`, renvois dans la doc projet. Issues #52–#72, épique #73.

---

## Séance du 2026-11-11 — Terminal sombre, icônes, barre latérale

**Demande** : l'interface terminal faisait basique à côté d'un TUI moderne
(Grok CLI). Des emoji larges tenaient lieu d'icônes et cassaient l'alignement
selon la police. Pas de barre latérale, pas de barre d'état, pas de palette.

**Ce qui a été fait** :
- Catalogue unique `client_terminal/widgets/icones.py`. Trois rendus :
  Nerd Font, Unicode étroit, ou aucun glyphe. `PHARMA_ICONES=nerd|unicode|aucune|auto`.
  En `auto`, Nerd Font seulement si la police est annoncée (`NERD_FONT`,
  `PHARMA_POLICE`, `TERM_FONT`, ou `fc-list` dans un vrai terminal). Les
  captures et les tests restent en Unicode.
- Thème sombre « sambo » (fond `#050608`, accent `#3df0ff`), cartes et tableaux
  à bordure ronde, une couleur d'accent par module.
- Barre latérale et barre d'état **dans chaque écran** (pas sur l'application) :
  `save_screenshot` ne dessine que l'écran courant. La barre d'état montre
  l'utilisateur, le rôle, le serveur, l'heure de Porto-Novo et le rappel Ctrl+P.
  La palette Ctrl+P reprend les modules cochés pour le compte.
- Badges de stock : RUPTURE, BAS, J-n, PÉRIMÉ. L'horizon est 180 jours, comme
  `lister_peremptions`. Le décompte du serveur (`jours_restants`) est préféré
  à un calcul local ; à défaut, la date ISO.
- Raccourcis, souris, modules selon le rôle : inchangés. La déconnexion depuis
  l'accueil reste un seul retour arrière. La barre latérale et la palette
  révoquent le jeton puis reviennent à l'écran de connexion.

**Décisions** :
- Pas de nouvelle dépendance. Textual 8 suffit (thème, palette, captures).
- Les boutons et les champs tiennent sur une ligne : un bouton rond de trois
  lignes poussait le titre de l'accueil hors de l'écran.
- La barre latérale est masquée tant qu'il n'y a pas de jeton.

**Vérification** : suite pytest **377 passed** (icônes, badges, montage des
écrans au pilot Textual, suite existante). Captures avant/après dans
`captures/tui-moderne-*.svg`.

---

## Séance du 2026-11-11 — Commande groupée chez un même grossiste

**Demande** : le choix du grossiste se faisait produit par produit ; l'opérateur
risquait d'être lent. Il faut pouvoir tout commander chez un même grossiste, puis
changer une ligne en cas de rupture ou de non disponibilité.

**Ce qui a été fait** :
- Écran 📦 Commandes : sélecteur **« Tout commander chez »** qui applique le même
  grossiste à toutes les lignes d'un coup. Les lignes restent modifiables une par
  une ; celles qui pointent vers un autre grossiste portent le badge
  **« autre grossiste »** (exception rupture assumée).
- **Résumé en direct** des commandes à créer : « UBIPHARM (3 lignes) · LABOREX
  (1 ligne) », avec alerte si une ligne cochée n'a pas de grossiste.
- Bouton **« ↩ Grossistes habituels »** pour revenir aux fournisseurs des fiches.
- **Correctif important** : le rafraîchissement automatique de 10 s reconstruisait
  tout l'écran et effaçait les quantités, lignes décochées et grossistes en cours
  de saisie. Il est maintenant suspendu dès la première interaction, tant que le focus
  est dans l'écran Commandes, et tant qu'une réception ou un détail est ouvert.
- Documentation : README, CHANGELOG, suivi.

**Vérification** : scénario navigateur réel (Firefox headless, base temporaire) :
4 suggestions, « tout chez UBIPHARM » → 4 lignes, exception CIP-C → LABOREX,
attente de 12 s sans perte des choix, création de 2 commandes conformes
(UBIPHARM 3 lignes, LABOREX 1 ligne), retour aux grossistes habituels.
Capture : `captures/commande-groupee.png`.

**Suite de la séance — brouillons modifiables** :
- La disponibilité changeant souvent après la préparation, une commande en
  **brouillon** est désormais modifiable : bouton ✏️, formulaire « commande
  libre » prérempli, changement de grossiste, quantités éditables, articles
  ajoutés ou retirés. Sauvegarde atomique (fournisseur + lignes remplacés),
  stock intact, refus si la commande est déjà envoyée ou reçue.
- API : `PUT /api/commandes/{id}` (permission `creer_commande`), schéma
  `DemandeModificationCommande`, action de journal `modification_commande`.
- Tableau de bord : le rafraîchissement de 10 s ne vide plus l'écran avant de le
  remplir (suppression du clignotement « — », garde anti-requêtes superposées).
- Fiche produit : le champ « Fournisseur » était déclaré mais jamais rempli ;
  il pointe maintenant vers la base des fournisseurs et suit les ajouts /
  modifications de l'onglet Fournisseurs.
- Vérifications : `pytest -q` → **364 passed** ; scénario navigateur du champ
  fournisseur (options GAPOB / LABOREX / SOBAPS / UBIPHARM / UBPHAR visibles).

**Suite de la séance — onglet Entrées en stock** :

**Symptôme** : l'onglet 📥 Entrées était très lent, le fournisseur était
impossible à choisir et l'application finissait par planter.

**Cause** : l'écran téléchargeait toute la base (12 354 articles, ≈ 5 Mo de
JSON) à chaque ouverture, puis reconstruisait un formulaire complet pour chaque
article — et recommençait toutes les 10 secondes par le rafraîchissement
automatique, ce qui refermait le menu du fournisseur en cours d'utilisation.

**Correctifs** :
- L'API `GET /api/medicaments` accepte `limite` (0 = tout, plafond 5 000).
  L'écran Entrées demande **50 articles** ; l'onglet Stock **501** (500 affichés).
- Recherche différée de 350 ms (plus une requête par touche) et réponses
  obsolètes ignorées.
- Le rafraîchissement automatique de 10 s est **suspendu** sur l'écran Entrées :
  chargement à l'ouverture, à la recherche et après validation.
- Le sélecteur fournisseur n'est reconstruit que si la liste change réellement :
  la sélection survit aux rechargements.
- Quantités, lots, péremptions, prix et TVA en cours de saisie sont relus avant
  chaque rendu ; la ligne validée est remise à zéro (quantité 1, lot vide).
- Un résumé indique « 50 premiers résultats — précisez la recherche ».

**Mesures sur copie de la base réelle** : sans limite 12 354 articles / 4,97 Mo
/ 327 ms ; avec `limite=50` : 50 articles / 19,6 Ko / 6 ms. Écran affiché en
436 ms, fournisseur conservé après recherche, saisie intacte après 12 s,
validation testée (stock 18 → 20).

**Tests** : 2 nouveaux tests (`test_liste_limitee`, `test_liste_medicaments_limitee`) ;
`pytest -q` → **366 passed**.

---

## Séance du 2026-11-09 — Correctifs du comptoir

**Ce qui a été fait** :
- Fiche produit : le PC enregistre une modification sans envoyer le stock
  (avant, le serveur refusait tout l'enregistrement). Le téléphone fige stock,
  lot et péremption sur une fiche déjà créée.
- Entrée au PC : choix de TVA de la ligne (taux du produit, exonéré, taux saisi),
  sans changer la fiche.
- Menu du PC : Produits, Alertes et Assistant suivent les modules cochés.
- Guide : facture interne, stock entré seulement à la réception, comptes de tests
  alignés sur la suite réelle.

**Tests** : suite pytest complète.

---

## Séance du 2026-11-06 — Chantiers P, Q, R (TVA ligne, doc, migrations)

**Ce qui a été fait** :
- **P (#43)** : TVA ajustable par ligne à la réception et à l'entrée (taux du
  produit / exonéré / taux saisi). Le catalogue produit n'est pas modifié.
- **R (#46)** : `PRAGMA user_version` + `serveur/core/migrations.py` (version 1).
- **Q (#45)** : README, CHANGELOG, suivi et journal alignés sur le code.
- Issue **#42** fermée (déjà livrée en #44).

**Tests** : suite pytest complète.

---

## Séance du 2026-11-06 (issue #42) — Chantier O : formulaires réception/entrées aérés, libellés visibles

**Ce qui a été fait** :
- **Libellés visibles** : sur l'écran Entrées et le formulaire de réception,
  chaque champ (Quantité, N° de lot, Péremption, Achat si « voir_prix_achat »,
  Prix public, Montant HT) est maintenant un `label.champ` avec son libellé
  au-dessus — les placeholders deviennent de simples indications
  « Facultatif ». Les attributs `data-*` (contrats JS) ne changent pas.
- **Blocs aérés en grille** (`style.css`) : `.champs-entree` et `.lot-reception`
  passent en `display: grid` avec `repeat(auto-fit, minmax(8.5rem, 1fr))` et un
  écart de 0,6 rem (≥ 0,5 rem demandé) : deux champs larges par ligne sur un
  téléphone de 360 px, une ligne aérée sur bureau, retour à la ligne propre
  sans débordement. La ligne de l'écran Entrées empile le nom de l'article
  au-dessus des champs (classe `ligne-entree`).
- **Un bloc par lot reçu** : bordure autour de chaque `.lot-reception`, bouton
  « + Ajouter un lot » sur toute la largeur, total reçu/commandé en gras avec
  filet (⚠ conservé si différent). Mise en évidence du nom de l'article dans
  le formulaire de réception.
- **Aucun comportement modifié** : uniquement de la mise en forme (HTML des
  formulaires + CSS). Les largeurs `.saisie-*` restent inchangées pour les
  autres écrans (inventaire, suggestions) — elles sont neutralisées dans la
  grille par `.champ input { width: 100% }`.
- **Vérification en navigateur réel** (`scripts/capturer_chantier_o.py`,
  Firefox headless, base temporaire) : captures avant/après de l'écran Entrées
  et du formulaire de réception (deux lots, total ⚠ 17/12) à **360 px** et
  **1280 px** dans `captures/chantier-o-*.png` ; aucun défilement horizontal à
  360 px. Détail technique : Firefox headless impose 500 px de largeur
  minimale de fenêtre — le mobile est donc capturé dans un iframe de 360 px
  (page-outil temporaire créée puis supprimée par le script) et seule l'image
  de l'iframe est enregistrée.

**Tests** : suite complète verte (349 tests), aucun test modifié (les
comportements ne changent pas). Suivi : WEB-11 coché, tâche E49 cochée.

**Prochaine étape** : reconfirmation tactile sur téléphone (WEB-06 et WEB-11).

---

## Séance du 2026-11-05 (issue #17) — Chantier G : journal figé, TVA, vente sans prix ✅

**Ce qui a été fait** (l'import BDPM était déjà livré par la PR #26) :
- **Journal figé** : la table `journal` n'a plus de clé étrangère sur
  `utilisateur_id` (qui déclenchait `ON DELETE SET NULL` à la suppression d'un
  compte) et porte une nouvelle colonne `utilisateur_nom` : l'identifiant ET le nom
  sont recopiés au moment de l'écriture et restent figés pour toujours. Le trigger
  append-only interdit désormais tout UPDATE de ces deux colonnes, **y compris
  mettre `utilisateur_id` à NULL** (le SET NULL automatique était la seule
  exception tolérée — elle n'a plus de raison d'être). Migration automatique des
  bases existantes : table reconstruite sans FK (procédure SQLite standard, mêmes
  identifiants), noms recopiés depuis les comptes encore existants ; le filtre du
  journal par auteur lit le nom figé (une entrée reste attribuable après la
  suppression du compte).
- **Sémantique TVA (décision qui prime)** : les produits existants à `tva_taux = 0`
  (qui voulait dire « 18 % ») sont migrés vers **-1 (exonéré)** ; le **défaut d'un
  médicament neuf est -1** (ajout, API, web, terminal) ; **la facture applique
  uniquement le taux saisi sur le produit** : -1 = exonéré, seul un taux explicite
  (18, 5, …) est taxé, **0 est refusé avec un message clair**. Les lignes de vente
  figées à 0 (taxées au taux global au moment de la vente) reçoivent ce taux
  **en clair** (18 par défaut, `round(TVA_TAUX × 100)`) : les factures déjà émises
  gardent exactement leurs chiffres — l'historique n'est jamais réécrit. Les
  champs web et terminal affichent « vide = exonéré » et l'éditeur masque -1.
- **Vente sans prix refusée** : dans `enregistrer_vente`, une ligne dont
  `prix_vente_min` est 0 lève `ErreurVente` (« … n'a pas de prix de vente : vente
  refusée… ») AVANT toute écriture, dans la transaction : ni vente, ni stock, ni
  audit — y compris quand une seule ligne d'un panier mixte est à 0. L'API répond
  400 avec ce message.

**Décisions prises** :
- Les lignes de vente historiques figées à 0 ne sont PAS migrées vers -1 (cela
  effacerait la TVA déjà collectée) : elles reçoivent le taux global en clair, la
  seule conversion qui laisse chaque facture passée identique au franc près.
- Un `tva_taux = 0` saisi explicitement est REFUSÉ (400/erreur métier) plutôt que
  silencieusement converti : « 0 n'a plus aucun sens » doit se voir, pas se deviner.
- Le journal garde un `utilisateur_id` NULL pour les actions du système (l'auteur
  s'affiche « — », comme avant) ; la nouvelle colonne `utilisateur_nom` reste vide
  dans ce cas.

**Tests** : 17 nouveaux/adaptés (JOU-01 à JOU-08, TVA-01 à TVA-08, VEN-14 à VEN-16),
suite complète verte (322 tests), captures avant/après en navigateur réel (Firefox
headless, base temporaire) : `captures/tva-avant-*.png` (formulaire « vide = taux
global », facture TVA 46 FCFA) vs `captures/tva-apres-*.png` (formulaire « vide =
exonéré », facture TVA 0 FCFA — même produit 300 FCFA), plus l'écran terminal
`captures/tva-terminal-avant/après-produits.png`.

**Prochaine étape** : revue de la PR, puis chantier suivant à la demande de
l'utilisateur.
## Séance du 2026-11-05 (issue #33) — Chantier K : réception et entrée — prix d'achat, prix public, AIB

**Ce qui a été fait** :
- **Une seule validation** : entrée (`POST /medicaments/{id}/reapprovisionner`) et
  réception (`POST /commandes/{id}/receptionner`) appliquent stock + prix + journal
  + facture fournisseur dans UNE transaction — aucun brouillon ni second clic
  (l'inventaire en deux temps reste tel quel).
- **Prix sur chaque ligne reçue** : `prix_achat_min`, `prix_vente_min` (prix public)
  et `montant_ht_min` facultatifs. Achat saisi → met à jour le produit ET le
  `prix_achat_min` du lot reçu ; PP saisi → valeur exacte conservée ; PP vide +
  achat saisi → achat × 1,31 (arrondi au franc, calcul entier existant) ; rien de
  saisi → rien ne change. Journal : ancien → nouveau prix (détails) en plus de
  l'entrée de stock (avant/apres).
- **Permissions** : le prix public est TOUJOURS saisissable pour qui a
  `entree_stock` / `recevoir_commande` (web et terminal) ; l'achat et le HT ne
  s'appliquent qu'avec `voir_prix_achat` — sans elle, le serveur les IGNORE
  (l'entrée réussit, les prix d'achat ne bougent pas, le bloc « fiscal » ne part pas).
- **AIB paramétrable** : taux en configuration (`PHARMACIE_AIB_MARCHANDISES_IFU`
  = 1 %, `PHARMACIE_AIB_PRESTATIONS_IFU` = 3 %, `PHARMACIE_AIB_SANS_IFU` = 5 %),
  exposés via `/api/sante`. Sur chaque entrée/réception : HT saisi ou calculé
  (quantité × achat appliqué), TVA au taux du produit (18 % global, -1 = exonéré),
  AIB selon l'indicateur **IFU actif** du fournisseur (case sur sa fiche web,
  défaut actif → 1 %), TTC — le tout ENREGISTRÉ dans la même transaction (tables
  `factures_fournisseurs` + `lignes_facture_fournisseur`, montants entiers FCFA,
  jamais de flottant ; net à payer = TTC − AIB, l'AIB est retenu à la source).

**Décisions prises** :
- Les taux vivent en pour cent ENTIERS dans la configuration (pas de flottant
  monétaire) ; la TVA globale reste `PHARMACIE_TVA` (0.18), convertie en 18 pour
  les calculs des factures fournisseurs.
- Sans `voir_prix_achat`, les champs de coût envoyés par un client sont ignorés
  (pas refusés) : conforme à « les prix ne bougent pas » et aux écrans qui les
  masquent ; le prix public, lui, reste accepté.
- Chaque entrée et chaque réception crée sa facture fournisseur (même à HT nul) :
  la table reflète fidèlement chaque opération de réception.

**Tests** : 17 nouveaux (`tests/test_reception_prix_aib.py` : API-34 à API-47 +
TUI-12/TUI-13), suite complète à vérifier, captures avant/après en navigateur réel
prévues dans `captures/`.

**Prochaine étape** : revue de la PR (chantier K), puis chantier suivant à la
demande de l'utilisateur.

---

## Séance du 2026-11-05 (issue #16) — Chantier F : registre des stupéfiants, append-only ✅

**Ce qui a été fait** :
- **Classification réglementaire à trois listes (décision utilisateur en cours de
  chantier)** : le booléen `controle` est remplacé par `liste` (« 1 » = sur
  ordonnance, « 2 » = libre, « stupéfiants »). Migration automatique : `controle = 1`
  → « stupéfiants », `controle = 0` → liste vide (à classer plus tard — décision
  explicite de l'utilisateur), table `medicaments` reconstruite sans la colonne
  (mêmes identifiants, clés étrangères préservées). Formulaire produit web + terminal
  et listes affichent la classification ; l'import BDPM classe « stupéfiants » les
  produits dont la composition contient une substance contrôlée connue.
- **Vente de stupéfiant sous grille officielle** : grille exigée champ par champ
  (date de prescription AAAA-MM-JJ, n° d'ordonnance, prescripteur nom/n° d'Ordre/
  contact/qualité, formation sanitaire, malade/mandataire/détenteur d'animal — une
  zone), messages français, stock intact en cas de refus. Permission
  `gerer_produits_controles` (caissier toujours interdit, inventaires aussi).
- **Table `registre_controles` append-only**, écrite DANS la transaction de la vente :
  numéro séquentiel atomique (compteur `compteurs`, pas de lire-puis-écrire), recopies
  figées (spécialité, DCI, forme, dosage, liste, quantité, prix unitaire entier, lot
  complet, auteur id + nom, date de dispensation = date de la vente), SANS clé
  étrangère (supprimer compte/produit/lot/vente ne change rien) ; triggers : tout
  UPDATE et tout DELETE interdits (même vers NULL) ; annulation = seconde ligne liée
  avec la quantité rendue, la première intacte. Une ligne vendue sur deux lots écrit
  une ligne de registre par lot.
- **Comptoir + consultation** : web (dialog HTML) et terminal (ModalScreen Textual)
  saisissent la grille avant l'encaissement ; consultation lecture seule
  `GET /api/registre-controles` (permission `gerer_produits_controles`) avec vue web
  « 📒 Registre stupéfiants » et écran terminal, 401/403 sinon.

**Décisions prises** :
- Valeur par défaut des produits importés (`controle = 0`) : **liste vide** — réponse
  explicite de l'utilisateur, ni « 1 » ni « 2 » ne sont appliqués.
- Une dispensation répartie sur plusieurs lots écrit une ligne de registre PAR LOT
  (chaque ligne porte l'identité complète de son lot, comme l'exige la grille).
- Le retour (annulation) recopie ses champs depuis la PREMIÈRE ligne (jamais depuis
  le catalogue) : l'écriture originale est figée pour toujours.
- Le comptoir (web et terminal) demande la grille avant l'encaissement ; le serveur
  reste l'autorité (il refuse une grille incomplète même si l'écran est contourné).

**Tests** : 35 nouveaux (REG-01 à REG-09 + grille champ par champ, lots multiples,
numérotation, migration, API-29 à API-33, TUI-10/TUI-11), suite complète verte
(306 tests), captures avant/après en navigateur réel (Firefox headless, base
temporaire) dans `captures/registre-*.png` — avant : encaissement sans grille ;
après : grille ouverte à l'encaissement, remplie puis validée, ligne de registre
écrite et consultée, champ « Classification réglementaire » dans le formulaire
produit.

**Prochaine étape** : revue de la PR, puis chantier suivant à la demande de
l'utilisateur.

---

## Séance du 2026-11-05 (issue #30) — Chantier J : réception multi-lots par produit ✅

**Ce qui a été fait** :
- **Réception web multi-lots** : le formulaire de réception d'une commande affiche,
  par ligne de produit, un bouton **« + Ajouter un lot »** (quantité, n° de lot,
  péremption) et un **total reçu comparé au commandé** (⚠ si différent, jamais
  bloquant tant que chaque quantité > 0). La validation envoie **une ligne par lot** :
  le backend existant crée/complète chaque lot, le stock est la somme, le journal
  trace chaque lot (avant/après).
- **CSV de réception** (`code;quantite;lot;peremption`) : plusieurs lignes du même
  code remplissent **plusieurs lignes de lot** (une par ligne du fichier, la suivante
  s'ajoute au lieu d'écraser) ; l'aide du formulaire l'explique.
- **Terminal aligné** : l'écran d'entrée en stock acceptait déjà un lot par entrée ;
  après une entrée réussie, les champs lot/péremption **se vident** (le lot suivant
  se saisit sans re-soumettre le précédent, qui sinon compléterait le même lot en
  silence) et un texte à l'écran rappelle la règle « un lot par entrée ».
- **Fournisseur visible** : `GET /api/medicaments` renvoie `fournisseur_nom`
  (LEFT JOIN `fournisseurs`) en plus de `fournisseur_id` ; le nom s'affiche dans la
  liste stock, les entrées et le détail produit du web.

**Décisions prises** :
- Avertissement non bloquant côté web uniquement à l'affichage (⚠ par ligne et dans
  la notification de validation) : le backend n'a pas changé (il accepte toute
  quantité > 0, comme demandé).
- Une ligne de lot entièrement vide (ajoutée puis abandonnée) est ignorée à la
  validation ; une ligne remplie exige une quantité > 0.
- Terminal : pas de liste d'attente de lots (l'entrée directe répétée le fait déjà) ;
  le vidage des champs lève le piège du lot re-soumis par mégarde.

**Tests** : 271 verts (6 nouveaux : API-24 à API-28, TUI-09), captures avant/après en
navigateur réel (Firefox headless, base temporaire) dans `captures/reception-*.png` —
avant : une seule ligne de lot, la 2e ligne CSV écrasait la 1re ; après : deux lignes
de lot depuis le CSV, bouton « + Ajouter un lot », total ⚠, fournisseur nommé dans
les listes ; validation réelle → 3 lots (60 + 40 + 5) dans la base temporaire.

**Prochaine étape** : chantier suivant selon le plan (à la demande de l'utilisateur).

---

## Séance du 2026-11-05 (issue #13) — Chantier C : sessions révocables côté serveur ✅

**Ce qui a été fait** :
- Table **`sessions`** (`utilisateur_id`, `jti`, `expire_le`, `revoquee_le`,
  `derniere_activite`), créée automatiquement au démarrage sur les bases existantes ;
  chaque jeton porte un `jti` aléatoire (`secrets.token_hex`, stdlib). Anciens jetons
  sans `jti` refusés → reconnexion unique après la mise à jour.
- **Révocation** : connexion → ligne ouverte (sessions déjà expirées du compte
  clôturées) ; `POST /api/auth/deconnexion` (appelée par le bouton « sortie » du web),
  changement de mot de passe, réinitialisation et désactivation → sessions révoquées.
  Un jeton copié cesse immédiatement de fonctionner.
- **Inactivité contrôlée par le serveur** : `derniere_activite` rafraîchie à chaque
  requête ; au-delà de `PHARMACIE_INACTIVITE` (900 s par défaut) → 401. Le minuteur
  local du web (E6.3) est retiré. Le jeton web passe en `sessionStorage` ; le terminal
  garde le sien en mémoire (inchangé, comme demandé).

**Décisions prises** :
- Délai d'inactivité = 15 minutes (aligné sur l'ancien minuteur du web E6.3),
  réglable par `PHARMACIE_INACTIVITE`.
- Le changement de mot de passe révoque TOUTES les sessions, y compris celle en
  cours : on se reconnecte avec le nouveau mot de passe (la seule façon de tuer un
  jeton copié qui partage le même `jti`).
- Une page web ouverte continue d'être « active » (le rafraîchissement temps réel
  de 10 s est une requête) : l'inactivité serveur s'applique dès que l'onglet cesse
  ses requêtes (fermeture, sommeil). Comportement voulu par la demande
  (« chaque requête » met à jour `derniere_activite`).

**Tests** : 265 verts (20 nouveaux : SEC-11 à SEC-24, API-18 à API-23), captures
avant/après en navigateur réel (Firefox headless) dans `captures/sessions-*.png` :
avant → jeton en `localStorage`, onglet rouvert connecté, jeton encore valide après
« sortie » (200) ; après → jeton en `sessionStorage`, onglet rouvert déconnecté,
jeton révoqué après « sortie » (401).

**Prochaine étape** : chantier suivant selon le plan (tableau de bord #9 s'appuiera
sur `derniere_activite`).

---

## Séance du 2026-11-05 — Coefficient 1,31 du prix public

**Ce qui a été fait** :
- Prix public des médicaments : `PPV = arrondi(prix d'achat × 1,31)`, calcul
  entier `(achat × 131 + 50) // 100`. Un prix de vente à 0 avec un achat
  renseigné est calculé automatiquement. Un prix de vente saisi est conservé
  (parapharmacie). Modifier l'achat sans toucher à la vente recalcule le public.
- Web et terminal : le prix public se remplit au fil de la saisie de l'achat
  (× 1,31). Le coefficient est exposé par `/api/sante`.

**Prochaine étape** : B3, journal avant/après sur les mouvements de stock.

---

## Séance du 2026-11-05 (issue #12) — Chantier B, PR 2/3 : lots et FEFO

**Ce qui a été fait** :
- Table `lots` (numéro, péremption, quantité, prix d'achat). Le stock affiché
  d'un article est la somme de ses lots. Un stock réel déjà en base devient un
  lot d'ouverture, jamais une remise à zéro.
- Réception et entrée en stock : lot et date de péremption obligatoires. Un
  nouveau lot n'écrase plus le précédent. `changer_statut(recue)` refuse :
  seule `receptionner_commande` entre le stock.
- Vente FEFO : le lot qui périme en premier sort d'abord, garde `quantite >= ?`.
  Un lot périmé (jour Africa/Porto-Novo) refuse la vente. L'annulation remet
  les unités dans un lot.
- `modifier_medicament` ne touche plus au stock (inventaire, entrée ou vente).

**Tests** : 198 verts, dont 6 dans `tests/test_lots.py`.

**Prochaine étape** : B3, journal avant/après sur les mouvements de stock.

---

## Séance du 2026-11-04 (issue #14) — Chantier D : horloge unique, facture interne, avoirs ✅

**Ce qui a été fait** :
- Demande de l'utilisateur (audit de sécurité, issue #14) : (1) une seule horloge
  `Africa/Porto-Novo` pour la facture, le rapport de caisse et les statistiques +
  `sqlite3.connect(..., timeout=5)` ; (2) la facture n'est pas une MECeF : afficher
  « Facture interne » tant que l'API DGI n'est pas branchée ; (3) à l'annulation,
  créer un avoir `A-AAAA-NNNNNNNNN` lié à la facture, sans réutiliser son numéro.
  **TVA non touchée** : la règle « 0 = 18 % » reste en place jusqu'au chantier G.
- **Horloge unique** (`serveur/core/horloge.py`, zoneinfo de la stdlib, aucune
  dépendance ajoutée) : `heure_porto_novo()`, `annee_porto_novo()`,
  `date_porto_novo()` et `modificateur_jour_local()` (modificateur SQLite qui relit
  une date stockée en UTC comme un jour de Porto-Novo, UTC+1 sans heure d'été).
  La facture numérote avec l'année locale (plus d'heure du PC) ; le rapport de
  caisse et les statistiques bornent le jour en local ET relisent la date de chaque
  vente en local — le scénario exact de l'issue est testé : une vente de 23 h 30 UTC
  (00 h 30 à Porto-Novo) compte pour le lendemain local, plus jamais pour la veille.
  Les dates restent STOCKÉES en UTC (convention inchangée, les filtres d'analyse ne
  sont pas concernés par ce chantier).
- **`timeout=5`** sur la connexion SQLite du serveur et sur le script de sauvegarde :
  une base verrouillée (sauvegarde en cours, écriture simultanée) fait attendre
  jusqu'à 5 s au lieu d'échouer immédiatement.
- **« Facture interne »** : libellé affiché sur le détail de facture web (impression),
  la notification d'encaissement web et terminal, et les textes techniques
  (docstrings, schéma, config) — plus de « facture normalisée » ni de « MECeF local ».
- **Avoir** : table `avoirs` (id, facture_id unique, numero unique, cree_le) créée
  automatiquement sur les bases existantes au démarrage (schéma rejoué, testé) ;
  séquence d'avoirs distincte (`avoir-AAAA` dans `compteurs`) : `A-AAAA-NNNNNNNNN`
  ne réutilise jamais le numéro de la facture et la suite des factures n'est pas
  perturbée ; un seul avoir par facture (une vente ne s'annule qu'une fois, testé) ;
  une vente ancienne sans facture reste annulable, sans avoir. L'avoir apparaît au
  détail de la vente (`avoir_numero`) et dans la notification d'annulation web.
- **Tests** : 18 nouveaux (HOR-01 à HOR-06, AVO-01 à AVO-07, BDD-01/02, VEN-11 à
  VEN-13) sur base temporaire — suite complète verte, aucune donnée réelle touchée,
  aucune dépendance ajoutée, montants entiers inchangés, TVA inchangée. Web vérifié
  en navigateur réel (Firefox headless) : captures avant/après dans `captures/`.
- Documents mis à jour : `suivi-progression.md` (E31), `plan-tests.md` (HOR, AVO, BDD,
  VEN-11 à VEN-13), `CHANGELOG.md` (0.11.0), ce journal, `plan-pharmacie.md` (§5, §6,
  §14).

**Décisions prises** :
- L'avoir a **sa propre séquence** par année (compteur `avoir-AAAA`), distincte de
  celle des factures : le numéro de la facture annulée n'est jamais réutilisé et la
  numérotation des factures reste continue (pas de trous).
- L'année de l'avoir est celle de l'horloge locale au moment de l'annulation
  (cohérente avec la règle « un document porte l'année de sa création »).
- Le texte exact de l'entrée d'audit d'annulation n'est pas modifié : le rapport de
  caisse s'appuie dessus pour totaliser les remboursements (couplage documenté et
  testé) ; la trace de l'avoir vit dans la table `avoirs`.
- Les dates restent stockées en UTC ; seule la borne du « jour de caisse » passe à
  l'heure locale. Les filtres de l'analyse des ventes gardent leurs dates telles que
  saisies (hors périmètre du chantier, à revoir avec le chantier B si besoin).

**Prochaine étape** : chantier B de l'issue #12 (table `lots` + journal avant/après),
puis le chantier G (TVA : migration des 0 vers -1, défaut -1, seul un taux explicite
est taxé).

---

## Séance du 2026-11-04 (issue #11) — Chantier A : autorisations explicites par rôle ✅

**Ce qui a été fait** :
- Demande de l'utilisateur (audit de sécurité officine-erp ↔ P360, issue #11) :
  (1) les cases de l'écran Comptes doivent être réellement prises en compte —
  aujourd'hui une chaîne vide dans `permissions`/`modules` signifie « préréglage du
  rôle », donc décocher la dernière case fait revenir au préréglage ; (2) le rôle
  pharmacien ne doit plus court-circuiter les cases ; (3) une seule permission
  d'administration, `gerer_acces` (un compte avec le seul droit « mot de passe »
  pouvait réécrire ses propres modules, y compris le journal).
- **Colonnes explicites** : `modules_explicites` et `permissions_explicites` (0/1)
  ajoutées à `utilisateurs` (schéma + migration légère automatique : 0 = préréglage,
  donc les bases existantes gardent exactement leur comportement actuel à la mise à
  jour). 1 + liste vide = aucune opération, pour tous les rôles.
- **Plus de court-circuit pharmacien** : `exiger_permission`/`exiger_module` et les
  vérifications en ligne (caisse, produits contrôlés, statuts de commande) lisent
  désormais les listes résolues du compte, pharmacien compris. Le préréglage de
  l'assistant ne contient plus `gerer_produits_controles` (case à cocher, pas un droit
  de naissance — test E20 adapté : 403 sans la case, 201 une fois cochée).
- **Protection du dernier pharmacien actif** : `definir_permissions` refuse de retirer
  `gerer_acces` au dernier pharmacien actif qui la détient ; `basculer_activation`
  refuse de désactiver le dernier pharmacien actif et le seul gestionnaire des accès
  (jamais de verrouillage de la pharmacie). Messages en français, journalisés.
- **Une seule permission d'administration** : création de compte, modules, permissions,
  activation et réinitialisation de mot de passe passent tous par `gerer_acces` ;
  les permissions `creer_compte` et `reinitialiser_mot_de_passe` sont retirées de la
  liste des permissions disponibles (métier et écran web).
- **Web** : la réponse de connexion renvoie aussi les permissions ; les menus suivent
  les modules du compte pour tous les rôles ; l'écran 👥 Comptes et la barre ADMIN
  suivent `gerer_acces` et les modules ; textes d'aide explicites
  (« préréglage du rôle » ↔ « liste explicite — vide = aucun/aucune »).
- **Tests** : 17 nouveaux (AUT-01 à AUT-17 dans `tests/test_autorisations.py`,
  cœur + API + migration d'une base existante) ; `test_modules_reserves_pharmacien_et_valides`
  adapté (liste vide = aucun module) ; `test_assistant_peut_dispenser_les_controles`
  adapté (case à cocher exigée). Suite complète : **166 tests verts** sur base
  temporaire — aucune donnée réelle touchée, aucune dépendance ajoutée, montants en
  entiers (inchangés). Vérifié en navigateur réel (Firefox headless) : écran 👥
  Comptes avant/après (captures `comptes-autorisations-avant.png` /
  `comptes-autorisations-apres.png`), migration appliquée à chaud sur une copie
  jetable, gestion des comptes visible pour un vendeur avec `gerer_acces`.
- Documents mis à jour : `suivi-progression.md` (E30), `plan-tests.md` (AUT-01 à
  AUT-16, tableau de bord), `CHANGELOG.md` (0.10.0), ce journal, `plan-pharmacie.md`
  (table des routes §6).

**Décisions prises** :
- La création de compte rejoint aussi `gerer_acces` (la demande disait « toute la
  gestion des comptes ») : les permissions `creer_compte` et `reinitialiser_mot_de_passe`
  sont supprimées, ce qui rend vraie la règle « une seule permission d'administration ».
- La protection couvre deux cas : le dernier pharmacien actif (littéral) et le seul
  gestionnaire des accès (anti-verrouillage, même si un autre pharmacien actif existe
  sans `gerer_acces`).

**Prochaine étape** : chantier B de l'issue #12 (table `lots` + journal avant/après),
puis les analyses des entrées en stock et des inventaires.

---

## Séance du 2026-11-04 (issue #8) — Analyse et export des ventes ✅

**Ce qui a été fait** :
- Demande de l'utilisateur : pouvoir **filtrer, totaliser, analyser et exporter** les
  données métier (entrées en stock, ventes, inventaires).
- **Décision utilisateur** (réponse à la proposition) : **pas de nouvelle table** pour
  l'instant. Le chantier B (issue #12) remplacera le texte libre du journal par la table
  `lots` + un journal avant/après ; l'historique des entrées et des inventaires se
  construira sur cette base. **Périmètre de ce ticket réduit aux ventes** (déjà en
  table) — rien n'a été fait sur les entrées ni les inventaires.
- **Analyse des ventes** (`serveur/core/analyses.py`) : `analyser_ventes()` — filtres
  période (inclusive), produit, client, mode de paiement, opérateur ; totaux (nombre,
  total, marge, quantités) et regroupements (par mode de paiement, par jour, par
  produit, par opérateur). Les totaux ne comptent que les ventes **validées** (une
  vente annulée reste listée et marquée, mais son montant a été remboursé).
- **Export CSV enrichi** (`exporter_ventes_csv()`) : une ligne par vente avec facture,
  vendeur, client + téléphone, articles détaillés (« nom × quantité »), total, marge,
  paiement + référence, statut. Montants en entiers (unités mineures), séparateur `;`.
  L'ancienne route `GET /api/export/ventes` est conservée et enrichie : sans filtre,
  le comportement d'origine reste (tout l'historique).
- **API** : `GET /api/analyses/ventes` (module « ventes »), mêmes filtres en paramètres
  de requête ; erreurs de filtre en français (400).
- **Web** : l'écran « 🧾 Ventes / factures » gagne les filtres (période, produit,
  client, paiement, opérateur), la ligne de totaux, les regroupements et un export CSV
  qui reprend les filtres affichés. Pas d'écran « Analyses » séparé : avec les ventes
  seules, l'écran par domaine existant est le point d'entrée le plus simple.
- Tests : 18 nouveaux (cœur + API) → **149 tests verts** ; `scripts/verifier_web.py`
  étendu (étape 10 : filtres, totaux et regroupements des ventes) ; captures
  avant/après dans `captures/` (ventes-analyses-avant.png / ventes-analyses-apres.png).
- **Revue de l'utilisateur (PR #18) — trois défauts corrigés** : (1) le filtre produit
  ne somme plus que les lignes du produit demandé (avant, une vente « sirop +
  paracétamol » filtrée sur le sirop comptait aussi le paracétamol — totaux, marge,
  articles, regroupements, test panier mixte) ; (2) le CSV neutralise les cellules
  commençant par `=`, `+`, `-` ou `@` (formules de tableur) avec une apostrophe, testé ;
  (3) l'export refuse au-delà de 10 000 ventes (« Export refusé… affinez la période »)
  au lieu de couper en silence, testé (cœur + API 400).
- Règles d'`agent.md` respectées : français, montants en entiers, aucune dépendance,
  aucune modification d'architecture (aucune table ajoutée, schéma intact), tests sur
  base temporaire, aucune donnée réelle touchée (bases jetables `/tmp`, ports 8014/8015).
- Documents mis à jour : `suivi-progression.md` (E29), `plan-tests.md` (ANA-01 à ANA-14,
  tableau de bord), `plan-pharmacie.md` (§6 routes, §14), ce journal.

**Prochaine étape** : l'issue #12 (chantier B : table `lots`, journal avant/après) puis
les analyses des entrées en stock et des inventaires sur cette base.

---

## Séance du 2026-11-04 (issue #7) — Journal d'audit : complet, paginé, au terminal ✅

**Ce qui a été fait** :
- Demande de l'utilisateur : l'admin doit revoir **toutes** les opérations (entrées,
  inventaires, ventes, annulations, modifications, connexions…), sur le web **et** au
  terminal ; le web était limité aux 200 dernières entrées ; le terminal n'avait aucun
  écran de journal.
- **Vérification de la journalisation** : relue en entier — toutes les opérations étaient
  déjà tracées (`journaliser_sans_commit` dans stock, ventes, commandes, partenaires,
  securite ; connexion et création de compte dans les routes ; scripts d'import,
  de suggestion et de réinitialisation inclus). Aucune opération manquante : rien à
  corriger, la vérification demandée est documentée ici et dans le PR.
- **Pagination web** : `securite.lister_journal()` accepte `limite` + `decalage`
  (OFFSET, validés) ; `GET /api/journal` expose `limite` (1-1000, défaut 200) et
  `decalage` (défaut 0) — le comportement d'avant reste le défaut. L'écran web
  « 🕵️ Audit » charge 100 entrées à la fois et propose « ⬇ Voir plus » jusqu'à la fin
  du journal, avec un compteur ; les filtres remettent la pagination à zéro ; le
  rafraîchissement périodique (10 s) recharge ce qui est affiché sans remonter l'écran.
- **Écran terminal « 🕵️ Journal »** (`client_terminal/ecrans/journal.py`) : tableau
  Date / Personne / Action / Détails, filtre personne (saisie) et action (liste
  déroulante Textual), « ⬇ Voir plus » paginé, bouton dans l'accueil selon le module
  « journal » comme sur le web. `ClientApi.journal()` ajouté.
- Filtres action complétés (web et terminal) : ajout/suppression de client, suppression
  de commande, import catalogue — mêmes libellés des deux côtés.
- Tests : 7 nouveaux (pagination cœur + API + paramètres invalides + client terminal)
  → **131 tests verts** ; `scripts/verifier_tui.py` étendu (écran journal + filtre) et
  passé de bout en bout sur serveur temporaire ; web vérifié en navigateur réel (200
  entrées avant / « Voir plus » → 273 entrées, « fin du journal »).
- Règles d'`agent.md` respectées : une seule évolution, français, montants en entiers,
  aucune dépendance ajoutée (cairosvg utilisé seulement pour les captures, hors
  `requirements.txt`), aucune modification d'architecture, aucune donnée réelle touchée
  (base temporaire, ports 8014/8015).
- Documents mis à jour : `suivi-progression.md` (E28 cochée), `plan-pharmacie.md` (§6
  route journal, §14), ce journal.

**Prochaine étape** : au choix de l'utilisateur — les 3 évolutions proposées en attente
(relance fournisseurs, produits dormants, ordonnances), ou les actions de mise en
service (Tailscale, systemd, comptes réels — `GUIDE-MAINTENANCE.md`).

---

## Séance du 2026-11-04 (issue #5) — Valeur du stock au prix d'achat ✅

**Ce qui a été fait** :
- Évolution E27 (choisie dans l'issue #5) : le tableau de bord affiche la **valeur du
  stock au prix d'achat**.
  - `serveur/core/stock.py` : `valeur_stock_achat()` — somme des `stock × prix_achat_min`,
    en unités mineures (FCFA), sur base temporaire pour les vérifications ;
  - `serveur/core/ventes.py` : `statistiques()` renvoie `valeur_stock_achat_min`
    (aucune nouvelle route, aucun changement d'architecture) ;
  - tableau de bord web : tuile « Valeur du stock (prix d'achat) » en pleine largeur
    sous les six chiffres existants, réservée au pharmacien comme le reste des stats.
- **Mode de calcul retenu** : prix d'achat **courant par produit** (`prix_achat_min`).
  C'est la même référence que les marges exactes déjà en place, qui figent ce prix au
  moment de la vente : la valeur du stock évolue donc en cohérence avec les marges
  (après une vente, le stock diminue et la valeur aussi ; un changement de prix d'achat
  se reflète immédiatement). La base ne conserve pas d'historique de prix d'achat par
  réception : un calcul « dernière entrée » aurait exigé une modification d'architecture,
  interdite par les règles d'`agent.md` — d'où le choix du prix courant.
- Tests : 1 test bonus (`test_valeur_stock_achat`) + assertions ajoutées dans les tests
  existants des stats (cœur métier et API). Suite complète verte.
- Règles d'`agent.md` respectées : une seule évolution, français, montants en entiers,
  aucune dépendance ajoutée, aucune modification d'architecture, aucune donnée réelle
  touchée (vérifications sur serveur temporaire, port 8014, base jetable).
- Documents mis à jour : `plan-pharmacie.md` (§14), `suivi-progression.md` (E27 cochée),
  ce journal.

**Prochaine étape** : au choix de l'utilisateur — l'une des 3 évolutions restantes
(relance fournisseurs, produits dormants, ordonnances), ou les actions de mise en
service (Tailscale, systemd, comptes réels — `GUIDE-MAINTENANCE.md`).

---

## Séance du 2026-11-04 (issue #3) — Rapport de caisse du jour ✅

**Ce qui a été fait** :
- Cinq évolutions concrètes proposées pour la suite (résumées dans l'issue #3) ;
  la première, qui ne demandait **aucune décision de conception ni action externe**,
  a été implémentée : le **rapport de caisse du jour**.
  - `serveur/core/ventes.py` : `rapport_caisse()` — encaissements valides du jour par
    mode de paiement + annulations du jour (nombre et montant remboursé, ce dernier via
    le texte exact de l'entrée d'audit d'annulation — couplage couvert par un test) ;
  - `GET /api/rapport-caisse` : accessible aux comptes qui ont le module « caisse » ou
    « tableau » (le pharmacien toujours) — qui y accède se règle dans 👥 Comptes ;
  - écran caisse web : bloc récapitulatif actualisé en temps réel (et après chaque
    encaissement), imprimable avec la même mécanique que la facture ;
  - 4 tests bonus (`tests/test_rapport_caisse.py`) ; `pytest` complet → **121 verts**.
- Règles d'`agent.md` respectées : une seule évolution, français, montants en entiers,
  aucune dépendance ajoutée, aucune modification d'architecture, aucune donnée réelle
  touchée (tests et vérifications sur base temporaire).
- Documents mis à jour : `plan-pharmacie.md` (§6 route, §14), `suivi-progression.md`
  (E26 + les 4 propositions en attente), ce journal.

**Prochaine étape** : au choix de l'utilisateur — l'une des 4 évolutions proposées
(valeur du stock, relance fournisseurs, produits dormants, ordonnances), ou les actions
de mise en service (Tailscale, systemd, comptes réels — `GUIDE-MAINTENANCE.md`).

---

## Séance du 2026-11-04 — Revue complète du projet + préparation de la mise en service ✅

**Ce qui a été fait** (revue demandée dans l'issue GitHub #1) :
- Relecture des documents de conduite + revue du code : cohérence plan ↔ code vérifiée,
  suite revalidée — `pytest` **119 verts** (2 nouveaux tests bonus), démo OK,
  réactivité TUI-07 OK, terminal vérifié 7/7 sur base temporaire, CI verte.
- **Corrigé (revue)** : la création d'un client au cours d'une vente utilisait une
  transaction séparée — en cas d'échec après coup, un client « orphelin » aurait pu
  rester en base. Le client rejoint désormais la transaction de la vente (tout ou rien),
  avec 2 tests bonus (`test_client_annule_avec_la_transaction`,
  `test_client_valide_avec_la_vente`).
- **Nettoyage** : variable morte retirée de `stock.py` (`lister_peremptions`).
- **Préparé pour la mise en service** (T5.2, T6.1, T6.3, T6.5 restent à exécuter
  ensemble — aucune donnée réelle n'a été touchée) :
  - procédure **Tailscale** détaillée : GUIDE-MAINTENANCE §9 (T6.1) ;
  - procédure **Ollama** détaillée : GUIDE-MAINTENANCE §10 (T5.2) ;
  - commandes **systemd** complétées : GUIDE-MAINTENANCE §2 (T6.3) ;
  - check-list **comptes réels** : GUIDE-MAINTENANCE §6 (T6.5).
- **Documents remis en cohérence** : README (117 tests, 16 permissions, 39/45, 73/76),
  plan §6 (routes manquantes ajoutées), §13 (état à jour), notes du suivi pointant
  vers les procédures.
- **Dates corrigées** : deux séances datées « 2026-11-05 » décrivent les commits des
  2026-11-03/04 (l'historique git fait foi) → re-datées 2026-11-04 ; même correction
  pour la version 0.9.0 du CHANGELOG.

**Prochaine étape** : les actions utilisateur — Tailscale (compte + sudo), systemd
(sudo), comptes réels (noms à décider), et Ollama quand tu le décideras.
Toutes les commandes sont listées dans `GUIDE-MAINTENANCE.md`.

---

## Séance du 2026-11-04 (suite) — Vérification générale de la suite complète ✅

**Ce qui a été fait** :
- Suite complète revalidée après l'import BDPM (245 médicaments) :
  `pytest` → **115 passés** · web → **9/9** en navigateur réel · terminal → **7/7** ·
  réactivité (TUI-07) → **OK** · **CI GitHub → verte** (exécutée sur le push BDPM).
- Vérificateurs rendus **indépendants des données** (ils supposaient 2 articles de démo) :
  article de test créé par le vérificateur, comparaison du stock sur l'article vendu,
  client lent simulé aligné sur les modules par compte.

**Prochaine étape** : copie disque externe (à rebrancher), puis SYS-01/02 + IA-02.

---

## Séance du 2026-11-04 — Durcissement inspiré d'officine-erp ✅

**Ce qui a été fait** (checklist E19 du suivi) — à partir de l'analyse du dépôt
`Didi121/officine-erp` (socle TypeScript d'ERP d'officine UEMOA) :
- Produits contrôlés (stupéfiants/psychotropes) : permission dédiée, vente refusée (403)
  sans habilitation, **interdite au caissier** (règle réglementaire du repo).
- Désactivation de comptes : 401 uniforme + sessions révoquées immédiatement.
- Audit append-only : triggers SQLite (seul le SET NULL de la suppression d'un compte passe).
- Secret obligatoire ≥ 32 caractères en production (PHARMACIE_MODE=prod).
- CI GitHub Actions (pytest à chaque push).
- Vérifié : 113 tests verts + contrôles réels (caissier bloqué sur Morphine, pharmacien OK,
  UPDATE du journal bloqué).
- **Ajouté ensuite** : profil **assistant** (4ᵉ rôle, dispense les produits contrôlés ; case
  « contrôlé » au terminal ; migration automatique des rôles) + **journal filtrable** par
  personne/action + bouton 🕵️ « tracer » par compte → **115 tests verts**, vérifié en réel
  (assistant 201 sur contrôlé, filtres précis).
- ⚠ Copie disque externe non faite : le disque était débranché.

**Prochaine étape** : recopier sur le disque externe (à rebrancher), puis SYS-01/02 + IA-02.

---

## Séance du 2026-11-04 (nuit 4) — Publication GitHub et sauvegarde externe ✅

**Ce qui a été fait** :
- Dépôt **privé** créé sur GitHub : `Didi121/pharmacie-360` (22 commits poussés, branche `main`,
  `origin` configuré). Aucun secret ni donnée versionné (vérifié avant le push).
- Copie exacte sur le disque externe : `/run/media/abdyhw/SSK SSD/Software/py/pharmacie/`
  (git fonctionnel, `core.fileMode false` pour NTFS ; `.venv` recréable en 2 commandes).
- Rappel sécurité : le disque externe contient `.env` → à garder en lieu sûr (SECURITE.md).

**Prochaine étape** : toujours SYS-01/02 (sudo) + IA-02 (Ollama, reporté).

---

## Séance du 2026-11-04 (nuit 3) — Modules par compte + commandes fournisseurs ✅

**Ce qui a été fait** (checklist E14-E15 du suivi) :
- **Modules par compte** : 12 modules cochables par l'admin dans 👥 Comptes (grille) ;
  vide = préréglage du rôle ; la coche « caisse » contrôle l'encaissement côté API (403),
  menu web ET terminal ; droits relus à chaque requête (changement immédiat).
- **Commandes fournisseurs** : brouillon → envoyée → reçue (la réception entre le stock
  automatiquement, journalisée), historique, suppression limitée aux brouillons.
- **Suggestion automatique de fin de journée** : besoin = max(seuil × 2, ventes 7 j), cron
  22:30 (`scripts/suggestion_journaliere.py` — trace quotidienne au journal), consultable
  à tout moment dans 📦 Commandes + bouton « Créer les commandes » (une par fournisseur).
- Vérifié : 96 tests verts (26 bonus), suggestion journalière exécutée (« Paracétamol +8 chez Labo Santé »).

**Prochaine étape** : toujours SYS-01/02 (sudo) + IA-02 (Ollama, reporté).

---

## Séance du 2026-11-04 (nuit 2) — Compte administrateur et SYS-03 ✅

**Ce qui a été fait** :
- **Compte admin : `dr.demo`** (pharmacien = administrateur) — mot de passe fort généré
  (le mot de passe de démo `motdepasse123` était connu : remplacé). Compte caissier
  `caissier.demo` sécurisé de la même façon. Connexions vérifiées.
- **SYS-03** : cron de sauvegarde installé (02:00 quotidien) et exécuté avec succès.

**Prochaine étape** : SYS-02 (sudo systemctl enable --now pharmacie) puis SYS-01 (Tailscale) —
commandes données à l'utilisateur.

---

## Séance du 2026-11-04 (nuit) — Gestion complète : sécurité, réglementaire, factures MECeF, MoMo ✅

**Ce qui a été fait** (checklist E6→E12 du suivi, toutes cochées) :
- **Sécurité** : force-brute (429 après 5 échecs/15 min), révocation de session (compte supprimé → 401),
  déconnexion auto web (15 min), changement de mot de passe par l'utilisateur.
- **Réglementaire** : lots + péremption (alertes à 90 jours), fournisseurs rattachés aux produits.
- **Facturation normalisée (MECeF local)** : numéro `F-AAAA-NNNNNNNNN` séquentiel par année, écran
  facture imprimable, historique des ventes avec détail, annulation (retour → stock restauré).
- **Paiements** : espèces / MoMo / carte + référence de transaction.
- **Clients** : fiche légère rattachée à la vente. **Export CSV** des ventes.
- **Vérifications** : 89 tests verts (21 nouveaux), web 9/9 navigateur réel, terminal 7/7.
- ⚠ Le numéro de facture suit le format MECeF local ; le masque exact est à confirmer lors de
  l'immatriculation fiscale. L'intégration d'une passerelle MoMo réelle (Orange/MTN/CinetPay)
  demandera les identifiants du prestataire — la structure (mode + référence) est prête.

**Prochaine étape** : SYS-01/02/03 (Tailscale, systemd, cron) + IA-02 (Ollama, reporté).

---

## Séance du 2026-11-04 (soir) — Modules demandés : caissier, entrées, inventaire, thème aion.bio ✅

**Ce qui a été fait** (demandes de l'utilisateur, hors plan initial — notées E1-E4 dans le suivi) :
- **Profil caissier** : 3ᵉ rôle (schéma + validation + API), encaissement depuis n'importe quel
  poste, menu minimal (stock + caisse) sur le web ET le terminal ; aucun droit sur le reste (403 testés).
- **Entrées en stock** : module web « 📥 Entrées » (quantité reçue par article) + bouton « ➕ Entrée »
  sur l'écran stock du terminal (pharmacien).
- **Inventaire** : module web « 📋 Inventaire » (stock théorique vs compté) + `POST /api/inventaire`
  → écarts journalisés dans l'audit (action « inventaire »).
- **Thème aion.bio** : monospace, noir sur blanc, angles droits, boutons plats — appliqué au web,
  au terminal (Textual) et au tableau de bord.
- **Module produits** (ajouté ensuite) : ajouter / modifier / supprimer des articles sur le web
  (« 📝 Produits ») et le terminal (« 📝 Produits ») — le cycle complet est vérifié **en navigateur
  réel** (9ᵉ étape du vérificateur : ajout → modification → suppression), terminal re-vérifié 7/7.
- 7 tests bonus (`tests/test_caissier_inventaire.py`) → **68 tests verts** ; web re-vérifié **8/8**
  en navigateur réel après restylage ; serveur de démo relancé avec 3 profils (dr.demo, caissier.demo).

**Prochaine étape** : toujours SYS-01/02/03 (Tailscale, systemd, cron) + IA-02 (Ollama, reporté).

---

## Séance du 2026-11-04 (suite) — WEB-02→07 et IA-05 vérifiés dans un vrai navigateur ✅

**Ce qui a été fait** :
- **Client web vérifié 8/8 en navigateur réel** (Firefox headless 360 px, `scripts/verifier_web.py`) :
  connexion, tableau de bord (1 alerte sirop), stock + recherche, caisse complète, chat,
  temps réel (stock mis à jour sans recharger — le polling 10 s fonctionne), mise en page sans débordement.
- Cause du blocage : `execute/sync` (JS multi-instructions) échoue de façon intermittente dans
  Firefox headless → contourné par les commandes WebDriver **natives** (element/click/value).
- geckodriver snap : ne se laisse pas tuer par les signaux (AppArmor) → arrêt via
  `systemctl --user stop` des scopes, intégré au script.
- Suivi : **38/45 tâches, 72/76 tests** ; phases 0-4 validées.

**Prochaine étape** : les 4 derniers tests demandent les appareils réels — IA-02 (Ollama, reporté),
SYS-01 (Tailscale), SYS-02 (systemd/reboot), SYS-03 (cron).

---

## Séance du 2026-11-04 — Tests restants : TUI-07 vérifié, navigateur prêt pour l'utilisateur

**Ce qui a été fait** :
- **TUI-07 vérifié automatiquement** (`scripts/verifier_reactivite.py`) : réseau simulé à 2 s
  par réponse → retour en 0,38 s, saisie en 0,17 s, réponse affichée sans erreur après départ
  de l'écran. L'interface ne fige jamais.
- Robustesse ajoutée : quitter un écran pendant un appel réseau ne produit plus d'erreur
  (gardes `NoMatches`), notifications via `app.notify` (toujours valides).
- Web : **temps réel** ajouté (rafraîchissement automatique toutes les 10 s — WEB-07) et
  stock visible dans la liste des articles.
- `scripts/verifier_web.py` prêt : vérifie le web dans un vrai navigateur (Firefox headless,
  360 px) via geckodriver — **à lancer ensemble quand l'utilisateur voudra tester**.
- Unité systemd validée par `systemd-analyze verify` ✓.
- Suite : 61 tests verts, terminal vérifié 7/7, tableau de bord à jour (36/45, 65/76).

**Prochaine étape (avec l'utilisateur, dans SON navigateur)** :
- Lancer le serveur, ouvrir http://localhost:8000 (PC ou téléphone) et dérouler WEB-02→07 + IA-05,
  puis cocher ensemble. Resteront alors : IA-02 (Ollama), SYS-01/02/03 (Tailscale, reboot, cron).

---

## Séance du 2026-11-03 (fin) — Phases 3 à 6 : code livré, validations utilisateur en attente

**Ce qui a été fait** :
- Phase 3 — Client terminal Textual complet, **vérifié par pilotage automatique** (7 étapes :
  connexion, accueil, stock, recherche clavier, caisse, vente réelle, assistant).
- Phase 4 — Client web mobile (HTML/CSS/JS sans framework) : servi (200) et syntaxe JS validée.
- Phase 5 — Assistant IA : interface + liste blanche (jamais de prix ni de données personnelles),
  route `/api/assistant/chat`, chat terminal (vérifié) et web ; 5 tests bonus.
- Phase 6 — `sauvegarde.sh` (testée, rotation incluse), `reinitialiser_mot_de_passe.py` (testé),
  `pharmacie.service`, `.env` avec secret fort. **Exercice de restauration réussi** (stock restauré).
- Suite de tests : **61 passés** (49 du plan + 7 bonus assistant/TUI + cas paramétrés).

**Problèmes rencontrés et solutions** (mémoire pour la suite) :
- Dossier `client-terminal` non importable en Python → renommé `client_terminal`.
- Textual 8 exécute les workers asynchrones sur la boucle d'événements → mise à jour directe
  de l'interface (pas de `call_from_thread`).
- SQLite + FastAPI : connexion ouverte dans un thread, utilisée dans un autre →
  `check_same_thread=False` (une connexion par requête, jamais d'accès concurrent).
- Boutons poussés hors écran par les champs dans les rangées horizontales → CSS `width: 1fr`.
- `pilot.pause()` ne laisse pas passer de vrai temps → attente avec `pause(delay=…)`.

**Restant (actions à faire sur les appareils réels)** :
- [ ] Installer Tailscale (PC + téléphone) puis `tailscale serve --bg 8000`
- [ ] Installer la ligne cron de sauvegarde quotidienne (GUIDE-MAINTENANCE §3)
- [ ] Activer le service : `sudo cp scripts/pharmacie.service /etc/systemd/system/` puis `sudo systemctl enable --now pharmacie`
- [ ] Créer les comptes réels : `python -m scripts.creer_compte …`
- [ ] Tester sur un vrai téléphone (WEB-02 à 07, IA-05) et depuis la 4G (SYS-01)
- [ ] Installer Ollama si l'assistant IA est souhaité (T5.2), puis `PHARMACIE_IA_FOURNISSEUR=ollama`
  — 📌 **reporté par l'utilisateur (2026-11-04)** : en attendant, l'assistant répond clairement
  « non configuré » et tout le reste fonctionne.

**Prochaine étape** : exécuter les actions ci-dessus, puis cocher les dernières cases ensemble.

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
