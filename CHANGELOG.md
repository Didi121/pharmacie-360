# Journal des modifications (CHANGELOG) — Pharmacie 360

> Ce fichier raconte **ce qui a réellement été livré**, version par version.
> Règle : à la fin de chaque phase, déplacer le bloc correspondant de
> « À venir » vers « Historique », avec la date de livraison.
> Format inspiré de *Keep a Changelog*. Ordre : la version la plus récente en premier.

---

## À venir (non publié)

### 0.20.18 — Relance fournisseurs (2026-11-14)
- **📦 Commandes** : une commande envoyée et non reçue depuis 7 jours est
  marquée « à relancer » (web et terminal). `GET /api/commandes/relances`.

### 0.20.17 — Revue Super admin (2026-11-14)
- **🔧 Maintenance** : fermeture automatique (nouvel accès, expiration) annoncée
  à la console ; `PHARMACIE_CONSOLE_WRAP` exigé (32 car., identique à
  `CONSOLE_SECRET`) avant d'ouvrir l'accès.
- **📋 Audit** : liste blanche et catégories dans `partage/politique_audit.py`.
- **🧪 Tests** : journaux des deux côtés, export ventes refusé, expiration,
  pharmacie « Sambo » sur le même chemin de licence. Racine **534 passed**,
  console **73 passed**.

### 0.20.16 — Opérateurs console (2026-11-14)
- **👤 Plusieurs opérateurs** : `POST /api/auth/operateurs` (jeton requis),
  `POST /api/auth/operateurs/{id}/desactivation` ; impossible de désactiver le
  dernier actif ; journal console sur création et désactivation.
- **🔒 Séparation caisse** : `serveur.core.securite.ROLES` inchangé ; jeton
  console refusé sur `GET /api/officine`.
- **🧪 Tests** : `console/tests/test_operateurs.py` (+4 SA-21),
  `tests/test_operateurs_console_sa21.py` (2). Racine **531 passed**,
  console **69 passed**.

### 0.20.15 — Consentement explicite (2026-11-14)
- **✅ Consentements** : table locale `consentements` (schéma officine **v12**),
  trois catégories `ventes` / `clients` / `prix`, durée 1–30 jours,
  révocables ; API `POST/GET /api/consentements` (`gerer_acces`).
- **📤 Remontée** : type `consentement` + copie filtrée élargie dans
  `empiler_audit` si consentement actif ; la console (schéma **v10**, table
  miroir) refuse les audits métier sans consentement (**403**).
- **🧪 Tests** : `tests/test_consentement.py` (8). Racine **523 passed**,
  console **69 passed**.

### 0.20.14 — Maintenance côté console (2026-11-14)
- **📡 Remontée `maintenance`** : ouverture / fermeture d'accès, motif,
  échéance, empreinte du jeton ; le jeton part chiffré (Fernet) via
  `PHARMACIE_CONSOLE_WRAP` (même secret que `CONSOLE_SECRET` côté console).
- **🖥️ Console** : schéma **v9**, table `acces_maintenance`, journal
  `maintenance_ouverte` / `maintenance_fermee` ; l'opérateur lit la santé
  détaillée via `GET /api/officines/{id_public}/maintenance/sante` (callback
  `CONSOLE_URL_OFFICINE`).
- **🧪 Tests** : `tests/test_maintenance_console.py` (2). Racine **517 passed**,
  console **69 passed**.

### 0.20.13 — Correctifs évaluation A→R (2026-11-14)
- **Analyse des ventes** : période, regroupement par jour et export CSV
  en jour Africa/Porto-Novo (comme le rapport de caisse).
