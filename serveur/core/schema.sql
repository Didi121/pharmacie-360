-- Schéma de la base Pharmacie 360.
-- Montants : unités mineures entières (1 FCFA = 1 ; 1 € = 100) — jamais de flottants.
-- Dates : UTC (datetime('now')).

PRAGMA journal_mode=WAL;      -- lectures et écritures simultanées sans blocage
PRAGMA foreign_keys=ON;       -- intégrité des relations

CREATE TABLE IF NOT EXISTS utilisateurs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur   TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT NOT NULL,                 -- jamais le mot de passe en clair
    role              TEXT NOT NULL CHECK (role IN ('pharmacien', 'vendeur', 'caissier', 'assistant')),
    peut_encaisser    INTEGER NOT NULL DEFAULT 1 CHECK (peut_encaisser IN (0, 1)),
    modules           TEXT NOT NULL DEFAULT '',      -- liste explicite de modules (appliquée si modules_explicites = 1)
    modules_explicites INTEGER NOT NULL DEFAULT 0 CHECK (modules_explicites IN (0, 1)),  -- 0 = préréglage du rôle, 1 = liste explicite (vide = aucun module)
    permissions       TEXT NOT NULL DEFAULT '',      -- liste explicite d'opérations autorisées (appliquée si permissions_explicites = 1)
    permissions_explicites INTEGER NOT NULL DEFAULT 0 CHECK (permissions_explicites IN (0, 1)),  -- 0 = préréglage du rôle, 1 = liste explicite (vide = aucune opération)
    actif             INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),  -- compte désactivé = connexion refusée (401 uniforme)
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Sessions révocables côté serveur (chantier C, issue #13) : chaque jeton
-- délivré à la connexion porte un identifiant « jti » et une ligne ici.
-- Le serveur peut ainsi révoquer un jeton volé ou copié : la ligne est marquée
-- (revoquee_le) à la déconnexion, au changement/réinitialisation du mot de
-- passe et à la désactivation du compte. expire_le = fin de vie du jeton ;
-- derniere_activite = dernière requête (l'inactivité est jugée PAR LE SERVEUR).
CREATE TABLE IF NOT EXISTS sessions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id    INTEGER NOT NULL REFERENCES utilisateurs(id) ON DELETE CASCADE,
    jti               TEXT NOT NULL UNIQUE,
    expire_le         TEXT NOT NULL,                 -- UTC (datetime('now') + durée du jeton)
    revoquee_le       TEXT NOT NULL DEFAULT '',      -- UTC, vide = session encore valable
    derniere_activite TEXT NOT NULL DEFAULT (datetime('now')),
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_sessions_utilisateur ON sessions (utilisateur_id);

-- Identité locale de l'officine (SA-01, schéma v2) : une seule ligne (id = 1).
-- id_public est un UUID généré sur place au premier enregistrement ; il ne
-- change JAMAIS. Aucun secret ici (la licence arrive au ticket SA-02).
-- cle_publique_console (SA-09, schéma v7) est épinglée à l'activation : les
-- réponses de la console seront vérifiées avec cette clé.
-- cle_publique_publication_console (SA-14, schéma v9) sert à vérifier les
-- manifestes de mise à jour.
CREATE TABLE IF NOT EXISTS officine (
    id                              INTEGER PRIMARY KEY CHECK (id = 1),
    id_public                       TEXT NOT NULL UNIQUE,
    nom                             TEXT NOT NULL DEFAULT '',
    ville                           TEXT NOT NULL DEFAULT '',
    pays                            TEXT NOT NULL DEFAULT 'Bénin',
    cle_publique_console            TEXT NOT NULL DEFAULT '',
    cle_publique_publication_console TEXT NOT NULL DEFAULT '',
    cree_le                         TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le                      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Licence locale (SA-02, schéma v3) : une seule ligne. La clé en clair n'est
-- JAMAIS stockée : seulement son empreinte SHA-256 et ses 4 derniers
-- caractères pour l'affichage. Aucun prix, aucun appel réseau ici.
CREATE TABLE IF NOT EXISTS licence_locale (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    empreinte   TEXT NOT NULL,
    apercu      TEXT NOT NULL,
    formule     TEXT NOT NULL DEFAULT 'essai' CHECK (formule IN ('essai', 'annuelle')),
    expire_le   TEXT NOT NULL DEFAULT '',
    statut      TEXT NOT NULL DEFAULT 'en_attente'
                CHECK (statut IN ('absente', 'en_attente', 'active', 'expiree', 'suspendue')),
    verifiee_le TEXT NOT NULL DEFAULT '',
    cree_le     TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Instantanés techniques de santé (SA-03, schéma v4) : au plus 48 lignes
-- (environ 12 h à un instantané toutes les 15 minutes). Aucune donnée métier,
-- aucun texte d'exception : seulement des mesures et un code choisi dans une
-- liste fermée. Le plafond est appliqué par serveur/core/sante.py.
CREATE TABLE IF NOT EXISTS instantanes_sante (
    id                         INTEGER PRIMARY KEY AUTOINCREMENT,
    version_application        TEXT NOT NULL,
    version_schema             INTEGER NOT NULL CHECK (version_schema >= 0),
    etat                       TEXT NOT NULL DEFAULT 'ok'
                               CHECK (etat IN ('ok', 'attention', 'erreur')),
    taille_base_octets         INTEGER NOT NULL CHECK (taille_base_octets >= 0),
    espace_disque_libre_octets INTEGER NOT NULL CHECK (espace_disque_libre_octets >= 0),
    file_attente               INTEGER NOT NULL DEFAULT 0 CHECK (file_attente >= 0),
    code_erreur                TEXT NOT NULL DEFAULT ''
                               CHECK (code_erreur IN ('', 'sauvegarde_echouee', 'envoi_refuse')),
    cree_le                    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Trace locale des sauvegardes (SA-04, schéma v5). Le fichier copié reste la
-- référence : on ne stocke que son nom relatif, sa taille, son empreinte
-- SHA-256 et un code d'erreur fermé. Jamais de chemin absolu ni de texte
-- d'exception. Écrite par scripts/sauvegarde.sh après la copie.
CREATE TABLE IF NOT EXISTS evenements_sauvegarde (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fichier       TEXT NOT NULL DEFAULT '',           -- nom relatif, ex. pharmacie-2026-11-11_02-00-00.db
    succes        INTEGER NOT NULL CHECK (succes IN (0, 1)),
    taille_octets INTEGER NOT NULL DEFAULT 0 CHECK (taille_octets >= 0),
    empreinte     TEXT NOT NULL DEFAULT '',           -- SHA-256 hexadécimal, vide si échec
    code_erreur   TEXT NOT NULL DEFAULT ''
                  CHECK (code_erreur IN ('', 'sauvegarde_echouee')),
    cree_le       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- File de remontée hors ligne (SA-05, schéma v6). Les événements techniques
-- (santé, sauvegarde, …) attendent ici l'envoi vers la console. La vente
-- n'écrit jamais dans cette table. `cle_idempotence` est un UUID unique : un
-- même événement réessayé ne crée pas de doublon. `envoye_le` reste vide tant
-- que la console n'a pas accusé réception. Une charge > 64 Ko reste locale avec
-- le code `charge_trop_grosse` et n'est jamais tronquée.
CREATE TABLE IF NOT EXISTS file_remontee (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    cle_idempotence      TEXT NOT NULL UNIQUE,        -- UUID canonique
    type                 TEXT NOT NULL
                         CHECK (type IN ('sante', 'sauvegarde', 'audit',
                                         'licence', 'mise_a_jour', 'maintenance')),
    charge_json          TEXT NOT NULL DEFAULT '{}',  -- JSON compact, jamais de texte d'exception
    cree_le              TEXT NOT NULL DEFAULT (datetime('now')),
    envoye_le            TEXT NOT NULL DEFAULT '',    -- vide tant que la console n'a pas accusé
    tentatives           INTEGER NOT NULL DEFAULT 0 CHECK (tentatives >= 0),
    prochaine_tentative  TEXT NOT NULL DEFAULT '',
    derniere_erreur_code TEXT NOT NULL DEFAULT ''
                         CHECK (derniere_erreur_code IN
                                ('', 'charge_trop_grosse', 'envoi_refuse',
                                 'reseau', 'licence_suspendue'))
);

CREATE INDEX IF NOT EXISTS file_remontee_a_envoyer
    ON file_remontee (envoye_le, prochaine_tentative);

-- Accès maintenance temporaire (SA-16, schéma v10). Le jeton en clair n'est
-- jamais stocké : empreinte SHA-256 seulement. L'auteur (id + nom) est figé.
CREATE TABLE IF NOT EXISTS acces_maintenance (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    auteur_id       INTEGER NOT NULL,
    auteur_nom      TEXT NOT NULL,
    motif           TEXT NOT NULL,
    ouvert_le       TEXT NOT NULL DEFAULT (datetime('now')),
    expire_le       TEXT NOT NULL,
    ferme_le        TEXT NOT NULL DEFAULT '',
    empreinte_jeton TEXT NOT NULL
);

-- Consentements explicites (SA-18, schéma v12). L'auteur est figé à l'accord.
CREATE TABLE IF NOT EXISTS consentements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    categorie   TEXT NOT NULL CHECK (categorie IN ('ventes', 'clients', 'prix')),
    auteur_id   INTEGER NOT NULL,
    auteur_nom  TEXT NOT NULL,
    debut_le    TEXT NOT NULL,
    fin_le      TEXT NOT NULL,
    revoque_le  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS fournisseurs (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nom       TEXT NOT NULL UNIQUE,
    telephone TEXT NOT NULL DEFAULT '',
    email     TEXT NOT NULL DEFAULT '',
    ifu_actif INTEGER NOT NULL DEFAULT 1 CHECK (ifu_actif IN (0, 1)),  -- IFU actif → AIB 1 % sur les marchandises ; désactivé → 5 %
    cree_le   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Catalogue des formes galéniques (suggestions à la création d'une référence).
-- medicaments.forme reste un texte libre ; cette table ne le remplace pas.
CREATE TABLE IF NOT EXISTS formes (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    nom     TEXT NOT NULL UNIQUE,
    cree_le TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS clients (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nom       TEXT NOT NULL,
    telephone TEXT NOT NULL DEFAULT '',
    cree_le   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS medicaments (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT NOT NULL UNIQUE,           -- code CIP ou référence interne
    nom              TEXT NOT NULL,
    dosage           TEXT NOT NULL DEFAULT '',
    forme            TEXT NOT NULL DEFAULT '',       -- comprimé, sirop, gel...
    prix_achat_min   INTEGER NOT NULL DEFAULT 0,     -- unités mineures
    prix_vente_min   INTEGER NOT NULL DEFAULT 0,     -- unités mineures
    stock            INTEGER NOT NULL DEFAULT 0,
    seuil_alerte     INTEGER NOT NULL DEFAULT 5,     -- alerte si stock <= seuil
    fournisseur_id   INTEGER REFERENCES fournisseurs(id),
    numero_lot       TEXT NOT NULL DEFAULT '',       -- n° de lot (traçabilité)
    date_peremption  TEXT NOT NULL DEFAULT '',       -- AAAA-MM-JJ (vide = inconnue)
    liste            TEXT NOT NULL DEFAULT '' CHECK (liste IN ('', '1', '2', 'stupéfiants')),  -- classification réglementaire (Bénin) : liste 1 = sur ordonnance, liste 2 = libre, stupéfiants = registre obligatoire
    tva_taux         INTEGER NOT NULL DEFAULT -1 CHECK (tva_taux >= -1 AND tva_taux <= 100),  -- TVA du produit en % (-1 = exonéré ; seul un taux explicite 1..100 est taxé)
    dci              TEXT NOT NULL DEFAULT '',       -- substances actives (recherche par DCI : « amoxi », « para »…)
    cree_le          TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_medicaments_code ON medicaments (code);
CREATE INDEX IF NOT EXISTS idx_medicaments_nom ON medicaments (nom COLLATE NOCASE);

-- FTS5 (medicaments_fts) : posé après les migrations (v11), pas ici — évite de
-- verrouiller l'index pendant les reconstructions de table medicaments.

CREATE TABLE IF NOT EXISTS ventes (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id     INTEGER NOT NULL REFERENCES utilisateurs(id),
    client_id          INTEGER REFERENCES clients(id),
    total_min          INTEGER NOT NULL DEFAULT 0,   -- unités mineures
    mode_paiement      TEXT NOT NULL DEFAULT 'especes' CHECK (mode_paiement IN ('especes', 'momo', 'carte')),
    reference_paiement TEXT NOT NULL DEFAULT '',     -- référence de transaction (ex. MoMo)
    statut             TEXT NOT NULL DEFAULT 'validee' CHECK (statut IN ('validee', 'annulee')),
    cree_le            TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS lignes_vente (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    vente_id          INTEGER NOT NULL REFERENCES ventes(id) ON DELETE CASCADE,
    medicament_id     INTEGER NOT NULL REFERENCES medicaments(id),
    quantite          INTEGER NOT NULL CHECK (quantite > 0),
    prix_unitaire_min INTEGER NOT NULL,               -- prix de vente TTC, unités mineures
    prix_achat_min    INTEGER NOT NULL DEFAULT 0,     -- prix d'achat FIGÉ à la vente (marge exacte)
    tva_taux          INTEGER NOT NULL DEFAULT -1     -- taux de TVA du produit FIGÉ à la vente (-1 = exonéré ; seul un taux explicite est taxé)
);

-- Commandes fournisseurs : préparation, envoi, réception (entrée en stock).
CREATE TABLE IF NOT EXISTS commandes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    fournisseur_id  INTEGER NOT NULL REFERENCES fournisseurs(id),
    statut          TEXT NOT NULL DEFAULT 'brouillon'
                    CHECK (statut IN ('brouillon', 'envoyee', 'recue')),
    cree_le         TEXT NOT NULL DEFAULT (datetime('now')),
    envoye_le       TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lignes_commande (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    commande_id    INTEGER NOT NULL REFERENCES commandes(id) ON DELETE CASCADE,
    medicament_id  INTEGER NOT NULL REFERENCES medicaments(id),
    quantite       INTEGER NOT NULL CHECK (quantite > 0)
);

-- Factures internes : chaque vente validée reçoit un numéro unique et
-- séquentiel par année (compteur local F-AAAA-NNNNNNNNN — pas de MECeF :
-- ni IFU, ni NIM, ni SECeF, ni QR tant que l'API DGI n'est pas branchée).
CREATE TABLE IF NOT EXISTS factures (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    vente_id INTEGER NOT NULL UNIQUE REFERENCES ventes(id),
    numero   TEXT NOT NULL UNIQUE,
    cree_le  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Avoirs (notes de crédit) : créés à l'annulation d'une vente, liés à la
-- facture annulée. Numéro A-AAAA-NNNNNNNNN, séquence distincte de celle des
-- factures (le numéro de la facture n'est jamais réutilisé). Une facture ne
-- peut avoir qu'un seul avoir (une vente ne s'annule qu'une fois).
CREATE TABLE IF NOT EXISTS avoirs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    facture_id INTEGER NOT NULL UNIQUE REFERENCES factures(id),
    numero     TEXT NOT NULL UNIQUE,
    cree_le    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Compteurs internes (séquence de facturation par année).
CREATE TABLE IF NOT EXISTS compteurs (
    cle    TEXT PRIMARY KEY,
    valeur INTEGER NOT NULL DEFAULT 0
);

-- Factures fournisseurs (chantier K, issue #33) : chaque entrée en stock ou
-- réception de commande enregistre, DANS LA MÊME transaction que le stock et
-- les prix, les montants fiscaux de la facture fournisseur : HT, TVA, AIB
-- (acompte sur impôt) et TTC. Montants entiers FCFA, jamais de flottants.
-- Le « net à payer » au fournisseur se lit TTC − AIB (l'AIB est retenu à la
-- source par l'acheteur et reversé à l'administration).
-- Comme le registre officiel : fournisseur_id et medicament_id sont de simples
-- entiers SANS clé étrangère — supprimer une fiche fournisseur ou un produit
-- ne change jamais une facture déjà enregistrée (le journal garde les noms).
CREATE TABLE IF NOT EXISTS factures_fournisseurs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    commande_id     INTEGER,                 -- la commande réceptionnée ; NULL pour une entrée directe
    fournisseur_id  INTEGER,
    utilisateur_id  INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    montant_ht_min  INTEGER NOT NULL DEFAULT 0,
    tva_min         INTEGER NOT NULL DEFAULT 0,
    aib_min         INTEGER NOT NULL DEFAULT 0,
    ttc_min         INTEGER NOT NULL DEFAULT 0,
    cree_le         TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS lignes_facture_fournisseur (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    facture_id      INTEGER NOT NULL REFERENCES factures_fournisseurs(id) ON DELETE CASCADE,
    medicament_id   INTEGER NOT NULL,
    quantite        INTEGER NOT NULL CHECK (quantite > 0),
    prix_achat_min  INTEGER NOT NULL DEFAULT 0,  -- le prix d'achat appliqué à la ligne
    montant_ht_min  INTEGER NOT NULL DEFAULT 0,
    tva_min         INTEGER NOT NULL DEFAULT 0,
    aib_min         INTEGER NOT NULL DEFAULT 0,
    ttc_min         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_lignes_facture_fournisseur
    ON lignes_facture_fournisseur (facture_id);

-- Lots de réception : le stock affiché d'un article est la SOMME des
-- quantités de ses lots. medicaments.stock n'est plus la référence.
CREATE TABLE IF NOT EXISTS lots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    medicament_id    INTEGER NOT NULL REFERENCES medicaments(id),
    numero_lot       TEXT NOT NULL,
    date_peremption  TEXT NOT NULL DEFAULT '',
    quantite         INTEGER NOT NULL DEFAULT 0 CHECK (quantite >= 0),
    prix_achat_min   INTEGER NOT NULL DEFAULT 0,
    cree_le          TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_lots_medicament ON lots (medicament_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lots_unique
    ON lots (medicament_id, numero_lot, date_peremption);

-- Inventaires : le comptage est saisi en BROUILLON (aucun effet sur le
-- stock), puis une validation explicite applique les quantités comptées
-- ligne par ligne et trace chaque écart dans le journal (avant/apres).
CREATE TABLE IF NOT EXISTS inventaires (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    statut         TEXT NOT NULL DEFAULT 'brouillon'
                   CHECK (statut IN ('brouillon', 'valide')),
    cree_le        TEXT NOT NULL DEFAULT (datetime('now')),
    valide_le      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS lignes_inventaire (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    inventaire_id  INTEGER NOT NULL REFERENCES inventaires(id) ON DELETE CASCADE,
    medicament_id  INTEGER NOT NULL REFERENCES medicaments(id),
    stock_reel     INTEGER NOT NULL CHECK (stock_reel >= 0)
);

CREATE TABLE IF NOT EXISTS journal (                 -- piste d'audit
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id   INTEGER,                          -- identifiant FIGÉ de l'auteur (NULL = action du système)
    utilisateur_nom  TEXT NOT NULL DEFAULT '',         -- nom FIGÉ de l'auteur au moment de l'écriture
    action           TEXT NOT NULL,
    details          TEXT NOT NULL DEFAULT '',
    avant            INTEGER,                          -- ancienne quantité de stock (NULL si non pertinent)
    apres            INTEGER,                          -- nouvelle quantité de stock (NULL si non pertinent)
    remonte_le       TEXT NOT NULL DEFAULT '',         -- horodatage UTC quand la ligne a été remontée à la console
    cree_le          TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Aucune clé étrangère sur utilisateur_id : supprimer un compte ne change
-- JAMAIS la ligne d'audit (l'identifiant et le nom restent figés tels qu'ils
-- ont été écrits). Les triggers append-only sont créés dans
-- base_donnees.py APRÈS les migrations (la migration reconstruit cette table
-- pour les bases existantes, ce qui détruirait des triggers posés trop tôt).

-- Registre officiel des produits contrôlés (chantier F, issue #16) : chaque
-- dispensation d'un produit liste = 'stupéfiants' écrit une ligne ici, dans la
-- MÊME transaction que la vente. La ligne recopie, pour toujours, la grille
-- saisie au comptoir (prescripteur, ordonnance, malade…) et les données du
-- produit et du lot TELLES QU'ELLES ÉTAIENT au moment de la vente.
--
-- Append-only : aucune route ne modifie ni n'efface une ligne, et les triggers
-- ci-dessous l'interdisent même en SQL direct (tout UPDATE, y compris mettre
-- une colonne à NULL, et tout DELETE). Les colonnes medicament_id, lot_id,
-- auteur_id, vente_id sont de simples entiers SANS clé étrangère : supprimer
-- un compte, un produit, un lot ou une vente ne change jamais la ligne
-- (les valeurs importantes sont recopiées en texte : specialite, dci, forme,
-- dosage, liste, numero_lot, date_peremption, auteur_nom…).
--
-- Annuler une vente n'efface rien : une seconde ligne est AJOUTÉE, liée à la
-- première (retour_de_id), avec la quantité rendue. La première reste intacte.
CREATE TABLE IF NOT EXISTS registre_controles (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    numero_registre       INTEGER NOT NULL UNIQUE,      -- séquentiel, jamais réutilisé (compteur incrémenté DANS la transaction)
    vente_id              INTEGER NOT NULL,             -- vente d'origine (sans FK)
    retour_de_id          INTEGER NOT NULL DEFAULT 0,   -- 0 = dispensation ; sinon identifiant de la ligne de dispensation
    -- Grille officielle saisie au comptoir avant la validation (jamais vide).
    date_prescription     TEXT NOT NULL,                -- AAAA-MM-JJ
    numero_ordonnance     TEXT NOT NULL,
    prescripteur_nom      TEXT NOT NULL,
    prescripteur_numero   TEXT NOT NULL,                -- numéro d'inscription à l'Ordre
    prescripteur_contact  TEXT NOT NULL,
    prescripteur_qualite  TEXT NOT NULL,
    formation_sanitaire   TEXT NOT NULL,
    patient               TEXT NOT NULL,                -- malade, personne mandatée ou détenteur de l'animal (une seule zone)
    -- Recopies du serveur, figées à jamais (plus jamais relues dans le catalogue).
    date_dispensation     TEXT NOT NULL,                -- date de la vente (retour : date de l'annulation)
    medicament_id         INTEGER NOT NULL,
    specialite            TEXT NOT NULL,                -- nom du produit au moment de la vente
    dci                   TEXT NOT NULL,
    forme                 TEXT NOT NULL,                -- forme galénique
    dosage                TEXT NOT NULL,
    liste                 TEXT NOT NULL CHECK (liste IN ('1', '2', 'stupéfiants')),
    quantite              INTEGER NOT NULL CHECK (quantite > 0),
    prix_unitaire_min     INTEGER NOT NULL CHECK (prix_unitaire_min >= 0),  -- entier FCFA
    lot_id                INTEGER NOT NULL,
    numero_lot            TEXT NOT NULL,
    date_peremption       TEXT NOT NULL,
    auteur_id             INTEGER NOT NULL,             -- identifiant du compte, recopié
    auteur_nom            TEXT NOT NULL,                -- nom du compte, recopié en texte
    cree_le               TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_registre_vente ON registre_controles (vente_id);

-- Append-only : tout UPDATE est interdit, y compris mettre une colonne à NULL
-- (pas de clause WHEN : contrairement au journal, aucune exception — aucune
-- colonne de ce registre n'est rattachée par clé étrangère ON DELETE SET NULL).
DROP TRIGGER IF EXISTS registre_append_only_update;
CREATE TRIGGER registre_append_only_update
BEFORE UPDATE ON registre_controles
BEGIN
    SELECT RAISE(ABORT, 'registre : append-only (UPDATE interdit)');
END;

DROP TRIGGER IF EXISTS registre_append_only_delete;
CREATE TRIGGER registre_append_only_delete
BEFORE DELETE ON registre_controles
BEGIN
    SELECT RAISE(ABORT, 'registre : append-only (DELETE interdit)');
END;
