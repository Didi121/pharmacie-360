"""Tests des sessions révocables côté serveur (chantier C, issue #13) — SEC-11 à SEC-24.

Chaque test travaille sur la base temporaire de la fixture `conn` (jamais les
données réelles) : table `sessions`, jti dans le JWT, révocation à la
déconnexion / au changement de mot de passe / à la désactivation, et
inactivité contrôlée par le serveur.
"""
import time

import jwt as libjwt
import pytest

from serveur.core import config, securite


def _ouvrir_session(conn, utilisateur_id: int, role: str = "pharmacien") -> tuple[str, str]:
    """Ouvre une session comme le ferait la route de connexion."""
    jeton, jti = securite.creer_jeton(utilisateur_id, role)
    securite.ouvrir_session(conn, utilisateur_id, jti)
    return jeton, jti


def _ligne_session(conn, jti: str) -> dict:
    return dict(conn.execute("SELECT * FROM sessions WHERE jti = ?", (jti,)).fetchone())


# SEC-11 : chaque jeton porte un jti unique (deux jetons = deux identifiants).
def test_jetons_portent_des_jti_uniques(pharmacien):
    jeton1, jti1 = securite.creer_jeton(pharmacien, "pharmacien")
    jeton2, jti2 = securite.creer_jeton(pharmacien, "pharmacien")
    assert jti1 != jti2
    assert securite.decoder_jeton(jeton1)["jti"] == jti1
    assert securite.decoder_jeton(jeton2)["jti"] == jti2


