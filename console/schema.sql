-- Console Super admin — schéma v4 (SA-06, SA-07, SA-08, SA-09).
--
-- Une base neuve, séparée de celle de la pharmacie. Aucune table « au cas où » :
-- opérateurs, officines, licences, journal et nonces. Pas de ventes, de clients,
-- de prix ni de registre des stupéfiants.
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