- **TVA client** : HT/TVA en francs entiers, moitié vers le haut (fini
  l'arrondi bancaire sur flottant).
- **Assistant** : stock = somme des lots, pas la colonne figée.
- **Exports commande/suggestions** : neutralisation des formules CSV.
- **Autorisations** : alertes/péremptions (stock ou tableau) ;
  fournisseurs (fournisseurs, entrées, produits ou commandes).
- **Connexion** : requête sans client → hôte « inconnu », plus de 500.

### 0.20.12 — Performance catalogue (2026-11-14)
- **🔎 Recherche FTS5** : index `medicaments_fts` (nom, code, dosage, forme, DCI)
  avec repli `LIKE` si l'index est absent — schéma **v11**.
- **⚡ SQLite** : cache 64 Mo, `synchronous=NORMAL`, temporaires en mémoire.
- **🌐 API** : `GET /api/medicaments/{id}` (caisse), `GET /api/medicaments/choix`
  (id + nom pour les filtres).
- **📱 Web** : panier par fiche unique, commande libre bornée + debounce 300 ms.
- **🧪 Tests** : racine **507 passed** (+3 API/stock).

### 0.20.11 — Accès maintenance local (2026-11-14)
- **🔧 Ouverture par le pharmacien** : `POST /api/maintenance/acces` (motif
  ≥ 10 caractères, durée ≤ 120 minutes, permission `gerer_acces`) renvoie le
  jeton **une seule fois** ; la base ne garde que son empreinte SHA-256.
- **🔑 Schéma « Maintenance »** : les routes `/api/maintenance/*` acceptent
  `Authorization: Maintenance …` (pas le JWT caissier) : santé détaillée,
  journal filtré par la liste blanche, déclenchement de sauvegarde.
- **🚫 Périmètre fermé** : un jeton de maintenance ne peut pas vendre, écrire
  le stock, gérer les comptes ni ouvrir les routes métier (403 sur
  `POST /api/ventes`).
- **📓 Journal** : `ouverture_acces_maintenance` et
  `fermeture_acces_maintenance` (expiration ou fermeture manuelle), sans le
  jeton en clair.
- **🧪 Tests** : `tests/test_maintenance_acces.py` (8). Racine **485 passed**.

### 0.20.10 — Suspension et expiration effectives (2026-11-14)
- **🔒 Ventes bloquées, rien d'autre** : une licence `suspendue` ou `expiree`
  (date Porto-Novo atteinte) refuse les **nouvelles ventes** avec un message
  français (403), avant toute transaction : ni vente, ni stock, ni journal
  écrits. La lecture du stock, la sauvegarde et la connexion restent possibles.
  Sans `PHARMACIE_CONSOLE_URL`, ou avant la première activation
  (`en_attente`), rien ne change.
- **⏳ Grâce de 14 jours** : après une activation, si la console n'a pas
  confirmé la licence depuis plus de 14 jours, les nouvelles ventes sont
  refusées à leur tour.
- **🔔 Bandeau 7 jours** : la connexion et la santé authentifiée annoncent
  `expire_le`, les jours restants et un avertissement dans les sept derniers
  jours ; une licence échue ou suspendue affiche son message.
- **🖥️ Console** : boutons « Suspendre » / « Rétablir » avec motif obligatoire,
  journalisés (`licence_suspendue`, `licence_retablie`). La réponse signée des
  remontées porte désormais l'état de licence ; l'officine l'applique à chaque
  échange et continue d'envoyer même suspendue, afin de recevoir son
  rétablissement.
- **🔑 Connexion** : le refus d'identifiants dit « Connexion refusée : nom
  d'utilisateur ou mot de passe incorrect. », distinct du message de session
  expirée.
- **🧪 Tests** : `tests/test_licence_effective.py` (14),
  `console/tests/test_licence_effective_console.py` (5), suspension/rétablissement
  intégrés dans `tests/test_remontee_envoi.py`. Console **69 passed**, racine
  **477 passed**.

### 0.20.9 — Compte-rendu de mise à jour (2026-11-13)
- **📤 File locale** : les événements `mise_a_jour` sont envoyés avec les
  remontées signées, sans appel réseau si la console n'est pas configurée.
  La charge ne contient que la version, le statut et un code fermé.
- **🗃️ Console, schéma v8** : table `deploiements`, idempotente par officine et
  clé de remontée, avec les statuts `reussi` et `retour_arriere` et sans texte
  d'exception.
- **📊 Parc** : `GET /api/officines` et le détail exposent
  `derniere_mise_a_jour` (version, statut, code, date).
- **🧪 Tests** : succès, rollback santé, rejeu idempotent et affichage du
  dernier déploiement. Console **64 passed**, racine **461 passed**.

### 0.20.8 — Installation à la fermeture, sauvegarde, retour arrière (2026-11-12)
- **🕙 Fenêtre de fermeture** : installation automatique autorisée de 22 h 30
  à 00 h 30 (Porto-Novo) si aucune session n'est active depuis 15 minutes.
- **📦 Protocole complet** : `serveur/core/mise_a_jour.py` télécharge le paquet,
  vérifie sa signature et son empreinte, sauvegarde la base locale hors
  rotation (`pharmacie-avant-maj-<version>-<horodatage>.db`), extrait le code
  dans `releases/<version>/`, applique les migrations avec le nouveau code,
  bascule le lien `courant`, puis vérifie la santé via `GET /api/sante`.
- **↩️ Retour arrière automatique** : en cas d'échec avant la santé, la base est
  restaurée depuis la sauvegarde et le lien `courant` repasse sur la version
  précédente.
- **🔑 Clé de publication épinglée** : `officine.cle_publique_publication_console`
  (schéma serveur **v9**) transmise à l'activation et utilisée pour vérifier
  le manifeste de mise à jour.
- **🔘 Bouton « Installer maintenant »** : `POST /api/maj/installer`, protégé par
  la permission `gerer_acces`, déclenche la même séquence en mode forcé.
- **🧪 Tests** : `tests/test_mise_a_jour.py` (14 tests). Console **61 passed**,
  racine **460 passed**.

### 0.20.7 — Paquet de mise à jour signé (2026-11-12)
- **📦 Archive signée** : `console/paquets.py` construit un `.tar.gz` du code
  en excluant `.git`, `.venv`, `.env`, `serveur/data/`, `console/data/`,
  `*.db`, `captures/`. Un manifeste JSON contient version, schéma cible,
  empreinte SHA-256 et notes ; il est signé avec la clé de publication
  Ed25519 dédiée (`console/data/cles/publication.key`, distincte de la clé
  de session des opérateurs).
- **🗃️ Table `paquets`** (schéma console **v7**) : version unique, empreinte,
  signature, notes, date de publication, date de retrait.
- **🔑 API opérateur** : `POST /api/paquets` (publier), `GET /api/paquets`
  (liste), `POST /api/paquets/{version}/retirer`. Chaque action est
  journalisée dans `journal_console`.
- **📥 API officine** : `GET /api/paquets/{version}/telecharger`, protégée par
  la signature Ed25519 de l'officine, l'horodatage, le nonce anti-rejeu et
  la licence active. Renvoie manifeste + archive encodée en base64.
- **🛡️ Vérification** : empreinte et signature sont revérifiées à chaque
  téléchargement ; archive modifiée → 500, paquet retiré → 410, signature
  fausse ou licence inactive → 401.
- **🧪 Tests** : `console/tests/test_paquets.py` (10 tests). Console
  **61 passed**, racine **446 passed**.

### 0.20.6 — Écran console : parc et dernière remontée (2026-11-12)
- **🖥️ Écran Super admin** : routes `GET /api/officines` et
  `GET /api/officines/{id_public}` protégées par jeton opérateur.
- **📊 Vue technique** : nom, ville, statut de licence, date de la dernière
  remontée `sante`, date et résultat de la dernière remontée `sauvegarde`,
  nombre de copies d'audit. Aucun prix, aucun client, aucun patient, aucun
  registre.
- **🔒 Isolation** : chaque officine ne voit que ses propres copies de journal.
- **🧪 Tests** : `console/tests/test_officines.py` (4 tests). Console
  **51 passed**, racine **446 passed**.

### 0.20.5 — Copie filtrée du journal d'audit (2026-11-12)
- **📋 Liste blanche** : constante `file_remontee.LISTE_BLANCHE_AUDIT` avec les
  23 actions exactes du plan §8.1. Les actions métier (`vente`,
  `annulation_vente`, `ajout_client`, `modification_medicament`, …) ne créent
  **aucune** ligne de file ; le registre des stupéfiants n'est jamais lu.
- **🗃️ Table locale** : colonne `journal.remonte_le` (schéma **v8**) pour
  savoir quelles lignes ont déjà été empilées. Le trigger append-only du
  journal reste intact : on ne peut modifier aucune ligne d'audit.
- **📤 Empilement** : `file_remontee.empiler_audit(conn)` copie dans la file
  locale les lignes blanches non encore remontées, avec `journal_id`, auteur,
  action, détails et horodatage.
- **📥 Console** : table `copies_journal` (schéma console **v6**),
  `UNIQUE(officine_id, journal_id)` ; `POST /api/remontees` accepte le type
  `audit` et stocke la copie. Rejeu idempotent.
- **🔁 Envoi** : `envoyer_file()` envoie aussi les lignes `audit` signées,
  vérifie la réponse et marque `journal.remonte_le` après succès.
- **🛡️ Lecture seule** : `GET /api/journal/{id_public}` renvoie les copies
  d'une officine, protégée par jeton opérateur ; aucune route DELETE/PUT.
- **🧪 Tests** : `tests/test_remontee_audit.py` (5 tests) et
  `console/tests/test_remontees_audit.py` (3 tests). Console **47 passed**,
  racine **446 passed**.

### 0.20.4 — Remontée de la santé et des sauvegardes (2026-11-12)
- **📡 Envoi signé** : `serveur/core/file_remontee.py` envoie les remontées
  `sante` et `sauvegarde` vers `POST /api/remontees` de la console quand
  `PHARMACIE_CONSOLE_URL` est renseignée et la licence locale est `active`.
  Chaque requête est signée avec la clé privée Ed25519 de l'officine ; la
  réponse de la console est vérifiée avec la clé publique épinglée dans
  `officine.cle_publique_console`.
- **🗃️ Réception console** : `POST /api/remontees` vérifie la signature,
  l'horodatage (±5 min), le nonce anti-rejeu, la licence active de
  l'officine, puis enregistre la remontée dans `remontees` (schéma console
  **v5**). Une même clé d'idempotence pour une même officine ne crée qu'une
  seule ligne : le rejeu renvoie le même `200 {"recu":true}`.
- **🔁 Réessais** : en cas d'échec réseau ou de réponse non vérifiée, la ligne
  reste locale, `tentatives` augmente et le prochain essai est programmé :
  30 s, 2 min, 10 min, 1 h, puis toutes les 6 h.
- **🚫 Hors ligne** : URL vide, console non préparée ou licence inactive →
  aucun appel réseau, la file reste intacte.
- **🔒 Filtrage** : seuls les types `sante` et `sauvegarde` partent pour ce
  ticket ; le JSON ne contient aucun nom de médicament, prix, client ou
  montant de vente.