# SEC-12 : ouvrir_session crée la ligne avec la bonne échéance.
def test_ouvrir_session_cree_la_ligne(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    ligne = _ligne_session(conn, jti)
    assert ligne["utilisateur_id"] == pharmacien
    assert ligne["revoquee_le"] == ""
    assert ligne["derniere_activite"]
    # expire_le = maintenant + DUREE_JETON_S (à 1 seconde près).
    restant = conn.execute(
        "SELECT (julianday(expire_le) - julianday('now')) * 86400 FROM sessions WHERE jti = ?",
        (jti,),
    ).fetchone()[0]
    assert config.DUREE_JETON_S - 1 <= restant <= config.DUREE_JETON_S + 1


# SEC-13 : valider_session rafraîchit derniere_activite.
def test_valider_session_rafraichit_lactivite(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    conn.execute(
        "UPDATE sessions SET derniere_activite = datetime('now', '-60 seconds') WHERE jti = ?",
        (jti,),
    )
    conn.commit()
    avant = _ligne_session(conn, jti)["derniere_activite"]
    securite.valider_session(conn, jti)
    assert _ligne_session(conn, jti)["derniere_activite"] != avant


# SEC-14 : une session révoquée (déconnexion) est refusée.
def test_session_revoquee_refusee(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    assert securite.revoquer_session(conn, jti) == 1
    with pytest.raises(securite.ErreurAuthentification, match="révoquée"):
        securite.valider_session(conn, jti)


# SEC-15 : une session dont l'échéance est passée est refusée.
def test_session_expiree_refusee(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    conn.execute(
        "UPDATE sessions SET expire_le = datetime('now', '-1 second') WHERE jti = ?",
        (jti,),
    )
    conn.commit()
    with pytest.raises(securite.ErreurAuthentification, match="expirée"):
        securite.valider_session(conn, jti)


# SEC-16 : une session inactive au-delà du délai est refusée (contrôle serveur).
def test_session_inactive_refusee(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    conn.execute(
        "UPDATE sessions SET derniere_activite = datetime('now', ?) WHERE jti = ?",
        (f"-{config.DUREE_INACTIVITE_S + 1} seconds", jti),
    )
    conn.commit()
    with pytest.raises(securite.ErreurAuthentification, match="expirée"):
        securite.valider_session(conn, jti)


# SEC-17 : une activité récente (dans le délai) est acceptée.
def test_session_recemment_active_acceptee(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    conn.execute(
        "UPDATE sessions SET derniere_activite = datetime('now', '-60 seconds') WHERE jti = ?",
        (jti,),
    )
    conn.commit()
    securite.valider_session(conn, jti)  # ne lève rien


# SEC-18 : un jti inconnu est refusé.
def test_session_inconnue_refusee(conn):
    with pytest.raises(securite.ErreurAuthentification, match="inconnue"):
        securite.valider_session(conn, "jti-qui-nexiste-pas")


# SEC-19 : revoquer_sessions ferme toutes les sessions du compte, pas les autres.
def test_revoquer_sessions_toutes_les_sessions_du_compte(conn, pharmacien, vendeur):
    _j1, jti_pharmacien = _ouvrir_session(conn, pharmacien)
    _j2, jti_pharmacien2 = _ouvrir_session(conn, pharmacien)
    _j3, jti_vendeur = _ouvrir_session(conn, vendeur, "vendeur")
    assert securite.revoquer_sessions(conn, pharmacien) == 2
    assert _ligne_session(conn, jti_pharmacien)["revoquee_le"]
    assert _ligne_session(conn, jti_pharmacien2)["revoquee_le"]
    assert _ligne_session(conn, jti_vendeur)["revoquee_le"] == ""


# SEC-20 : à la connexion, seules les sessions déjà expirées sont clôturées.
def test_revoquer_sessions_expirees_uniquement(conn, pharmacien):
    _j1, jti_expiree = _ouvrir_session(conn, pharmacien)
    _j2, jti_valable = _ouvrir_session(conn, pharmacien)
    conn.execute(
        "UPDATE sessions SET expire_le = datetime('now', '-1 second') WHERE jti = ?",
        (jti_expiree,),
    )
    conn.commit()
    assert securite.revoquer_sessions_expirees(conn, pharmacien) == 1
    assert _ligne_session(conn, jti_expiree)["revoquee_le"]
    assert _ligne_session(conn, jti_valable)["revoquee_le"] == ""


# SEC-21 : changer son mot de passe révoque toutes ses sessions.
def test_changement_mot_de_passe_revoque_les_sessions(conn, pharmacien):
    _jeton, jti = _ouvrir_session(conn, pharmacien)
    securite.changer_mot_de_passe(conn, pharmacien, "motdepasse123", "nouveaumdp456")
    with pytest.raises(securite.ErreurAuthentification):
        securite.valider_session(conn, jti)
    # le nouveau mot de passe fonctionne
    assert securite.authentifier(conn, "dr.test", "nouveaumdp456")["id"] == pharmacien


# SEC-22 : la réinitialisation (administration) révoque aussi les sessions.
def test_reinitialisation_mot_de_passe_revoque_les_sessions(conn, vendeur, pharmacien):
    _jeton, jti = _ouvrir_session(conn, vendeur, "vendeur")
    securite.reinitialiser_mot_de_passe(
        conn, vendeur, "nouveaumdp456", par_utilisateur_id=pharmacien
    )
    with pytest.raises(securite.ErreurAuthentification):
        securite.valider_session(conn, jti)


# SEC-23 : désactiver un compte révoque ses sessions.
def test_desactivation_revoque_les_sessions(conn, vendeur, pharmacien):
    _jeton, jti = _ouvrir_session(conn, vendeur, "vendeur")
    securite.basculer_activation(conn, vendeur, False, par_utilisateur_id=pharmacien)
    with pytest.raises(securite.ErreurAuthentification):
        securite.valider_session(conn, jti)


# SEC-24 : un jeton émis avant la table `sessions` (sans jti) est refusé.
def test_jeton_sans_jti_refuse(pharmacien):
    contenu = {"sub": str(pharmacien), "role": "pharmacien", "exp": int(time.time()) + 3600}
    vieux_jeton = libjwt.encode(contenu, config.SECRET, algorithm="HS256")
    with pytest.raises(securite.ErreurAuthentification):
        securite.decoder_jeton(vieux_jeton)
