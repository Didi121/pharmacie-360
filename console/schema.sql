-- Console Super admin — schéma v10 (SA-18 consentements).
--
-- Une base neuve, séparée de celle de la pharmacie. Aucune table « au cas où » :
-- opérateurs, officines, licences, journal, nonces, remontées et copies du
-- journal d'audit. Pas de ventes, de clients, de prix ni de registre des
-- stupéfiants.
CREATE TABLE IF NOT EXISTS operateurs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur   TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT NOT NULL,           -- bcrypt, jamais le mot de passe
    actif             INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS officines (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    id_public    TEXT NOT NULL UNIQUE,          -- UUID choisi par l'officine
    nom          TEXT NOT NULL,
    ville        TEXT NOT NULL DEFAULT '',     -- renseignée à l'activation
    cle_publique TEXT NOT NULL DEFAULT '',     -- base64 Ed25519, vide avant activation
    cree_le      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS licences (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id   INTEGER NOT NULL REFERENCES officines(id),
    cle_empreinte TEXT NOT NULL UNIQUE,        -- SHA-256, jamais la clé en clair
    cle_apercu    TEXT NOT NULL,               -- 4 derniers caractères affichés
    formule       TEXT NOT NULL CHECK (formule IN ('essai', 'annuelle')),
    statut        TEXT NOT NULL DEFAULT 'active'
                  CHECK (statut IN ('active', 'suspendue', 'expiree')),
    expire_le     TEXT NOT NULL,               -- date ISO AAAA-MM-JJ
    cree_le       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS licences_officine
    ON licences (officine_id);

-- Nonces déjà vus, par officine. La clé primaire composite rend le rejeu
-- impossible même si deux requêtes arrivent en même temps. `vu_le` est un
-- horodatage Unix (secondes) ; les lignes de plus de 24 h sont purgées.
CREATE TABLE IF NOT EXISTS nonces (
    officine_id INTEGER NOT NULL REFERENCES officines(id),
    nonce       TEXT NOT NULL,
    vu_le       INTEGER NOT NULL,
    PRIMARY KEY (officine_id, nonce)
);

CREATE INDEX IF NOT EXISTS nonces_vu_le ON nonces (vu_le);

-- Journal des gestes du Super admin. Le nom de l'opérateur est copié dans la
-- ligne : la suppression d'un compte ne réécrit pas l'historique.
CREATE TABLE IF NOT EXISTS journal_console (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    operateur TEXT NOT NULL,
    action    TEXT NOT NULL,
    cible     TEXT,
    details   TEXT,
    cree_le   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TRIGGER IF NOT EXISTS journal_console_append_only_update
BEFORE UPDATE ON journal_console
BEGIN
    SELECT RAISE(ABORT, 'journal_console est append-only');
END;

CREATE TRIGGER IF NOT EXISTS journal_console_append_only_delete
BEFORE DELETE ON journal_console
BEGIN
    SELECT RAISE(ABORT, 'journal_console est append-only');
END;

-- Remontées signées reçues d'une officine. La contrainte UNIQUE garantit qu'une
-- même clé d'idempotence pour une même officine ne produit qu'une seule ligne
-- console, même si l'officine renvoie la requête plusieurs fois.
CREATE TABLE IF NOT EXISTS remontees (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id    INTEGER NOT NULL REFERENCES officines(id),
    cle_idempotence TEXT NOT NULL,
    type           TEXT NOT NULL
                   CHECK (type IN ('sante', 'sauvegarde', 'audit',
                                   'licence', 'mise_a_jour', 'maintenance',
                                   'consentement')),
    charge_json    TEXT NOT NULL,
    empreinte_corps TEXT NOT NULL,                -- SHA-256 du corps brut reçu
    recu_le        TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (officine_id, cle_idempotence)
);

CREATE INDEX IF NOT EXISTS remontees_officine
    ON remontees (officine_id, type);

-- Copies filtrées du journal d'audit des officines (SA-11). Seules les actions
-- de la liste blanche du plan §8.1 y figurent. La contrainte UNIQUE garantit
-- qu'une même ligne de journal local ne produit qu'une seule copie console.
CREATE TABLE IF NOT EXISTS copies_journal (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id INTEGER NOT NULL REFERENCES officines(id),
    journal_id  INTEGER NOT NULL,        -- identifiant local dans la base officine
    auteur      TEXT NOT NULL DEFAULT '',
    action      TEXT NOT NULL,
    details     TEXT NOT NULL DEFAULT '',
    recu_le     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (officine_id, journal_id)
);

CREATE INDEX IF NOT EXISTS copies_journal_officine
    ON copies_journal (officine_id, recu_le);

-- Session maintenance active par officine (jeton chiffré, effacé à la fermeture).
CREATE TABLE IF NOT EXISTS acces_maintenance (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id        INTEGER NOT NULL REFERENCES officines(id),
    acces_officine_id  INTEGER NOT NULL,
    motif              TEXT NOT NULL,
    expire_le          TEXT NOT NULL,
    empreinte_jeton    TEXT NOT NULL,
    jeton_chiffre      TEXT NOT NULL DEFAULT '',
    ouvert_le          TEXT NOT NULL DEFAULT (datetime('now')),
    ferme_le           TEXT NOT NULL DEFAULT '',
    UNIQUE (officine_id, acces_officine_id)
);

CREATE INDEX IF NOT EXISTS acces_maintenance_actif
    ON acces_maintenance (officine_id, ferme_le);

-- Consentements accordés par le pharmacien (miroir SA-18).
CREATE TABLE IF NOT EXISTS consentements (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id              INTEGER NOT NULL REFERENCES officines(id),
    consentement_officine_id INTEGER NOT NULL,
    categorie                TEXT NOT NULL
                             CHECK (categorie IN ('ventes', 'clients', 'prix')),
    auteur_nom               TEXT NOT NULL,
    debut_le                 TEXT NOT NULL,
    fin_le                   TEXT NOT NULL,
    revoque_le               TEXT NOT NULL DEFAULT '',
    UNIQUE (officine_id, consentement_officine_id)
);

CREATE INDEX IF NOT EXISTS consentements_officine
    ON consentements (officine_id, categorie, revoque_le);

-- Paquets de mise à jour signés (SA-13). La clé de signature du manifeste est
-- distincte de la clé de session des opérateurs. Un paquet retiré a
-- `retire_le` renseigné : les officines ne peuvent plus le télécharger.
CREATE TABLE IF NOT EXISTS paquets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    version             TEXT NOT NULL UNIQUE,           -- contenu de VERSION au moment de la publication
    version_schema_cible INTEGER NOT NULL,              -- user_version attendue après migrations
    empreinte_archive   TEXT NOT NULL,                  -- SHA-256 hex de l'archive .tar.gz
    signature_manifeste TEXT NOT NULL,                  -- signature Ed25519 base64 du manifeste JSON
    notes               TEXT NOT NULL DEFAULT '',
    date_publication    TEXT NOT NULL DEFAULT (datetime('now')),
    retire_le           TEXT NOT NULL DEFAULT ''        -- vide = paquet disponible
);

CREATE INDEX IF NOT EXISTS paquets_version
    ON paquets (version, retire_le);

-- Compte-rendus techniques d'installation reçus des officines (SA-15).
-- La clé d'idempotence est celle de la file locale : un rejeu réseau ne crée
-- jamais un second déploiement.
CREATE TABLE IF NOT EXISTS deploiements (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    officine_id      INTEGER NOT NULL REFERENCES officines(id),
    cle_idempotence  TEXT NOT NULL,
    version          TEXT NOT NULL,
    statut           TEXT NOT NULL
                     CHECK (statut IN (
                         'propose', 'telecharge', 'reussi',
                         'echec', 'retour_arriere'
                     )),
    code             TEXT NOT NULL DEFAULT '',
    recu_le          TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (officine_id, cle_idempotence)
);

CREATE INDEX IF NOT EXISTS deploiements_officine
    ON deploiements (officine_id, recu_le DESC, id DESC);