- **🧪 Tests** : `tests/test_remontee_envoi.py` (7 tests, aller-retour signé,
  rejeu, panne réseau + réessai, licence inactive, absence de chemin absolu,
  vente inchangée) ; `console/tests/test_signature.py` mis à jour pour la
  nouvelle réponse. Console **44 passed**, racine **441 passed**.

### 0.20.3 — Activation de la licence (2026-11-12)
- **🔑 Activation** : `POST /api/activation` côté console — clé de licence,
  clé publique Ed25519, `id_public`, nom et ville ; la console compare
  l'empreinte à `licences`, épingle la clé publique et renvoie statut,
  formule, expiration et clé publique de la console.
- **♻️ Idempotence** : même clé + même clé publique → même réponse, aucune
  deuxième officine ; même clé + autre clé publique → **409** « Clé
  refusée. » ; clé inconnue ou mal formée → **401** « Clé refusée. »
  (message unique).
- **🚦 Limite** : 5 échecs par adresse en 15 minutes
  (`CONSOLE_MAX_ECHECS_ACTIVATION`, `CONSOLE_FENETRE_ECHECS_ACTIVATION`) ;
  un succès remet le compteur à zéro, la 6e tentative est bloquée en **429**.
- **🗃️ Console** : schéma **v4** — colonne `officines.ville`, migration
  idempotente depuis la v3.
- **🔐 Officine** : `serveur/core/cles.py` crée la clé privée Ed25519 dans
  `serveur/data/cles/officine.key` (32 octets, `0600`, dossier `0700`,
  ignorée par git) ; `serveur/core/activation.py` redemande la clé de
  licence (jamais stockée en clair), appelle la console et épingle sa clé
  publique dans `officine.cle_publique_console` (schéma **v7**). Une clé de
  console déjà épinglée ne peut pas être remplacée à la réactivation.
- **🌐 Route** : `POST /api/officine/activation` (permission `gerer_acces`) ;
  URL vide → 409 « Console non configurée. » sans aucun appel réseau ;
  console injoignable → 503 ; clé refusée → 401 ; conflit → 409 ; limite
  console → 429. Le client web propose une seconde saisie temporaire et vide
  le champ après la tentative.
- **🔒 Transport** : la clé de licence ne part que vers une console en HTTPS ;
  HTTP est permis uniquement sur loopback pour les installations locales et
  les tests.
- **📦 Dépendance** : `cryptography>=43` ajoutée à `requirements.txt` racine
  (elle était déjà dans `console/requirements.txt` depuis SA-08).
- **🧪 Tests** : 12 tests console et 14 tests racine, dont une console
  uvicorn temporaire pour l'activation heureuse, le rejeu et la vente
  avant/après, clé console déjà épinglée et formulaire web ; console
  **44 passed**, racine **434 passed**.

### 0.20.2 — Console : authentification mutuelle (2026-11-12)
- **🔏 Messages signés** : `console/signature.py` implémente la chaîne
  canonique du plan §7.2 — méthode, chemin, horodatage Unix, nonce UUID et
  empreinte SHA-256 du corps brut, cinq lignes UTF-8 sans fin de ligne
  ajoutée. Signatures **Ed25519** en base64 standard.
- **🗝️ Clés** : `console/cles.py` crée la clé privée de la console au premier
  usage dans `console/data/cles/console.key` (32 octets bruts, droits
  `0600`, dossier `0700`, chemin ignoré par git) ; la clé publique est
  encodée en base64 pour être épinglée sur une officine, sans remplacement
  silencieux.
- **🚫 Anti-rejeu** : table `nonces` (clé primaire `officine_id` + `nonce`,
  oubli après 24 h) ; un nonce n'est consommé qu'après une signature valide.
- **📥 Remontées** : `POST /api/remontees` refuse d'un **401 uniforme** si
  l'horloge s'écarte de plus de 5 minutes, si le nonce est rejoué, si la clé
  publique ne correspond pas ou si le corps est modifié. La réponse `200`
  `{"recu":true}` porte `X-Signature-Console`.
- **🗃️ Base** : schéma console **v3** — `officines.cle_publique` et table
  `nonces`, migration idempotente depuis la v2.
- **📦 Dépendance** : `cryptography>=43` dans `console/requirements.txt`
  **uniquement** ; la racine reste sans cette dépendance jusqu'à SA-09.
- **🧪 Tests** : 15 tests dédiés avec vecteur figé (chaîne canonique et
  signature attendues), dont corps modifié, nonce rejoué, horodatage ±10 min,
  mauvaise clé, clé privée `0600` et migration v2 → v3 ; console
  **32 passed**, racine **420 passed**.

### 0.20.1 — Console : officines, licences et journal (2026-11-12)
- **🏥 Parc d'officines** : table `officines` (`id_public` UUID UNIQUE choisi
  par l'officine, nom, date) ; fonctions de création et de liste. Aucune
  colonne de vente, de client, de prix ni de registre.
- **🔑 Licences** : table `licences` (empreinte SHA-256 UNIQUE, aperçu des 4
  derniers caractères, formule `essai` / `annuelle`, statut, expiration) ;
  `emettre_licence` génère une clé `P360-XXXX-XXXX-XXXX` avec `secrets`,
  l'affiche une fois et n'insère que son empreinte.
- **📜 Journal append-only** : table `journal_console` avec triggers qui
  refusent tout UPDATE et tout DELETE ; le nom de l'opérateur est copié dans
  la ligne, aucune clé en clair n'y entre.
- **🛠️ Script** : `python -m console.scripts.creer_licence --officine-id 1
  --operateur admin --formule essai --expire-le 2027-11-12`.
