-- Schéma de la base Pharmacie 360 (5 tables).
-- Montants : unités mineures entières (1 FCFA = 1 ; 1 € = 100) — jamais de flottants.
-- Dates : UTC (datetime('now')).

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
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    code           TEXT NOT NULL UNIQUE,             -- code CIP ou référence interne
    nom            TEXT NOT NULL,
    dosage         TEXT NOT NULL DEFAULT '',
    forme          TEXT NOT NULL DEFAULT '',         -- comprimé, sirop, gel...
    prix_achat_min INTEGER NOT NULL DEFAULT 0,       -- unités mineures
    prix_vente_min INTEGER NOT NULL DEFAULT 0,       -- unités mineures
    stock          INTEGER NOT NULL DEFAULT 0,
    seuil_alerte   INTEGER NOT NULL DEFAULT 5,       -- alerte si stock <= seuil
    cree_le        TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ventes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs(id),
    total_min      INTEGER NOT NULL DEFAULT 0,       -- unités mineures
    cree_le        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS lignes_vente (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    vente_id          INTEGER NOT NULL REFERENCES ventes(id) ON DELETE CASCADE,
    medicament_id     INTEGER NOT NULL REFERENCES medicaments(id),
    quantite          INTEGER NOT NULL CHECK (quantite > 0),
    prix_unitaire_min INTEGER NOT NULL               -- unités mineures
);

CREATE TABLE IF NOT EXISTS journal (                 -- piste d'audit
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER REFERENCES utilisateurs(id),
    action         TEXT NOT NULL,
    details        TEXT NOT NULL DEFAULT '',
    cree_le        TEXT NOT NULL DEFAULT (datetime('now'))
);
