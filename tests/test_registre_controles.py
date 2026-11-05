"""Tests du chantier F (issue #16) : registre des stupéfiants, append-only.

- Une vente de stupéfiant sans un seul champ de la grille officielle est
  refusée (message en français) et le stock ne bouge pas.
- Une vente complète écrit une ligne avec toutes les recopies (spécialité,
  DCI, forme, dosage, liste, quantité, prix entier, lot, auteur, date).
- UPDATE et DELETE sur la table échouent, même en SQL direct.
- Renommer le produit après la vente laisse la ligne identique ; supprimer le
  compte auteur (ou le lot) laisse les recopies intactes.
- Annuler la vente AJOUTE une seconde ligne liée à la première (quantité
  rendue) et ne modifie pas la première.
- Deux ventes ne reçoivent pas le même numéro de registre.
"""
import sqlite3

import pytest

from serveur.core import base_donnees, registre, securite, stock, ventes


# --- Équipement -------------------------------------------------------------

def _grille(**remplacements) -> dict:
    """Une grille officielle complète, avec des champs surchargés à la demande."""
    grille = {
        "date_prescription": "2026-10-28",
        "numero_ordonnance": "ORD-2026-0187",
        "prescripteur_nom": "Dr Akakpo",
        "prescripteur_numero": "0587-B",
        "prescripteur_contact": "+229 97 00 11 22",
        "prescripteur_qualite": "Médecin généraliste",
        "formation_sanitaire": "CNHU-HKM de Cotonou",
        "patient": "Mme Soglo — +229 96 00 33 44",
    }
    grille.update(remplacements)
    return grille


@pytest.fixture
def tramadol(conn, pharmacien) -> int:
    """Un stupéfiant de démonstration (liste stupéfiants), stock via un lot daté."""
    return stock.ajouter_medicament(
        conn,
        code="CIP-TRAM",
        nom="Tramadol 50 mg",
        dosage="50 mg",
        forme="gélule",
        prix_achat_min=250,
        prix_vente_min=500,
        stock=0,
        seuil_alerte=5,
        liste="stupéfiants",
        utilisateur_id=pharmacien,
    )


def _approvisionner(conn, pharmacien, medicament_id, quantite, lot="LOT-F", peremption="2028-06-01"):
    stock.reapprovisionner(
        conn, medicament_id, quantite, numero_lot=lot,
        date_peremption=peremption, utilisateur_id=pharmacien,
    )


def _vendre(conn, pharmacien, medicament_id, quantite=2, **grille):
    return ventes.enregistrer_vente(
        conn,
        [{"medicament_id": medicament_id, "quantite": quantite,
          "ordonnance": _grille(**grille)}],
        pharmacien,
        autorise_controles=True,
    )


# --- Grille obligatoire : refus champ par champ, stock intact -----------------

@pytest.mark.parametrize("champ", [champ for champ, _ in registre.CHAMPS_ORDONNANCE])
def test_vente_stupefiant_sans_un_champ_refusee_et_stock_intact(
    conn, pharmacien, tramadol, champ
):
    """Sans un seul des champs de la grille : refus, message français, stock inchangé."""
    _approvisionner(conn, pharmacien, tramadol, 10)
    with pytest.raises(ventes.ErreurVente, match="stupéfiant"):
        _vendre(conn, pharmacien, tramadol, **{champ: ""})
    # Rien n'a été écrit : stock intact, aucune vente, aucune ligne de registre.
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 10
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM registre_controles"
    ).fetchone()["n"] == 0


def test_vente_stupefiant_sans_ordonnance_refusee(conn, pharmacien, tramadol):
    """Une ligne de stupéfiant sans aucune grille est refusée (message français)."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    with pytest.raises(ventes.ErreurVente, match="grille officielle"):
        ventes.enregistrer_vente(
            conn, [{"medicament_id": tramadol, "quantite": 1}],
            pharmacien, autorise_controles=True,
        )
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 5


def test_vente_stupefiant_date_invalide_refusee(conn, pharmacien, tramadol):
    """La date de prescription doit être AAAA-MM-JJ."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    with pytest.raises(ventes.ErreurVente, match="AAAA-MM-JJ"):
        _vendre(conn, pharmacien, tramadol, date_prescription="28/10/2026")
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 5


