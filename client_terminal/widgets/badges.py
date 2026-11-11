"""Badges de stock : rupture, seuil, péremption proche, périmé.

Les couleurs sont celles du thème (rose électrique, ambre). Les libellés
restent des mots courts, préfixés par le jeu d'icônes : pas d'emoji large.
L'horizon de 180 jours est celui du serveur (``lister_peremptions``).
"""
from __future__ import annotations

import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

from rich.text import Text

from .icones import JeuIcones, etiquette_app

# Même horizon que serveur/core/stock.py : lister_peremptions (180 jours).
HORIZON_JOURS = 180
COULEUR_RUPTURE = "#ff5d73"
COULEUR_ALERTE = "#ffb020"

_FUSEAU = ZoneInfo("Africa/Porto-Novo")


def aujourdhui_porto_novo() -> date:
    """Le jour local de la pharmacie (Porto-Novo), pas celui du fuseau du PC."""
    try:
        return datetime.now(_FUSEAU).date()
    except Exception:
        return date.today()


def jours_avant(date_iso: str, aujourdhui: date | None = None) -> int | None:
    """Jours entre aujourd'hui et une date AAAA-MM-JJ. Négatif si la date est passée."""
    texte = str(date_iso or "").strip()
    if len(texte) < 10:
        return None
    try:
        cible = date.fromisoformat(texte[:10])
    except ValueError:
        return None
    jour = aujourdhui if aujourdhui is not None else aujourdhui_porto_novo()
    return (cible - jour).days


def annoter_peremptions(medicaments: list[dict], peremptions: list[dict]) -> None:
    """Recopie sur chaque fiche la péremption de lot la plus proche.

    ``GET /api/peremptions`` parle en lots (plusieurs dates pour un même
    article). On garde la date la plus tôt : c'est elle qui doit badger la ligne.
    """
    proche: dict[object, tuple[str, int | None]] = {}
    for ligne in peremptions:
        identifiant = ligne.get("id")
        if identifiant is None:
            continue
        date_p = str(ligne.get("date_peremption") or "")
        jours = _entier_jours(ligne.get("jours_restants"))
        actuel = proche.get(identifiant)
        if actuel is None or (date_p and date_p < actuel[0]):
            proche[identifiant] = (date_p, jours)
    for medicament in medicaments:
        info = proche.get(medicament.get("id"))
        if info is None:
            continue
        medicament["date_peremption_proche"] = info[0]
        if info[1] is not None:
            medicament["jours_restants"] = info[1]


def texte_stock(
    medicament: dict,
    icones: JeuIcones | object | None = None,
    *,
    aujourdhui: date | None = None,
) -> Text:
    """La quantité, plus les badges qui s'appliquent (rupture, seuil, péremption)."""
    if "stock" not in medicament:
        return Text("")
    try:
        stock = int(medicament.get("stock") or 0)
    except (TypeError, ValueError):
        stock = 0
    try:
        seuil = int(medicament.get("seuil_alerte") or 0)
    except (TypeError, ValueError):
        seuil = 0
    resultat = Text(str(stock))
    if stock <= 0:
        resultat.append(" ")
        resultat.append(_badge(icones, "rupture", "RUPTURE", COULEUR_RUPTURE))
    elif stock <= seuil:
        resultat.append(" ")
        resultat.append(_badge(icones, "alerte", "BAS", COULEUR_ALERTE))
    jours = _jours_de_la_fiche(medicament, aujourdhui)
    if jours is None:
        return resultat
    if jours < 0:
        resultat.append(" ")
        resultat.append(_badge(icones, "peremption", "PÉRIMÉ", COULEUR_RUPTURE))
    elif jours <= HORIZON_JOURS:
        resultat.append(" ")
        resultat.append(_badge(icones, "peremption", f"J-{jours}", COULEUR_ALERTE))
    return resultat


def legende_stock(app: object) -> str:
    """La ligne d'aide sous le tableau : ce que veulent dire les badges."""
    rupture = etiquette_app(app, "rupture", "RUPTURE")
    bas = etiquette_app(app, "alerte", "BAS")
    proche = etiquette_app(app, "peremption", "J-n")
    perime = etiquette_app(app, "peremption", "PÉRIMÉ")
    return (
        f"{rupture} nul · {bas} sous le seuil · "
        f"{proche} ≤ {HORIZON_JOURS} j · {perime}"
    )


def _badge(icones: object | None, nom: str, libelle: str, couleur: str) -> Text:
    if isinstance(icones, JeuIcones):
        libelle = icones.etiquette(nom, libelle)
    return Text(libelle, style=f"bold {couleur}")


def _entier_jours(valeur: object) -> int | None:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    if isinstance(valeur, float):
        if math.isnan(valeur):
            return None
        return math.floor(valeur) if valeur >= 0 else -1
    return valeur


def _jours_de_la_fiche(medicament: dict, aujourdhui: date | None) -> int | None:
    """Préfère le décompte du serveur (``jours_restants``), sinon la date ISO."""
    if "jours_restants" in medicament and medicament.get("jours_restants") is not None:
        jours = _entier_jours(medicament.get("jours_restants"))
        if jours is not None:
            return jours
    date_p = str(
        medicament.get("date_peremption_proche")
        or medicament.get("date_peremption")
        or ""
    )
    return jours_avant(date_p, aujourdhui)
