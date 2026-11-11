"""Jeu d'icônes du terminal : chasse 1, repli, badges de stock."""
from __future__ import annotations

import unicodedata
from datetime import date

import pytest
from rich.cells import cell_len

from client_terminal.widgets.badges import annoter_peremptions, texte_stock
from client_terminal.widgets.icones import GLYPHES, JeuIcones, resoudre_mode

_JOUR = date(2026, 11, 11)


def test_chaque_glyphe_tient_dans_une_cellule() -> None:
    """Ni les glyphes privés ni le repli Unicode ne doivent décaler les colonnes."""
    for nom, (nerd, unicode_) in GLYPHES.items():
        for mode, glyphe in (("nerd", nerd), ("unicode", unicode_)):
            assert cell_len(glyphe) == 1, f"{nom}/{mode} {glyphe!r}"
            assert "\ufe0f" not in glyphe
            for caractere in glyphe:
                assert unicodedata.east_asian_width(caractere) not in {"W", "F"}
                assert ord(caractere) <= 0xFFFF


def test_modes_et_repli() -> None:
    nerd = JeuIcones("nerd")
    unicode_ = JeuIcones("unicode")
    aucune = JeuIcones("aucune")
    assert nerd.glyphe("pharmacie") != unicode_.glyphe("pharmacie")
    assert nerd.etiquette("stock", "Stock") == f"{GLYPHES['stock'][0]} Stock"
    assert unicode_.etiquette("stock", "Stock") == f"{GLYPHES['stock'][1]} Stock"
    assert aucune.etiquette("stock", "Stock") == "Stock"
    assert aucune.suffixe("ok", "reçu") == "reçu"
    assert unicode_.suffixe("ok", "reçu").endswith(GLYPHES["ok"][1])
    assert unicode_.glyphe("inexistant") == ""
    assert unicode_.etiquette("inexistant", "Retour") == "Retour"
    with pytest.raises(ValueError):
        JeuIcones("emoji")


def test_resoudre_mode_explicite_et_inconnu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NERD_FONT", "1")
    assert resoudre_mode("unicode") == "unicode"
    assert resoudre_mode("NERD") == "nerd"
    assert resoudre_mode("aucune") == "aucune"
    assert resoudre_mode("emoji") == "unicode"
    monkeypatch.setenv("PHARMA_ICONES", "unicode")
    assert resoudre_mode() == "unicode"


def test_auto_hors_terminal_reste_unicode_meme_si_la_police_est_installee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for cle in ("PHARMA_ICONES", "NERD_FONT", "PHARMA_POLICE", "TERM_FONT"):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setattr("client_terminal.widgets.icones._fc_list_nerd", lambda: True)
    monkeypatch.setattr("client_terminal.widgets.icones._sortie_interactive", lambda: False)
    assert resoudre_mode() == "unicode"
    assert resoudre_mode("auto") == "unicode"


def test_auto_passe_en_nerd_quand_la_police_est_annoncee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for cle in ("PHARMA_ICONES", "PHARMA_POLICE", "TERM_FONT"):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setenv("NERD_FONT", "oui")
    assert resoudre_mode() == "nerd"
    monkeypatch.delenv("NERD_FONT")
    monkeypatch.setenv("TERM_FONT", "JetBrainsMono Nerd Font")
    assert resoudre_mode("auto") == "nerd"
    monkeypatch.delenv("TERM_FONT")
    monkeypatch.setattr("client_terminal.widgets.icones._fc_list_nerd", lambda: True)
    monkeypatch.setattr("client_terminal.widgets.icones._sortie_interactive", lambda: True)
    assert resoudre_mode("auto") == "nerd"


def test_badges_rupture_seuil_et_peremption() -> None:
    jeu = JeuIcones("unicode")
    rupture = texte_stock(
        {"stock": 0, "seuil_alerte": 5, "date_peremption": "2026-11-20"},
        jeu,
        aujourdhui=_JOUR,
    ).plain
    assert "RUPTURE" in rupture
    assert "J-9" in rupture
    bas = texte_stock(
        {"stock": 3, "seuil_alerte": 8, "date_peremption": "2026-10-01"},
        jeu,
        aujourdhui=_JOUR,
    ).plain
    assert "BAS" in bas
    assert "PÉRIMÉ" in bas
    calme = texte_stock(
        {"stock": 48, "seuil_alerte": 10, "date_peremption": "2028-06-01"},
        jeu,
        aujourdhui=_JOUR,
    ).plain
    assert calme == "48"
    assert texte_stock({}, jeu).plain == ""


def test_annoter_peremptions_garde_le_lot_le_plus_tot() -> None:
    medicaments = [{"id": 2, "stock": 4, "seuil_alerte": 1, "date_peremption": "2028-01-01"}]
    annoter_peremptions(
        medicaments,
        [
            {"id": 2, "date_peremption": "2026-12-01", "jours_restants": 20},
            {"id": 2, "date_peremption": "2026-11-20", "jours_restants": 9},
            {"id": 9, "date_peremption": "2026-11-01", "jours_restants": 1},
        ],
    )
    assert medicaments[0]["date_peremption_proche"] == "2026-11-20"
    assert medicaments[0]["jours_restants"] == 9
    # La date de la fiche (2028) ne badge plus : le lot proche prime.
    texte = texte_stock(medicaments[0], JeuIcones("aucune"), aujourdhui=_JOUR).plain
    assert "J-9" in texte