def test_vente_stupefiant_sans_permission_refusee(conn, pharmacien, tramadol):
    """Même avec une grille complète, un compte non habilité ne dispense pas."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    with pytest.raises(ventes.ErreurControle, match="comptes habilités"):
        ventes.enregistrer_vente(
            conn,
            [{"medicament_id": tramadol, "quantite": 1, "ordonnance": _grille()}],
            pharmacien,
            autorise_controles=False,
        )
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 5


def test_vente_liste_1_ou_2_sans_grille_passe_sans_registre(conn, pharmacien):
    """Liste 1 et liste 2 ne sont PAS des stupéfiants : ni grille ni registre."""
    for code, liste in (("CIP-L1", "1"), ("CIP-L2", "2")):
        identifiant = stock.ajouter_medicament(
            conn, code=code, nom=f"Produit {liste}", prix_vente_min=200,
            stock=5, liste=liste, utilisateur_id=pharmacien,
        )
        ventes.enregistrer_vente(
            conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
        )
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM registre_controles"
    ).fetchone()["n"] == 0


# --- Vente complète : toutes les recopies ------------------------------------

def test_vente_complete_ecrit_une_ligne_complete(conn, pharmacien, tramadol):
    """La ligne de registre recopie tout : produit, lot, auteur, prix entier, date."""
    _approvisionner(conn, pharmacien, tramadol, 10, lot="LOT-T1", peremption="2028-09-15")
    vente = _vendre(conn, pharmacien, tramadol, quantite=3)
    ligne = conn.execute("SELECT * FROM registre_controles").fetchone()
    assert ligne is not None
    assert ligne["numero_registre"] == 1
    assert ligne["vente_id"] == vente["id"]
    assert ligne["retour_de_id"] == 0
    # La grille saisie au comptoir, telle quelle.
    grille = _grille()
    for champ, _ in registre.CHAMPS_ORDONNANCE:
        assert ligne[champ] == grille[champ]
    # Les recopies du produit, figées.
    assert ligne["specialite"] == "Tramadol 50 mg"
    assert ligne["dci"] == ""
    assert ligne["forme"] == "gélule"
    assert ligne["dosage"] == "50 mg"
    assert ligne["liste"] == "stupéfiants"
    assert ligne["quantite"] == 3
    assert ligne["prix_unitaire_min"] == 500   # entier FCFA
    # Le lot réellement sorti (identité complète).
    lot = conn.execute(
        "SELECT id, numero_lot, date_peremption FROM lots WHERE numero_lot = 'LOT-T1'"
    ).fetchone()
    assert ligne["lot_id"] == lot["id"]
    assert ligne["numero_lot"] == "LOT-T1"
    assert ligne["date_peremption"] == "2028-09-15"
    # L'auteur : identifiant ET nom recopiés en texte.
    assert ligne["auteur_id"] == pharmacien
    assert ligne["auteur_nom"] == "dr.test"
    # La date de dispensation est bien la date de la vente.
    assert ligne["date_dispensation"] == vente["cree_le"]
    # Le stock a bougé normalement.
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 7


def test_vente_non_stupefiant_n_ecrit_aucune_ligne(conn, pharmacien, paracetamol):
    """Un produit ordinaire ne touche pas au registre."""
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM registre_controles"
    ).fetchone()["n"] == 0


def test_vente_stupefiant_sur_deux_lots_ecrit_deux_lignes(conn, pharmacien, tramadol):
    """Chaque lot sorti a sa ligne (identité du lot recopiée par ligne)."""
    _approvisionner(conn, pharmacien, tramadol, 2, lot="LOT-A", peremption="2028-01-01")
    _approvisionner(conn, pharmacien, tramadol, 2, lot="LOT-B", peremption="2028-06-01")
    _vendre(conn, pharmacien, tramadol, quantite=3)
    lignes = conn.execute(
        "SELECT numero_lot, quantite FROM registre_controles ORDER BY id"
    ).fetchall()
    # FEFO : LOT-A (périme en premier) sert 2, LOT-B sert 1.
    assert [(l["numero_lot"], l["quantite"]) for l in lignes] == [("LOT-A", 2), ("LOT-B", 1)]
    assert [l["numero_registre"] for l in conn.execute(
        "SELECT numero_registre FROM registre_controles ORDER BY id"
    ).fetchall()] == [1, 2]


# --- Append-only : ni modification ni effacement, même en SQL ------------------

def test_update_et_delete_interdits_sur_le_registre(conn, pharmacien, tramadol):
    """Tout UPDATE (y compris vers NULL) et tout DELETE échouent."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    _vendre(conn, pharmacien, tramadol, quantite=2)
    ligne = conn.execute("SELECT id FROM registre_controles").fetchone()
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(
            "UPDATE registre_controles SET quantite = 99 WHERE id = ?", (ligne["id"],)
        )
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute(
            "UPDATE registre_controles SET patient = NULL WHERE id = ?", (ligne["id"],)
        )
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM registre_controles WHERE id = ?", (ligne["id"],))
    # La ligne est intacte.
    ligne = conn.execute("SELECT * FROM registre_controles").fetchone()
    assert ligne["quantite"] == 2


