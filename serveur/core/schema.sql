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

CREATE TABLE IF NOT EXISTS fournisseurs (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nom       TEXT NOT NULL UNIQUE,
    telephone TEXT NOT NULL DEFAULT '',
    email     TEXT NOT NULL DEFAULT '',
    cree_le   TEXT NOT NULL DEFAULT (datetime('now'))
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
    controle         INTEGER NOT NULL DEFAULT 0 CHECK (controle IN (0, 1)),  -- stupéfiant/psychotrope : vente réservée aux comptes habilités
    tva_taux         INTEGER NOT NULL DEFAULT 0 CHECK (tva_taux >= -1 AND tva_taux <= 100),  -- TVA du produit en % (-1 = exonéré, 0 = taux global)
    dci              TEXT NOT NULL DEFAULT '',       -- substances actives (recherche par DCI : « amoxi », « para »…)
    cree_le          TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le       TEXT NOT NULL DEFAULT (datetime('now'))
);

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
    tva_taux          INTEGER NOT NULL DEFAULT 0      -- taux de TVA du produit FIGÉ à la vente (0 = global)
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
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    utilisateur_id INTEGER REFERENCES utilisateurs(id) ON DELETE SET NULL,
    action         TEXT NOT NULL,
    details        TEXT NOT NULL DEFAULT '',
    avant          INTEGER,                            -- ancienne quantité de stock (NULL si non pertinent)
    apres          INTEGER,                            -- nouvelle quantité de stock (NULL si non pertinent)
    cree_le        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Append-only : l'audit ne peut être ni modifié ni effacé (même en SQL direct).
-- Seule exception : le SET NULL automatique de utilisateur_id (suppression d'un
-- compte, intégrité référentielle) — tout le reste est infalsifiable, y compris
-- les valeurs avant/apres. « IS NOT » compare NULL comme une valeur : passer
-- une colonne de NULL à un nombre (ou l'inverse) est bien intercepté.
DROP TRIGGER IF EXISTS journal_append_only_update;
CREATE TRIGGER journal_append_only_update
BEFORE UPDATE ON journal
WHEN OLD.id != NEW.id
  OR OLD.action != NEW.action
  OR OLD.details != NEW.details
  OR OLD.cree_le != NEW.cree_le
  OR OLD.avant IS NOT NEW.avant
  OR OLD.apres IS NOT NEW.apres
  OR (NEW.utilisateur_id IS NOT NULL AND OLD.utilisateur_id != NEW.utilisateur_id)
BEGIN
    SELECT RAISE(ABORT, 'journal : append-only (UPDATE interdit)');
END;

DROP TRIGGER IF EXISTS journal_append_only_delete;
CREATE TRIGGER journal_append_only_delete
BEFORE DELETE ON journal
BEGIN
    SELECT RAISE(ABORT, 'journal : append-only (DELETE interdit)');
END;