- **Base** : schéma console **v2**, migration idempotente depuis la v1.
- **Tests** : 8 tests dédiés (liste vide, création, empreinte et aperçu,
  unicité de deux clés, append-only, schéma sans tables métier, aucun nom
  d'officine privilégiée, script complet) ; console **17 passed**, racine
  **420 passed**.

### 0.20.0 — Console Super admin : socle (2026-11-12)
- **🖥️ Un deuxième programme séparé** : dossier `console/`, application
  FastAPI sur le port **8100** (exemple lié à `127.0.0.1`), sa propre base
  SQLite `console/data/console.db` et son propre secret `CONSOLE_SECRET`.
  Elle n'importe jamais `serveur` et n'ouvre jamais `serveur/data/pharmacie.db`.
- **🩺 Santé console** : `GET /api/sante` renvoie exactement
  `{"etat": "ok", "service": "console"}` — pas de profil monnaie ni fiscalité
  de la caisse.
- **👤 Opérateurs** : table `operateurs`, mots de passe **bcrypt**, aucun rôle
  de la caisse. `POST /api/auth/connexion` renvoie un jeton JWT ou un **401
  uniforme** ; `GET /api/auth/moi` vérifie le jeton.
- **🔐 Secret** : `CONSOLE_SECRET` d'au moins 32 caractères, obligatoire en
  mode `prod` ; `console/.env.example` ne contient que des valeurs factices.
- **🛠️ Amorçage** : `python -m console.scripts.creer_operateur <nom>
  <mot_de_passe>`, sur le modèle de `scripts/creer_compte.py`.
- **🧪 CI séparée** : nouveau job `tests-console` (`cd console && pytest -q`) ;
  la suite racine reste inchangée à **420 passed**.
- **Tests console** : 9 tests (santé exacte, isolation de `serveur/data`,
  import sans `serveur`, création bcrypt, login + jeton, 401 uniforme, secret
  trop court en prod, script d'amorçage, refus du script en prod).
- **Hors périmètre** : officines, licences, réseau vers la caisse, écran joli,
  bibliothèque `cryptography`.

### 0.19.6 — File de remontée hors ligne (2026-11-12)
- **📥 File locale rejouable** : table `file_remontee` (schéma **v6**),
  `cle_idempotence` UUID **UNIQUE**, type fermé (`sante`, `sauvegarde`,
  `audit`, `licence`, `mise_a_jour`, `maintenance`), charge JSON, date
  d'envoi, tentatives, prochaine tentative et code d'erreur fermé.
- **Idempotence** : réempiler la même clé ne crée pas de deuxième ligne et
  renvoie la ligne déjà présente.
- **Santé et sauvegardes** : chaque instantané et chaque événement de
  sauvegarde est empilé dans la **même transaction** que l'événement. La charge
  ne contient que du technique (versions, tailles, empreinte, résultat) :
  jamais de prix, de client, de vente ni de chemin absolu.
- **Aucun réseau** : `envoyer_file()` retourne immédiatement quand
  `PHARMACIE_CONSOLE_URL` est vide (défaut). Les lignes sont conservées et
  aucun socket n'est ouvert. L'envoi HTTP réel viendra avec SA-10.
- **Charge trop grosse** : au-delà de **64 Ko**, la ligne reste locale avec le
  code `charge_trop_grosse` et n'est jamais envoyée — rien n'est coupé en
  silence.
- **La vente n'empile rien** : `POST /api/ventes` reste inchangé ; un test le
  prouve.
- **Configuration** : `PHARMACIE_CONSOLE_URL=` documentée vide dans
  `.env.example` (ce n'est pas un secret).
- **Tests** : 9 tests dédiés (migration v5 → v6, idempotence, types et clés
  invalides, charge trop grosse, URL vide sans socket, empilement santé,
  même transaction, sauvegarde sans chemin absolu, vente sans empilement) ;
  suite complète **420 passed**.

### 0.19.5 — Trace locale des sauvegardes (2026-11-12)
- **🗄️ Chaque sauvegarde laisse une trace** : `scripts/sauvegarde.sh` appelle
  une fonction Python après la copie SQLite. Une ligne dans
  `evenements_sauvegarde` (nom relatif, succès ou échec, taille, **empreinte
  SHA-256**) et une ligne de journal `sauvegarde`.
- **La copie reste la référence** : si l'écriture de la trace échoue, le
  fichier copié est conservé et le script sort en succès dès que la copie
  existe. Un échec de copie est tracé avec le code `sauvegarde_echouee`, jamais
  le texte d'une exception.
- **Chemins** : seul le nom de fichier relatif est stocké (pas de chemin absolu
  qui pourrait contenir le nom de l'utilisateur).
- **Base** : table `evenements_sauvegarde`, schéma **v5** avec migration
  idempotente depuis la v4.
- **Rotation inchangée** : les 30 copies les plus récentes sont conservées.
- **Tests** : 7 tests dédiés (migration v4 → v5, empreinte, taille, journal,
  code d'erreur fermé, copie conservée si l'écriture échoue, script complet et
  rotation) ; suite complète **411 passed**.

### 0.19.8 — Terminal : création de brouillon corrigée (2026-11-12)
- **🐛 « Créer le brouillon » ne plante plus** quand aucun fournisseur n'est
  choisi : avec Textual 8, un sélecteur vide vaut `Select.NULL`, pas
  `Select.BLANK`. L'écran affiche désormais « Choisissez d'abord un
  fournisseur » au lieu de lever `ValueError`.
- **Tests** : sélecteur vide (avertissement, aucun appel réseau) et parcours
  complet (fournisseur choisi → brouillon envoyé à l'API) ; suite complète
  **423 passed**.

### 0.19.7 — Caisse : stock et prix toujours visibles (2026-11-12)
- **👁️ Quantité restante et prix sans défilement** : les colonnes Code / Nom /
  Stock / Prix ont une largeur fixe ; un nom ou une DCI longue est tronqué avec
  « … » au lieu de pousser le stock et le prix hors de l'écran.
- **📐 Largeurs adaptatives** : quatre paliers selon la largeur du terminal
  (≥ 120, ≥ 100, ≥ 88, plus étroit) ; sous 88 colonnes la colonne Code est
  masquée pour garder Nom, Stock et Prix visibles.
- **🔎 Nom complet toujours accessible** : la ligne sélectionnée s'affiche en
  entier sous le tableau (code, nom, quantité, prix, seuil).
- **Écrans Stock et Produits** alignés sur le même principe : largeurs fixes,
  troncature et ligne de détail pour le nom complet.
- **Tests** : troncature (`tests/test_texte_terminal.py`) et paliers de la
  caisse à 120 / 100 / 88 colonnes ; suite complète **423 passed**.

### 0.19.4 — Terminal : commandes, ventes et comptes (2026-11-11)
- **📦 Commandes fournisseurs dans le terminal** : liste des commandes, détail
  des lignes, création d'un brouillon depuis les suggestions pour un grossiste
  choisi, envoi, suppression d'un brouillon et réception avec **lot + date de
  péremption par ligne** (le stock n'entre qu'à la réception).
- **🧾 Ventes et factures dans le terminal** : historique des 100 dernières
  ventes, détail (lignes, client, vendeur, TVA, facture interne), annulation
  avec confirmation et avoir.
- **👥 Comptes dans le terminal** : liste des comptes, création, activation /
  désactivation, modules et opérations accordés, réinitialisation d'un mot de
  passe ; un compte sans `gerer_acces` ne voit que **son** changement de mot
  de passe.
- **Raccourcis 8 / 9 / 0** et entrées de barre latérale filtrées par les modules
  du compte ; nouvelle icône `facture` et boîte de confirmation pour les actions
  destructrices.
- **Tests** : 5 tests TUI supplémentaires (écrans, réception, caissier sans
  gestion des accès, raccourcis, création d'un brouillon).

### 0.19.3 — Instantané de santé (2026-11-11)
- **🩺 Santé technique** : `GET /api/officine/sante`, réservée à `gerer_acces`,
  renvoie la version de l'application (fichier `VERSION`), la version du schéma,
  la taille du fichier de base et l'espace disque libre — des entiers ≥ 0.
- **Aucune donnée métier** : ni prix, ni client, ni vente, ni patient, ni
  registre ; les codes d'erreur sont une liste fermée, jamais le texte d'une
  exception.
- **Base** : table `instantanes_sante` (au plus 48 lignes), schéma **v4** avec
  migration idempotente depuis la v3.
- **Fichier `VERSION`** : contenu `0.3.0`, lu par `serveur/main.py` pour le champ
  FastAPI `version` — le numéro affiché ne change pas.
- **Routes publiques inchangées** : `GET /api/sante` et `GET /health` gardent
  exactement leurs clés.
- **Tests** : 9 tests dédiés (VERSION, migration v3 → v4, forme du JSON,
  plafond de 48 lignes, codes d'erreur fermés, aucun socket, 401/403, clés
  publiques) ; suite complète **404 passed**.

### 0.19.2 — Licence locale, sans bloquer la caisse (2026-11-11)
- **🔑 Licence de l'officine** : le pharmacien saisit une clé
  `P360-XXXX-XXXX-XXXX`. Seules son **empreinte SHA-256** et ses **4 derniers
  caractères** sont conservés ; la clé en clair ne va ni en base, ni au journal,
  ni dans un log.
- **Statut `en_attente`** : aucun appel réseau n'est fait (la console n'existe
  pas encore), aucune vente n'est bloquée. L'écran affiche « clé …ABCD ·
  en attente ».
- **API** : `GET` et `POST /api/officine/licence` sous `gerer_acces` (401 sans
  jeton, 403 sans permission, 409 sans identité d'officine, 422 si le format est
  invalide). Journal `licence_enregistree` avec l'aperçu seulement.
- **Base** : table `licence_locale` (une ligne), schéma **v3** avec migration
  idempotente depuis la v2.
- **Tests** : 11 tests dédiés (migration, format, empreinte, aperçu, journal,
  409/422, 401/403, clé absente du fichier SQLite, aucun socket, vente
  toujours possible) ; suite complète **395 passed**.

### 0.19.1 — Super admin : identité locale de l'officine (2026-11-11)
- **🏥 Mon officine** : le pharmacien enregistre le nom, la ville et le pays de
  son officine dans l'écran **Comptes**. Ces informations restent sur le serveur
  local (aucun appel réseau) et sont réservées à la permission `gerer_acces`.
- **Identifiant public stable** : un UUID est créé au premier enregistrement et
  ne change plus, même après correction du nom. C'est lui que la future console
  Super admin reconnaîtra.
- **Base** : nouvelle table `officine` (une seule ligne, `id = 1`), schéma
  **v2** avec migration idempotente depuis la v1.
- **API** : `GET` et `PUT /api/officine` (401 sans jeton, 403 sans
  `gerer_acces`). L'action `identite_officine` est écrite au journal d'audit,
  sans aucun secret. `GET /api/sante` garde exactement ses clés.
- **Tests** : 7 tests dédiés (migration, unicité, UUID stable, journal,
  401/403, aller-retour API) ; suite complète **384 passed**.

### 0.19.0 — Terminal : icônes, thème sombre, navigation (2026-11-11)
- **Icônes** : un seul catalogue (`client_terminal/widgets/icones.py`) pour tous
  les écrans et boutons. Glyphes Nerd Font (chasse 1) ou repli Unicode étroit.
  `PHARMA_ICONES=nerd|unicode|aucune|auto`. Hors terminal (tests, captures),
  `auto` reste en Unicode : les glyphes privés s'afficheraient en carrés.
  Plus d'emoji larges (🏥, 🕵️…) qui décalaient les colonnes.
- **Thème « sambo »** : fond noir, cyan électrique, bordures arrondies sur les
  cartes et les tableaux, une teinte d'accent par module.
- **Navigation** : barre latérale des modules autorisés, barre d'état
  (utilisateur, rôle, serveur joignable ou coupé, heure de Porto-Novo, Ctrl+P),
  palette de commandes Textual (Ctrl+P) limitée aux modules du compte.
- **Stock et caisse** : badges RUPTURE, BAS, J-n et PÉRIMÉ (horizon 180 jours,
  le même que `GET /api/peremptions`).
- Les raccourcis (1–7, F2, F3, F4, Échap), la souris et le filtre par modules
  cochés sont inchangés. Le client ne parle toujours qu'à l'API.

### 0.18.1 — Commandes : grossiste unique, brouillons modifiables, Entrées rapides (2026-11-11)
- **📦 Commandes — suggestion de fin de journée** : un sélecteur « Tout commander
  chez » applique le même grossiste à toutes les lignes en une fois. Chaque ligne
  garde son propre choix pour les **ruptures / non disponibilités** ; la ligne
  déviante est signalée « autre grossiste » et le résumé annonce les commandes
  qui seront créées (ex. « UBIPHARM (3 lignes) · LABOREX (1 ligne) »).
  Un bouton « ↩ Grossistes habituels » rétablit les fournisseurs des fiches.
- **Brouillons modifiables** : la disponibilité change après la préparation.
  Le bouton ✏️ d'une commande en brouillon recharge le formulaire « commande
  libre » : changement de grossiste, quantités ajustables dans le panier, articles
  retirés ou ajoutés, puis « Enregistrer les modifications ». Le stock n'est
  jamais touché ; une commande envoyée ou reçue est refusée. L'action est tracée
  au journal (`modification_commande`).
- **Saisie protégée** : le rafraîchissement automatique de 10 s est suspendu dès
  que l'opérateur touche au formulaire de commande — quantités, lignes cochées,
  grossistes et réception en cours ne sont plus perdus pendant qu'il travaille.
- **Tableau de bord** : le rafraîchissement temps réel de 10 s ne vide plus les
  chiffres et les listes avant de les réafficher : plus de clignotement « — ».
- **Fiche produit** : le champ « Fournisseur » est maintenant relié à la base des
  fournisseurs existants (il restait vide jusqu'ici) et se met à jour après un
  ajout ou une modification dans l'onglet Fournisseurs.
- **📥 Entrées en stock rapides** : la lenteur venait du chargement des 12 000
  articles à chaque ouverture (≈ 5 Mo de données). L'écran ne demande plus que
  **50 articles** (`GET /api/medicaments?limite=50`, `0` = tout pour les exports)
  et prévient « précisez la recherche » au-delà. La recherche est différée de
  350 ms, le rafraîchissement automatique est suspendu sur cet écran, le
  fournisseur reste sélectionnable, et quantités, lots, péremptions et prix ne
  sont plus effacés par un rechargement. Après validation, la ligne revient à 1.
  L'onglet Stock est lui aussi borné à 501 articles demandés (500 affichés).

### 0.18.0 — Comptoir : fiche produit, TVA au PC, menus, guide (2026-11-09)
- **Fiche produit** : l'enregistrement au PC n'envoie plus le stock (le serveur le
  refusait, toute modification échouait). Au téléphone, stock, lot et péremption
  sont figés sur une fiche déjà créée et ne partent plus avec l'enregistrement.
  La création d'un article avec quantité d'ouverture crée toujours son lot.
- **TVA de la ligne à l'entrée, au PC** : taux du produit, exonéré, ou taux saisi.
  La fiche produit ne change pas.
- **Menu du PC** : Produits, Alertes et Assistant suivent les modules cochés,
  pour tous les rôles, comme le téléphone.
- **Guide** : facture interne (pas MECeF) ; le stock d'une commande n'entre qu'à
  la réception ; les comptes de tests du guide ne se contredisent plus.

### 0.17.0 — TVA ligne ajustable, migrations versionnées, doc à jour (2026-11-06)
- **TVA à la réception/entrée (chantier P, #43)** : champ par lot — taux du produit (défaut),
  exonéré, ou taux explicite 1–100 %. N'altère jamais `medicaments.tva_taux`.
- **Migrations numérotées (chantier R, #46)** : `PRAGMA user_version`, module
  `serveur/core/migrations.py`, version courante = 1.
- **Documentation de pilotage (chantier Q, #45)** : README / CHANGELOG / suivi alignés
  sur le code réel.

## Historique récent (publié)

### 0.16.0 — Journal figé, TVA exonérée par défaut, vente à prix 0 refusée (2026-11-05, chantier G, issue #17)
- **Journal figé** : la table `journal` n'a plus de clé étrangère sur
  `utilisateur_id` et porte désormais `utilisateur_nom` (nom recopié au moment de
  l'écriture). Supprimer un compte ne change JAMAIS la ligne d'audit : l'identifiant
  et le nom restent figés. Le trigger append-only interdit tout UPDATE de ces deux
  colonnes, y compris mettre `utilisateur_id` à NULL (seul le SET NULL automatique
  d'une suppression de compte passait avant). Migration automatique : table
  reconstruite, noms recopiés depuis les comptes encore existants ; le filtre par
  auteur lit le nom figé.
- **Sémantique TVA (décision qui prime)** : les produits existants à `tva_taux = 0`
  (qui voulait dire « 18 % ») sont migrés vers **-1 (exonéré)** ; le **défaut d'un
  médicament neuf est -1** ; **la facture applique uniquement le taux saisi sur le
  produit** : -1 = exonéré, seul un taux explicite (18, 5, …) est taxé, 0 est refusé
  avec un message clair. Les lignes de vente figées à 0 (taxées au taux global au
  moment de la vente) reçoivent ce taux EN CLAIR (18) : les factures déjà émises
  gardent exactement leurs chiffres. Web et terminal : « vide = exonéré ».
- **Vente sans prix refusée** : une ligne dont `prix_vente_min` est 0 est refusée
  AVANT toute écriture (plus de facture nulle), avec un message en français ; rien
  n'est écrit (ni vente, ni stock, ni audit) si une seule ligne du panier est à 0.
- **Vérifié** : tests JOU (journal figé + migration), TVA (migration, défaut -1,
  refus de 0, facturation) et vente sans prix, suite complète verte, captures
  avant/après dans `captures/tva-*.png` et `captures/tva-terminal-*.png`.
### 0.15.0 — Réception/entrée : prix d'achat, prix public, AIB (2026-11-05, chantier K, issue #33)
- **Une seule validation** : entrée (`POST /medicaments/{id}/reapprovisionner`) et
  réception (`POST /commandes/{id}/receptionner`) appliquent stock + prix + journal
  + facture fournisseur dans UNE transaction (pas de brouillon ni de confirmation).
- **Prix sur chaque ligne reçue** : `prix_achat_min` et `prix_vente_min` facultatifs.
  Achat saisi → met à jour le produit ET le `prix_achat_min` du lot reçu ; prix
  public saisi → valeur exacte conservée ; PP vide + achat saisi → achat × 1,31
  (arrondi au franc). Journal : ancien → nouveau prix en plus de l'entrée de stock.
- **Permissions** : prix public toujours saisissable (web et terminal) pour qui a
  `entree_stock` / `recevoir_commande` ; prix d'achat et HT seulement avec
  `voir_prix_achat` (sans elle, le serveur les ignore : l'entrée réussit, les prix
  d'achat ne bougent pas).
- **AIB paramétrable** : taux en configuration (`PHARMACIE_AIB_MARCHANDISES_IFU`
  = 1 %, `PHARMACIE_AIB_PRESTATIONS_IFU` = 3 %, `PHARMACIE_AIB_SANS_IFU` = 5 %),
  exposés via `/api/sante`. Chaque entrée/réception enregistre HT (saisi ou calculé
  quantité × achat), TVA (taux du produit, -1 = exonéré), AIB (selon l'indicateur
  **IFU actif** du fournisseur, case sur sa fiche, défaut actif → 1 %) et TTC dans
  la même transaction (tables `factures_fournisseurs` + `lignes_facture_fournisseur`,
  montants entiers FCFA). Net à payer = TTC − AIB (retenue à la source).
- **Vérifié** : API-34 à API-47 + TUI-12/TUI-13 (tests automatiques), captures
  avant/après en navigateur réel dans `captures/`.

### 0.14.0 — Registre des stupéfiants, append-only (2026-11-05, chantier F, issue #16)
- **Classification réglementaire à trois listes** : le booléen `controle` est
  remplacé par le champ `liste` (« 1 » = délivrance sur ordonnance, « 2 » = délivrance
  libre, « stupéfiants » = permission `gerer_produits_controles` + registre). Migration
  automatique des bases existantes : `controle = 1` → « stupéfiants », `controle = 0` →
  liste vide (décision utilisateur : à classer plus tard), table reconstruite sans la
  colonne. Le formulaire produit (web et terminal) et les listes affichent la
  classification ; l'import BDPM détecte les stupéfiants par leur composition.
- **Vente sous grille officielle** : pour `liste = stupéfiants`, la vente exige la
  grille complète (date de prescription AAAA-MM-JJ, numéro d'ordonnance, prescripteur
  nom/n° d'inscription à l'Ordre/contact/qualité, formation sanitaire, malade ou
  mandataire — une zone) ; chaque champ vide est refusé avec un message en français.
  Le caissier reste interdit (le serveur refuse même si l'écran est contourné).
- **Table `registre_controles` append-only**, écrite dans la MÊME transaction que la
  vente (si la ligne ne s'écrit pas, la vente n'existe pas et le stock ne bouge pas) :
  numéro séquentiel jamais réutilisé (compteur incrémenté dans la transaction),
  recopies figées (spécialité, DCI, forme, dosage, liste, quantité, prix unitaire entier
  FCFA, lot `lot_id`/`numero_lot`/`date_peremption`, auteur identifiant + nom, date de
  dispensation = date de la vente) ; aucune clé étrangère vers la table (supprimer un
  compte, un produit, un lot ou une vente ne change aucune ligne) ; triggers SQLite :
  tout UPDATE (même vers NULL) et tout DELETE interdits ; annuler une vente AJOUTE une
  seconde ligne liée à la première avec la quantité rendue.
- **Comptoir et consultation** : le web et le terminal saisissent la grille pour chaque
  ligne « stupéfiants » avant l'encaissement ; consultation en lecture seule
  `GET /api/registre-controles` sous la permission `gerer_produits_controles`
  (vue web « 📒 Registre stupéfiants » + écran terminal), 401/403 sinon.
- **Vérifié** : 29 tests du registre (REG-01 à REG-09 + grille, numérotation, migration,
  lots multiples, API-29 à API-33, TUI-10/TUI-11), suite complète verte, captures
  avant/après en navigateur réel (Firefox headless) dans `captures/registre-*.png`.

### 1.0.0 — Mise en service (Phase 6, en attente des actions utilisateur)
- **Restant à faire** : installation de Tailscale (PC + téléphone, GUIDE-MAINTENANCE §9),
  activation du service systemd (`sudo systemctl enable --now pharmacie`, GUIDE-MAINTENANCE §2),
  création des comptes réels (GUIDE-MAINTENANCE §6), validation sur téléphone réel —
  la sauvegarde cron quotidienne est **déjà installée** (SYS-03 ✓).
- **Déjà livré et testé** : `scripts/sauvegarde.sh` (sauvegarde + rotation), procédure de
  restauration (exercice réussi : stock restauré), `scripts/reinitialiser_mot_de_passe.py`,
  `scripts/pharmacie.service` (validé par `systemd-analyze verify`), `.env` avec secret fort.
- **Ajouté** : route `GET /health` (alias de `/api/sante` pour les outils de surveillance).
- **Revue 2026-11-04** : procédures Tailscale et Ollama détaillées (GUIDE-MAINTENANCE §9-§10),
  transaction du client de vente corrigée (tout ou rien, 2 tests bonus → 119 tests verts),
  documents remis en cohérence avec le code.

### 0.13.0 — Réception multi-lots et fournisseur visible (2026-11-05, chantier J, issue #30)
- **Réception web multi-lots** : dans la réception d'une commande, chaque ligne de
  produit propose « + Ajouter un lot » (n° de lot, péremption, quantité par lot).
  Le total reçu par produit est affiché et comparé au commandé (⚠ si différent,
  jamais bloquant tant que chaque quantité est > 0). La validation envoie une ligne
  PAR LOT (le backend existant crée ou complète chaque lot ; stock = somme ; journal
  avant/après par lot).
- **CSV de réception** (`code;quantite;lot;peremption`) : plusieurs lignes du même
  code créent plusieurs lots (une ligne de lot par ligne du fichier, plus d'écrasement) ;
  l'aide du formulaire le précise.
- **Terminal aligné** : l'écran d'entrée en stock acceptait déjà un lot par entrée
  (répéter pour plusieurs lots) ; après une entrée, les champs lot/péremption se
  vident pour saisir le lot suivant sans re-soumettre le précédent par mégarde, et
  l'écran l'explique.
- **Fournisseur visible** : `GET /api/medicaments` renvoie `fournisseur_nom` (nom du
  fournisseur rattaché) en plus de `fournisseur_id` ; affiché dans la liste stock,
  les entrées et le détail produit du web.
- **Vérifié** : 6 tests bonus (API-24 à API-28 + TUI-09), suite complète verte
  (271 tests), captures avant/après en navigateur réel (Firefox headless) dans
  `captures/reception-*.png`.

### 0.12.0 — Sessions révocables côté serveur (2026-11-05, chantier C, issue #13)
- **Table `sessions`** (`utilisateur_id`, `jti`, `expire_le`, `revoquee_le`,
  `derniere_activite`) : chaque jeton délivré à la connexion porte un `jti` aléatoire
  et sa ligne en base. Créée automatiquement au démarrage sur les bases existantes ;
  les anciens jetons (sans `jti`) sont refusés → chacun se reconnecte une fois.
- **Révocation** : la connexion ouvre la ligne (et clôture les sessions déjà expirées
  du compte) ; le bouton « sortie » du web (nouvelle route `POST /api/auth/deconnexion`),
  le changement de mot de passe, la réinitialisation et la désactivation du compte
  révoquent les sessions concernées : un jeton copié cesse immédiatement de fonctionner.
- **Inactivité contrôlée par le serveur** : chaque requête rafraîchit
  `derniere_activite` ; un jti resté sans requête au-delà de `PHARMACIE_INACTIVITE`
  (900 s = 15 min par défaut) est refusé (401). Le minuteur local du web (E6.3) est retiré.
- **Jeton en `sessionStorage` côté web** : il disparaît à la fermeture de l'onglet au
  lieu de survivre dans `localStorage` ; le terminal garde le sien en mémoire (inchangé).
- **Vérifié** : 20 tests bonus (SEC-11 à SEC-24, API-18 à API-23), suite complète verte
  (265 tests), captures avant/après en navigateur réel (Firefox headless) dans `captures/`.

### 0.11.0 — Horloge unique, facture interne, avoirs (2026-11-04)
- **Horloge unique `Africa/Porto-Novo`** (`serveur/core/horloge.py`) : le jour de
  caisse, l'année des numéros, le rapport de caisse et les statistiques partagent la
  même heure locale (UTC+1). Une vente enregistrée entre minuit et 1 h au Bénin
  (23 h UTC) compte désormais pour le jour de caisse entamé, plus jamais pour la veille.
  Le numéro de facture ne dépend plus de l'heure du PC.
- **`sqlite3.connect(..., timeout=5)`** : une base verrouillée (ex. sauvegarde en cours)
  fait attendre jusqu'à 5 s au lieu de faire échouer la requête immédiatement
  (connexion du serveur + script de sauvegarde).
- **« Facture interne »** : le document s'affiche sous ce libellé (web et terminal) —
  ce n'est pas une MECeF (pas d'IFU, de NIM, de code SECeF ni de QR tant que l'API DGI
  n'est pas branchée). `F-AAAA-NNNNNNNNN` reste un compteur local séquentiel par année.
- **Avoir à l'annulation** : annuler une vente crée un avoir `A-AAAA-NNNNNNNNN` lié à
  la facture (nouvelle table `avoirs`, séquence distincte — le numéro de la facture
  n'est jamais réutilisé, une facture n'a qu'un seul avoir). L'avoir apparaît au détail
  de la vente et dans la notification d'annulation.
- **Vérifié** : 18 tests bonus (HOR-01 à HOR-06, AVO-01 à AVO-07, BDD-01/02, VEN-11 à
  VEN-13), suite complète verte sur base temporaire. La table `avoirs` est créée
  automatiquement sur les bases existantes au démarrage (testé). TVA inchangée
  (règle « 0 = 18 % » conservée jusqu'au chantier G).

### 0.10.0 — Autorisations explicites par rôle (2026-11-04)
- **Cases réellement prises en compte** : colonnes `modules_explicites` et
  `permissions_explicites` (0 = préréglage du rôle ; 1 + liste vide = aucune opération).
  Décocher la dernière case n'écrase plus rien : la liste vide enregistrée est explicite.
- **Plus de court-circuit pharmacien** : `exiger_permission` / `exiger_module`, la caisse,
  les produits contrôlés et les statuts de commande suivent les cases pour **tous les
  rôles**. Le préréglage de l'assistant ne contient plus `gerer_produits_controles`
  (case à cocher, pas un droit de naissance).
- **Protection du dernier pharmacien actif** : refus de lui retirer `gerer_acces` et
  refus de le désactiver (il reste toujours un gestionnaire des accès, jamais de
  verrouillage).
- **Une seule permission d'administration** : création de compte, modules, permissions,
  activation et réinitialisation de mot de passe passent tous par `gerer_acces` (les
  permissions `creer_compte` et `reinitialiser_mot_de_passe` disparaissent — plus
  personne ne peut réécrire ses modules avec le seul droit « mot de passe »).
- **Web** : les menus suivent les modules pour tous les rôles, l'écran 👥 Comptes suit
  `gerer_acces`, la réponse de connexion renvoie les permissions résolues.
- **Vérifié** : 17 tests bonus (AUT-01 à AUT-17), 166 tests verts. Migration légère
  automatique (colonnes ajoutées avec 0 = préréglage : le comportement des bases
  existantes est conservé à la mise à jour, testé et vérifié en conditions réelles
  sur une copie jetable).

### 0.7.0 — Modules demandés (2026-11-04)
- **Ajouté** : profil **caissier** — encaissement depuis n'importe quel poste, menu minimal,
  aucun droit sur le stock, les comptes ni les chiffres (7 tests bonus)
- **Ajouté** : module **entrées en stock** (réception de marchandise) sur le web et le terminal
- **Ajouté** : module **inventaire** (comptage → écarts journalisés dans l'audit), `POST /api/inventaire`
- **Ajouté** : thème **aion.bio** (monospace, noir sur blanc, angles droits) sur le web,
  le terminal et le tableau de bord
- **Ajouté** : module **produits** (catalogue) : ajouter / modifier / supprimer des articles,
  sur le web (« 📝 Produits ») et le terminal (« 📝 Produits », pharmacien) — l'API existait,
  l'interface manquait

### 0.8.0 — Gestion complète de la pharmacie (2026-11-04)
- **Sécurité** : limite anti force-brute (5 échecs/15 min → 429), révocation de session
  (compte supprimé → 401), déconnexion auto du web après 15 min d'inactivité, changement de
  mot de passe par l'utilisateur, journal d'audit consultable
- **Réglementaire** : numéros de lot + dates de péremption (alertes à 90 jours), fournisseurs
  (CRUD + rattachement aux produits)
- **Facturation normalisée MECeF locale** : chaque vente reçoit un numéro `F-AAAA-NNNNNNNNN`
  séquentiel par année, écran facture imprimable, historique des ventes avec détail
- **Paiements** : modes **espèces / MoMo / carte** + référence de transaction
- **Clients** : fiche légère (nom + téléphone) rattachée à la vente
- **Retours** : annulation de vente → stock restauré + audit (pharmacien)
- **Export CSV** des ventes
- **Modules par compte** : l'administrateur coche les modules accordés à chaque utilisateur
  (grille dans 👥 Comptes ; vide = préréglage du rôle ; « caisse » contrôle l'encaissement —
  menu web ET terminal, droits relus à chaque requête)
- **Permissions par opération** : 15 opérations sensibles cochables par compte
  (ajouter/modifier/supprimer produit, entrée en stock, inventaire, annulation de vente,
  comptes, fournisseurs, commandes) — chaque écriture est refusée (403) sans la permission,
  indépendamment des menus ; les lectures (historique, journal, statistiques) suivent les modules
- **Commandes fournisseurs** : brouillon → envoyée → reçue (entrée en stock automatique),
  **suggestion automatique de fin de journée** (besoin = max(seuil × 2, ventes sur 7 jours),
  cron quotidien 22:30 + consultable à tout moment dans 📦 Commandes)
- **Vérifié** : 96 tests verts (26 nouveaux), web 9/9 en navigateur réel, terminal 7/7

### 0.9.0 — Durcissement inspiré d'officine-erp (2026-11-04)
- **Produits contrôlés** (stupéfiants/psychotropes) : attribut `controle` + permission
  `gerer_produits_controles` ; la vente est refusée (403) sans habilitation ; règle
  réglementaire : le **caissier ne peut jamais recevoir** cette permission
- **Désactivation de comptes** : 401 uniforme (même message que « inconnu ») + sessions
  révoquées immédiatement ; bouton ⏸/▶ dans 👥 Comptes
- **Audit append-only** : triggers SQLite interdisant UPDATE/DELETE du journal (seul le
  SET NULL automatique de la suppression d'un compte est permis) — infalsifiable même en SQL
- **Secret obligatoire** : en `PHARMACIE_MODE=prod`, refus de démarrer sans
  `PHARMACIE_SECRET` ≥ 32 caractères (tolérance en mode dev)
- **CI GitHub Actions** : pytest automatique à chaque push
- **Profil assistant** (assistant pharmacien) : 4ᵉ rôle, peut dispenser les produits
  contrôlés (préréglage `gerer_produits_controles`) ; case « contrôlé » cochable sur les
  formulaires produits web ET terminal ; migration automatique de la contrainte des rôles
- **Journal filtrable** : filtre par personne et par action dans 🕵️ Audit + bouton
  « tracer » sur chaque compte — traçabilité en un clic
- **Vérifié** : 115 tests verts, assistant vérifié en réel (vente contrôlée 201, caissier bloqué)

---

## Historique

## [0.6.0] — 2026-11-03
### Ajouté
- Interface abstraite `Assistant` + liste blanche de contexte (jamais de prix ni de données personnelles)
- Implémentation Ollama (locale) prête, fournisseur par défaut « aucun » (réponse claire)
- Route `POST /api/assistant/chat` + chat dans le terminal et sur le web
- 5 tests bonus (`tests/test_assistant.py`) : liste blanche, modèle factice, route
- Vérifié : chat terminal par pilotage automatique (7ᵉ étape du vérificateur)

## [0.5.0] — 2026-11-03
### Ajouté
- Interface web tactile mobile-first (HTML/CSS/JS sans framework) : connexion, tableau de bord,
  stock avec recherche, caisse avec panier, chat
- Temps réel : la vue active se rafraîchit toute seule toutes les 10 s (une vente faite au
  terminal apparaît sur le web sans recharger)
- Stock affiché dans la liste des articles du web
- `scripts/verifier_web.py` : vérification dans un vrai navigateur (Firefox headless, 360 px)
### Vérifié
- **8/8 étapes en navigateur réel** (2026-11-04) : connexion, tableau de bord, stock + recherche,
  caisse complète, chat, temps réel (stock mis à jour sans recharger), mise en page 360 px sans
  débordement — via les commandes WebDriver natives (plus fiables que execute/sync en headless)

## [0.4.0] — 2026-11-03
### Ajouté
- Application Textual complète : connexion, accueil, stock, caisse, assistant — cliquable à la souris,
  pilotable au clavier (Échap)
- Client HTTP asynchrone (`client_terminal/api_client.py`) — l'interface ne se fige jamais
- `scripts/verifier_tui.py` : pilotage automatique de l'interface (7 étapes, dont une vente réelle
  et la cohérence avec l'API)
- `scripts/verifier_reactivite.py` : TUI-07 vérifié (réponse 0,4 s pendant un appel réseau de 2 s)
### Corrigé
- Dossier renommé `client-terminal` → `client_terminal` (importable en Python)
- Touche Échap (`escape`) et mise à jour de l'interface depuis les workers asynchrones (Textual 8)
- Boutons poussés hors écran par les champs dans les rangées horizontales (CSS `width: 1fr`)
- Quitter un écran pendant un appel réseau en cours ne produit plus d'erreur (gardes `NoMatches`)

## [0.3.0] — 2026-11-03
### Ajouté
- Validation Pydantic de toutes les entrées (`api/schemas.py`)
- Authentification par jeton et contrôle des rôles sur toutes les routes (`api/dependances.py`)
- Routes : connexion/comptes, médicaments, alertes, réapprovisionnement, ventes, historique, statistiques
- 17 tests d'API (56 tests au total dans la suite) + `scripts/creer_compte.py` (premier compte)
- Scénario réel vérifié en curl : connexion → jeton → ajout (201) → vente → alerte, sans jeton → 401

## [0.2.0] — 2026-11-03
### Ajouté
- `core/config.py` (configuration par variables d'environnement, profil monnaie)
- `core/base_donnees.py` + `core/schema.sql` (SQLite, WAL, clés étrangères, transactions)
- `core/securite.py` (bcrypt, jetons JWT, rôles, journal d'audit)
- `core/stock.py` (CRUD, recherche, alertes, réapprovisionnement)
- `core/ventes.py` (ventes transactionnelles, historique, statistiques)
- 32 tests automatiques (SEC, STO, VEN) + `scripts/demo.py`
- `serveur/main.py` : initialisation automatique de la base au démarrage

## [0.1.0] — 2026-11-03
### Ajouté
- Structure des dossiers (`serveur/`, `client_terminal/`, `tests/`, `scripts/`)
- Environnement virtuel et `requirements.txt`
- `.gitignore`, `.env.example`, `README.md`, configuration pytest
- `serveur/main.py` minimal : route `GET /api/sante` (état du serveur + profil monnaie FCFA) et page d'accueil provisoire
- Dépôt git initialisé

<!-- Modèle pour une version livrée :
## [0.1.0] — 2026-XX-XX
### Ajouté
- ...
### Modifié
- ...
### Corrigé
- ...
-->