# --- Les recopies survivent aux changements du catalogue ------------------------

def test_renommage_produit_apres_vente_laisse_la_ligne_identique(conn, pharmacien, tramadol):
    """Modifier nom, DCI, forme, dosage, liste ou prix ne change pas la ligne écrite."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    _vendre(conn, pharmacien, tramadol, quantite=2)
    avant = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    stock.modifier_medicament(
        conn, tramadol, utilisateur_id=pharmacien,
        nom="Tramadol renommé", dci="chlorhydrate de tramadol",
        forme="sirop", dosage="100 mg", liste="2", prix_vente_min=999,
    )
    apres = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    assert apres == avant


def test_suppression_compte_auteur_conserve_le_nom_recopie(conn, pharmacien, tramadol):
    """Supprimer le compte de l'auteur ne change pas la ligne (pas de FK, texte recopié).

    Dans l'application, un compte se désactive (jamais de suppression) ; ici on
    pousse la suppression au maximum de ce que la base permet : on efface les
    lignes de vente, la vente, le lot, le produit et enfin le compte auteur —
    la ligne du registre reste IDENTIQUE (aucune clé étrangère vers elle ne
    cascade ni ne met à NULL : elle porte ses recopies en texte).
    """
    _approvisionner(conn, pharmacien, tramadol, 5)
    _vendre(conn, pharmacien, tramadol, quantite=1)
    ligne = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    vente_id = ligne["vente_id"]
    conn.execute("DELETE FROM lignes_vente WHERE vente_id = ?", (vente_id,))
    conn.execute("DELETE FROM avoirs WHERE facture_id IN "
                 "(SELECT id FROM factures WHERE vente_id = ?)", (vente_id,))
    conn.execute("DELETE FROM factures WHERE vente_id = ?", (vente_id,))
    conn.execute("DELETE FROM ventes WHERE id = ?", (vente_id,))
    conn.execute("DELETE FROM lots WHERE id = ?", (ligne["lot_id"],))
    conn.execute("DELETE FROM medicaments WHERE id = ?", (ligne["medicament_id"],))
    conn.execute("DELETE FROM utilisateurs WHERE id = ?", (pharmacien,))
    conn.commit()
    apres = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    assert apres == ligne
    assert apres["auteur_id"] == pharmacien
    assert apres["auteur_nom"] == "dr.test"


def test_suppression_lot_apres_vente_conserve_l_identite_recopiee(conn, pharmacien, tramadol):
    """Supprimer le lot sorti ne change pas la ligne (identité recopiée)."""
    _approvisionner(conn, pharmacien, tramadol, 5, lot="LOT-S", peremption="2028-03-01")
    _vendre(conn, pharmacien, tramadol, quantite=2)
    ligne = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    lot_id = ligne["lot_id"]
    # Aucune FK du registre vers lots : la suppression directe passe.
    conn.execute("DELETE FROM lots WHERE id = ?", (lot_id,))
    conn.commit()
    apres = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    assert apres == ligne


# --- Annulation : une seconde ligne, la première intacte -----------------------

def test_annulation_ajoute_une_seconde_ligne_sans_modifier_la_premiere(
    conn, pharmacien, tramadol
):
    """Annuler ajoute la ligne de retour (liée, quantité rendue) ; la première reste."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    vente = _vendre(conn, pharmacien, tramadol, quantite=2)
    premiere = dict(conn.execute("SELECT * FROM registre_controles").fetchone())
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    lignes = conn.execute(
        "SELECT * FROM registre_controles ORDER BY id"
    ).fetchall()
    assert len(lignes) == 2
    # La première est INTACTE (l'annulation ne l'a pas touchée).
    assert dict(lignes[0]) == premiere
    # La seconde est la ligne de retour : liée à la première, quantité rendue.
    retour = dict(lignes[1])
    assert retour["retour_de_id"] == premiere["id"]
    assert retour["vente_id"] == vente["id"]
    assert retour["quantite"] == 2
    assert retour["specialite"] == premiere["specialite"]
    assert retour["numero_lot"] == premiere["numero_lot"]
    assert retour["auteur_nom"] == "dr.test"
    assert retour["numero_registre"] == 2
    # Le stock est bien revenu, le registre garde les deux lignes.
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 5


