"""Tests de la sécurité (SEC-01 à SEC-10) — voir plan-tests.md."""
import pytest
from starlette.requests import Request

from serveur.api.routes.auth import hote_client
from serveur.core import securite


def test_hote_client_absent_ne_plante_pas():
    """Une requête sans adresse client ne doit pas lever AttributeError.

    Le compteur anti force-brute lit l'hôte. Certaines requêtes ASGI n'en
    ont pas : on les groupe sous « inconnu » au lieu d'une erreur 500.
    """
    def _requete(client):
        return Request({
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/auth/connexion",
            "raw_path": b"/api/auth/connexion",
            "query_string": b"",
            "headers": [],
            "client": client,
            "server": ("test", 80),
        })

    assert hote_client(_requete(None)) == "inconnu"
    assert hote_client(_requete(("", 0))) == "inconnu"
    assert hote_client(_requete(("127.0.0.1", 50000))) == "127.0.0.1"


# SEC-01 : le mot de passe n'apparaît jamais en clair dans la base.
def test_creation_et_hachage(conn):
    identifiant = securite.creer_utilisateur(conn, "Dr.Test", "motdepasse123", "pharmacien")
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (identifiant,)
    ).fetchone()
    assert ligne["mot_de_passe_hash"] != "motdepasse123"
    assert "motdepasse123" not in ligne["mot_de_passe_hash"]
    # le nom est normalisé en minuscules
    assert ligne["nom_utilisateur"] == "dr.test"


# SEC-02 : la comparaison bon / mauvais mot de passe.
def test_verification_mot_de_passe(conn, pharmacien):
    ligne = conn.execute(
        "SELECT mot_de_passe_hash FROM utilisateurs WHERE id = ?", (pharmacien,)
    ).fetchone()
    assert securite.verifier_mot_de_passe("motdepasse123", ligne["mot_de_passe_hash"]) is True
    assert securite.verifier_mot_de_passe("mauvais", ligne["mot_de_passe_hash"]) is False


# SEC-03 : la connexion avec les bons identifiants.
def test_authentification_reussie(conn, pharmacien):
    utilisateur = securite.authentifier(conn, "dr.test", "motdepasse123")
    assert utilisateur["id"] == pharmacien
    assert utilisateur["nom_utilisateur"] == "dr.test"
    assert utilisateur["role"] == "pharmacien"


# SEC-04 : connexion avec un utilisateur inexistant.
def test_authentification_inconnu(conn):
    with pytest.raises(securite.ErreurAuthentification):
        securite.authentifier(conn, "inconnu", "motdepasse123")


# SEC-05 : même message d'erreur que SEC-04 (ne révèle pas si le compte existe).
def test_authentification_mauvais_mot_de_passe(conn, pharmacien):
    with pytest.raises(securite.ErreurAuthentification) as info:
        securite.authentifier(conn, "dr.test", "mauvais")
    with pytest.raises(securite.ErreurAuthentification) as info2:
        securite.authentifier(conn, "inconnu", "mauvais")
    assert str(info.value) == str(info2.value)


# SEC-06 : refus d'un mot de passe de moins de 8 caractères.
def test_mot_de_passe_trop_court(conn):
    with pytest.raises(ValueError, match="au moins 8"):
        securite.creer_utilisateur(conn, "court", "1234567", "vendeur")


# SEC-07 : refus d'un rôle inconnu.
def test_role_invalide(conn):
    with pytest.raises(ValueError, match="Rôle inconnu"):
        securite.creer_utilisateur(conn, "role", "motdepasse123", "directeur")


# SEC-08 : refus d'un nom d'utilisateur déjà pris (même avec une casse différente).
def test_nom_utilisateur_duplique(conn, pharmacien):
    with pytest.raises(ValueError, match="existe déjà"):
        securite.creer_utilisateur(conn, "DR.TEST", "autrepass123", "vendeur")


# SEC-09 : un jeton valide se décode avec le bon id, le bon rôle et un jti.
def test_jeton_creation_decodage(pharmacien):
    jeton, jti = securite.creer_jeton(pharmacien, "pharmacien")
    contenu = securite.decoder_jeton(jeton)
    assert contenu["id"] == pharmacien
    assert contenu["role"] == "pharmacien"
    assert contenu["jti"] == jti


# SEC-10 : un jeton altéré est refusé.
def test_jeton_modifie(pharmacien):
    jeton, _jti = securite.creer_jeton(pharmacien, "pharmacien")
    with pytest.raises(securite.ErreurAuthentification):
        securite.decoder_jeton(jeton + "x")


# --- Journal d'audit : pagination (2026-11-04, issue #7) ----------------------

def _remplir_journal(conn, nombre: int = 5) -> None:
    """Écrit n entrées d'audit de test, la plus récente en dernier."""
    for i in range(nombre):
        securite.journaliser(conn, None, "test", f"entrée {i}")


def test_journal_pagination_limite_et_decalage(conn):
    _remplir_journal(conn, 5)
    page1 = securite.lister_journal(conn, limite=2, decalage=0)
    page2 = securite.lister_journal(conn, limite=2, decalage=2)
    page3 = securite.lister_journal(conn, limite=2, decalage=4)
    assert [e["details"] for e in page1] == ["entrée 4", "entrée 3"]
    assert [e["details"] for e in page2] == ["entrée 2", "entrée 1"]
    assert [e["details"] for e in page3] == ["entrée 0"]
    # la pagination ne crée ni trou ni doublon
    identifiants = [e["id"] for e in page1 + page2 + page3]
    assert len(identifiants) == len(set(identifiants)) == 5


def test_journal_pagination_avec_filtres(conn, pharmacien):
    securite.journaliser(conn, pharmacien, "vente", "vente de test")
    _remplir_journal(conn, 5)
    resultats = securite.lister_journal(
        conn, limite=10, decalage=0, action="vente", auteur="dr.test"
    )
    assert len(resultats) == 1
    assert resultats[0]["details"] == "vente de test"
    # le filtre s'applique aussi aux pages suivantes (aucune entrée hors filtre)
    page_suivante = securite.lister_journal(
        conn, limite=10, decalage=10, action="vente", auteur="dr.test"
    )
    assert page_suivante == []


def test_journal_pagination_parametres_invalides(conn):
    with pytest.raises(ValueError, match="limite"):
        securite.lister_journal(conn, limite=0)
    with pytest.raises(ValueError, match="décalage"):
        securite.lister_journal(conn, decalage=-1)
