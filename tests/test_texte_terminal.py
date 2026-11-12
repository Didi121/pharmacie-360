"""Troncature des cellules du terminal : les colonnes gardent leur largeur."""
from __future__ import annotations

from client_terminal.widgets.texte import tronquer


def test_tronquer_laisse_un_texte_court_intact() -> None:
    assert tronquer("Paracétamol", 20) == "Paracétamol"


def test_tronquer_ajoute_une_ellipse_une_seule_fois() -> None:
    assert tronquer("Amoxicilline 500 mg — gélules", 12) == "Amoxicillin…"
    assert tronquer("Amoxicilline 500 mg — gélules", 12).count("…") == 1


def test_tronquer_largeurs_limites() -> None:
    assert tronquer("Paracétamol", 0) == ""
    assert tronquer("Paracétamol", -3) == ""
    assert tronquer("Paracétamol", 1) == "…"
    assert tronquer("Paracétamol", 2) == "P…"


def test_tronquer_accepte_les_valeurs_vides() -> None:
    assert tronquer(None, 10) == ""
    assert tronquer("", 10) == ""