def test_annulation_retour_sur_deux_lots(conn, pharmacien, tramadol):
    """Chaque dispensation (par lot) reçoit sa propre ligne de retour."""
    _approvisionner(conn, pharmacien, tramadol, 2, lot="LOT-A", peremption="2028-01-01")
    _approvisionner(conn, pharmacien, tramadol, 2, lot="LOT-B", peremption="2028-06-01")
    vente = _vendre(conn, pharmacien, tramadol, quantite=3)
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    lignes = conn.execute(
        "SELECT id, retour_de_id, numero_lot, quantite FROM registre_controles ORDER BY id"
    ).fetchall()
    assert len(lignes) == 4
    premieres, retours = lignes[:2], lignes[2:]
    assert {r["retour_de_id"] for r in retours} == {p["id"] for p in premieres}
    # Les quantités rendues correspondent aux dispensations d'origine.
    for premiere in premieres:
        retour = next(r for r in retours if r["retour_de_id"] == premiere["id"])
        assert retour["quantite"] == premiere["quantite"]
    assert stock.obtenir_medicament(conn, tramadol)["stock"] == 4


# --- Numérotation : séquentielle, jamais réutilisée ---------------------------

def test_deux_ventes_ne_recoivent_pas_le_meme_numero(conn, pharmacien, tramadol):
    """Chaque ligne de registre reçoit le numéro suivant (jamais réutilisé)."""
    _approvisionner(conn, pharmacien, tramadol, 20)
    _vendre(conn, pharmacien, tramadol, quantite=2)
    _vendre(conn, pharmacien, tramadol, quantite=3)
    numeros = [l["numero_registre"] for l in conn.execute(
        "SELECT numero_registre FROM registre_controles ORDER BY id"
    ).fetchall()]
    assert numeros == [1, 2]
    assert len(set(numeros)) == len(numeros)


def test_vente_annulee_ne_reutilise_pas_le_numero(conn, pharmacien, tramadol):
    """Une vente refusée (stock insuffisant) n'écrit aucune ligne : aucun numéro
    déjà attribué n'est réutilisé, et le compteur ne s'emballe pas."""
    _approvisionner(conn, pharmacien, tramadol, 2)
    with pytest.raises(ventes.ErreurVente, match="Stock insuffisant"):
        _vendre(conn, pharmacien, tramadol, quantite=99)
    _vendre(conn, pharmacien, tramadol, quantite=1)
    numeros = [l["numero_registre"] for l in conn.execute(
        "SELECT numero_registre FROM registre_controles"
    ).fetchall()]
    assert numeros == [1]
    # Le compteur n'a pas avancé pour rien.
    compteur = conn.execute(
        "SELECT valeur FROM compteurs WHERE cle = 'registre_controles'"
    ).fetchone()
    assert compteur["valeur"] == 1


# --- Consultation --------------------------------------------------------------

def test_lister_registre_retours_et_dispensations(conn, pharmacien, tramadol):
    """La consultation renvoie toutes les lignes, la plus récente en premier."""
    _approvisionner(conn, pharmacien, tramadol, 10)
    vente = _vendre(conn, pharmacien, tramadol, quantite=2)
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    lignes = registre.lister_registre(conn)
    assert [l["retour_de_id"] for l in lignes] == [1, 0]
    assert lignes[0]["quantite"] == 2
    assert lignes[1]["numero_registre"] == 1
    assert registre.lister_registre(conn, limite=1) == lignes[:1]
    assert registre.lister_registre(conn, decalage=1) == lignes[1:]


