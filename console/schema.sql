-- Console Super admin — schéma v1 (SA-06).
--
-- Une base neuve, séparée de celle de la pharmacie. Aucune table « au cas où » :
-- ce ticket ne livre que les opérateurs. Les officines, licences, remontées et
-- journaux viendront avec les tickets suivants.
CREATE TABLE IF NOT EXISTS operateurs (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur   TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT NOT NULL,           -- bcrypt, jamais le mot de passe
    actif             INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);