def test_lister_registre_limites_invalides(conn):
    with pytest.raises(ValueError, match="limite"):
        registre.lister_registre(conn, limite=0)
    with pytest.raises(ValueError, match="décalage"):
        registre.lister_registre(conn, decalage=-1)


# --- Migration et classification ------------------------------------------------

def test_migration_controle_vers_liste(tmp_path):
    """Une base existante avec la colonne controle est migrée : controle = 1 →
    « stupéfiants », controle = 0 → liste vide (décision utilisateur), et la
    colonne controle disparaît de la table reconstruite."""
    chemin = tmp_path / "ancien.db"
    connexion = base_donnees.connexion(chemin)
    connexion.executescript(
        """
        CREATE TABLE medicaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            nom TEXT NOT NULL,
            dosage TEXT NOT NULL DEFAULT '',
            forme TEXT NOT NULL DEFAULT '',
            prix_achat_min INTEGER NOT NULL DEFAULT 0,
            prix_vente_min INTEGER NOT NULL DEFAULT 0,
            stock INTEGER NOT NULL DEFAULT 0,
            seuil_alerte INTEGER NOT NULL DEFAULT 5,
            fournisseur_id INTEGER,
            numero_lot TEXT NOT NULL DEFAULT '',
            date_peremption TEXT NOT NULL DEFAULT '',
            controle INTEGER NOT NULL DEFAULT 0,
            tva_taux INTEGER NOT NULL DEFAULT 0,
            dci TEXT NOT NULL DEFAULT '',
            cree_le TEXT NOT NULL DEFAULT (datetime('now')),
            modifie_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO medicaments (code, nom, controle) VALUES ('STUP', 'Morphine', 1);
        INSERT INTO medicaments (code, nom, controle) VALUES ('AUTRE', 'Paracétamol', 0);
        """
    )
    connexion.commit()
    connexion.close()
    base_donnees.initialiser_base(chemin)
    connexion = base_donnees.connexion(chemin)
    try:
        colonnes = {ligne["name"] for ligne in connexion.execute("PRAGMA table_info(medicaments)")}
        assert "controle" not in colonnes
        assert "liste" in colonnes
        listes = dict(connexion.execute(
            "SELECT code, liste FROM medicaments ORDER BY code"
        ).fetchall())
        assert listes == {"AUTRE": "", "STUP": "stupéfiants"}
        # Le registre et ses triggers existent aussi sur cette ancienne base.
        assert connexion.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'registre_controles'"
        ).fetchone() is not None
    finally:
        connexion.close()


def test_liste_produit_invalide_refusee(conn, pharmacien):
    """La classification est vide, « 1 », « 2 » ou « stupéfiants » — rien d'autre."""
    with pytest.raises(stock.ErreurStock, match="liste"):
        stock.ajouter_medicament(
            conn, code="L1", nom="Liste bizarre", liste="3",
            utilisateur_id=pharmacien,
        )
    # La saisie en majuscules est normalisée.
    identifiant = stock.ajouter_medicament(
        conn, code="L2", nom="Stupéfiant", liste="Stupéfiants",
        utilisateur_id=pharmacien,
    )
    assert stock.obtenir_medicament(conn, identifiant)["liste"] == "stupéfiants"


def test_annulation_sans_auteur_conserve_l_auteur_de_la_premiere_ligne(
    conn, pharmacien, tramadol
):
    """Une annulation sans compte connu (utilisateur_id=None) ne perd pas la ligne :
    le retour reprend l'auteur de la dispensation d'origine."""
    _approvisionner(conn, pharmacien, tramadol, 5)
    vente = _vendre(conn, pharmacien, tramadol, quantite=1)
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=None)
    retour = conn.execute(
        "SELECT * FROM registre_controles WHERE retour_de_id != 0"
    ).fetchone()
    assert retour["auteur_id"] == pharmacien
    assert retour["auteur_nom"] == "dr.test"


# --- API : refus serveur, consultation sous permission --------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    from fastapi.testclient import TestClient

    from serveur.core import config
    from serveur.main import app as application
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_registre.db")
    base_donnees.initialiser_base()
    with TestClient(application) as test_client:
        yield test_client


def _creer_compte_api(nom: str, role: str = "pharmacien") -> None:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()


def _connecter_api(client, nom: str) -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes_api(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _ajouter_stupefiant(client, jeton: str) -> int:
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes_api(jeton),
        json={
            "code": "CIP-STUP", "nom": "Morphine 10 mg", "dosage": "10 mg",
            "forme": "ampoule", "prix_achat_min": 400, "prix_vente_min": 800,
            "stock": 10, "seuil_alerte": 2, "liste": "stupéfiants",
        },
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["id"]


def _ligne_api(medicament_id: int, **grille) -> dict:
    return {
        "medicament_id": medicament_id, "quantite": 2,
        "ordonnance": _grille(**grille),
    }


def test_api_vente_stupefiant_grille_incomplete_refusee(client):
    """Le serveur refuse (400, message français) une vente de stupéfiant sans
    grille complète, même si l'écran est contourné — et le stock ne bouge pas."""
    _creer_compte_api("dr.reg")
    jeton = _connecter_api(client, "dr.reg")
    identifiant = _ajouter_stupefiant(client, jeton)
    reponse = client.post(
        "/api/ventes", headers=_entetes_api(jeton),
        json={"lignes": [_ligne_api(identifiant, prescripteur_nom="")]},
    )
    assert reponse.status_code == 400
    assert "stupéfiant" in reponse.json()["detail"]
    assert "prescripteur" in reponse.json()["detail"]
    # Stock inchangé (relu via l'API).
    produits = client.get("/api/medicaments", headers=_entetes_api(jeton)).json()
    stup = next(m for m in produits if m["id"] == identifiant)
    assert stup["stock"] == 10


def test_api_vente_stupefiant_complete_et_consultation(client):
    """Une vente complète passe, et la consultation renvoie la ligne écrite."""
    _creer_compte_api("dr.reg")
    jeton = _connecter_api(client, "dr.reg")
    identifiant = _ajouter_stupefiant(client, jeton)
    reponse = client.post(
        "/api/ventes", headers=_entetes_api(jeton),
        json={"lignes": [_ligne_api(identifiant)]},
    )
    assert reponse.status_code == 201, reponse.text
    lignes = client.get(
        "/api/registre-controles", headers=_entetes_api(jeton)
    ).json()
    assert len(lignes) == 1
    ligne = lignes[0]
    assert ligne["numero_registre"] == 1
    assert ligne["specialite"] == "Morphine 10 mg"
    assert ligne["liste"] == "stupéfiants"
    assert ligne["auteur_nom"] == "dr.reg"
    assert ligne["quantite"] == 2
    assert ligne["prix_unitaire_min"] == 800


def test_api_registre_reserve_a_la_permission(client):
    """La consultation exige « gerer_produits_controles » (401 sans jeton, 403
    pour un pharmacien sans la coche, même chose pour un caissier)."""
    _creer_compte_api("dr.reg")
    jeton = _connecter_api(client, "dr.reg")
    assert client.get("/api/registre-controles").status_code == 401
    # On retire « gerer_produits_controles » au pharmacien (en gardant
    # « gerer_acces » : la protection du dernier gestionnaire l'exige).
    client.post("/api/auth/comptes/1/permissions", headers=_entetes_api(jeton),
                json={"permissions": ["ajouter_produit", "gerer_acces"]})
    assert client.get(
        "/api/registre-controles", headers=_entetes_api(jeton)
    ).status_code == 403
    # Le caissier ne peut pas recevoir la permission : il reste interdit.
    _creer_compte_api("caissier.reg", "caissier")
    jeton_caisse = _connecter_api(client, "caissier.reg")
    assert client.get(
        "/api/registre-controles", headers=_entetes_api(jeton_caisse)
    ).status_code == 403


def test_api_vente_stupefiant_par_caissier_refusee(client):
    """Le caissier reste interdit de vente de stupéfiant, même avec une grille."""
    _creer_compte_api("dr.reg")
    _creer_compte_api("caisse.reg", "caissier")
    jeton = _connecter_api(client, "dr.reg")
    jeton_caisse = _connecter_api(client, "caisse.reg")
    identifiant = _ajouter_stupefiant(client, jeton)
    reponse = client.post(
        "/api/ventes", headers=_entetes_api(jeton_caisse),
        json={"lignes": [_ligne_api(identifiant)]},
    )
    assert reponse.status_code == 403


def test_api_liste_invalide_refusee(client):
    """La classification n'accepte que vide, « 1 », « 2 » ou « stupéfiants »."""
    _creer_compte_api("dr.reg")
    jeton = _connecter_api(client, "dr.reg")
    reponse = client.post(
        "/api/medicaments", headers=_entetes_api(jeton),
        json={"code": "CIP-X", "nom": "X", "prix_achat_min": 0,
              "prix_vente_min": 100, "stock": 1, "seuil_alerte": 1,
              "liste": "I"},
    )
    assert reponse.status_code == 400
    assert "liste" in reponse.json()["detail"]


# --- Terminal : la grille est demandée AVANT l'envoi de la vente ---------------

def test_ecran_vente_exige_la_grille_pour_un_stupefiant():
    """L'écran caisse du terminal ouvre la grille officielle pour chaque ligne
    « stupéfiants » et joint l'ordonnance à la vente envoyée au serveur."""
    import asyncio

    from textual.widgets import Button, Input

    from client_terminal.ecrans.vente import CHAMPS_GRILLE, EcranVente
    from client_terminal.main import PharmacieApp

    class ApiFactice:
        role = "pharmacien"
        nom_utilisateur = "dr.test"
        modules = ["stock", "caisse"]

        def __init__(self) -> None:
            self.ventes: list[list] = []

        async def sante(self) -> dict:
            return {}

        async def lister_medicaments(self, recherche: str = "") -> list[dict]:
            return []

        async def enregistrer_vente(self, lignes: list[dict]) -> dict:
            self.ventes.append(lignes)
            return {"total_min": 800, "facture_numero": "F-1"}

        def formater_prix(self, montant: int) -> str:
            return str(montant)

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilot:
            ecran = EcranVente()
            await pilot.app.push_screen(ecran)
            await pilot.pause()
            # Une ligne de stupéfiant sans ordonnance : la grille doit s'ouvrir.
            ecran.panier = {
                7: {"med": {"id": 7, "nom": "Tramadol 50 mg",
                            "prix_vente_min": 500, "liste": "stupéfiants"},
                    "quantite": 1}
            }
            ecran._encaisser()
            await pilot.pause()
            # La grille est le nouvel écran (ModalScreen) au-dessus de la caisse.
            assert len(app.screen_stack) >= 3
            modal = app.screen_stack[-1]
            for index, (identifiant, _libelle) in enumerate(CHAMPS_GRILLE, start=1):
                modal.query_one(f"#{identifiant}", Input).value = f"champ {index}"
            modal.query_one("#valider", Button).press()
            await pilot.pause()
            # La vente est partie avec l'ordonnance complète.
            assert app.api.ventes == [[{
                "medicament_id": 7, "quantite": 1,
                "ordonnance": {
                    "date_prescription": "champ 1",
                    "numero_ordonnance": "champ 2",
                    "prescripteur_nom": "champ 3",
                    "prescripteur_numero": "champ 4",
                    "prescripteur_contact": "champ 5",
                    "prescripteur_qualite": "champ 6",
                    "formation_sanitaire": "champ 7",
                    "patient": "champ 8",
                },
            }]]

    asyncio.run(scenario())


def test_ecran_vente_sans_stupefiant_encaisse_directement():
    """Un panier ordinaire n'ouvre pas de grille : la vente part immédiatement."""
    import asyncio

    from client_terminal.ecrans.vente import EcranVente
    from client_terminal.main import PharmacieApp

    class ApiFactice:
        role = "pharmacien"
        nom_utilisateur = "dr.test"
        modules = ["stock", "caisse"]

        def __init__(self) -> None:
            self.ventes: list[list] = []

        async def sante(self) -> dict:
            return {}

        async def lister_medicaments(self, recherche: str = "") -> list[dict]:
            return []

        async def enregistrer_vente(self, lignes: list[dict]) -> dict:
            self.ventes.append(lignes)
            return {"total_min": 300, "facture_numero": "F-1"}

        def formater_prix(self, montant: int) -> str:
            return str(montant)

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilot:
            ecran = EcranVente()
            await pilot.app.push_screen(ecran)
            await pilot.pause()
            ecran.panier = {
                7: {"med": {"id": 7, "nom": "Paracétamol",
                            "prix_vente_min": 300, "liste": ""},
                    "quantite": 1}
            }
            ecran._encaisser()
            await pilot.pause()
            assert app.api.ventes == [[{
                "medicament_id": 7, "quantite": 1, "ordonnance": None,
            }]]

    asyncio.run(scenario())
