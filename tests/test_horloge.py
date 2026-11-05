"""Tests de l'horloge unique Africa/Porto-Novo (issue #14, chantier D).

Le jour de caisse ne dépend plus ni de l'heure UTC ni de l'heure du PC :
facture, rapport de caisse et statistiques partagent la même horloge locale.
"""
import sqlite3
from datetime import datetime, timedelta, timezone

from serveur.core import horloge


def test_heure_porto_novo_decale_une_heure():
    """Porto-Novo est à UTC+1 : 00 h 30 UTC = 01 h 30 locale."""
    locale = horloge.heure_porto_novo(datetime(2026, 6, 1, 0, 30, tzinfo=timezone.utc))
    assert locale.strftime("%Y-%m-%d %H:%M") == "2026-06-01 01:30"
    assert locale.utcoffset() == timedelta(hours=1)


def test_heure_porto_novo_sans_fuseau_lu_comme_utc():
    """Un datetime sans fuseau est de l'UTC (convention des dates stockées)."""
    locale = horloge.heure_porto_novo(datetime(2026, 1, 1, 0, 30))
    assert locale.strftime("%Y-%m-%d %H:%M") == "2026-01-01 01:30"


def test_annee_porto_novo_bascule_a_minuit_locale():
    """Le 31 décembre 23 h 30 UTC, Porto-Novo est déjà en janvier : année 2026."""
    assert horloge.annee_porto_novo(datetime(2025, 12, 31, 23, 30)) == "2026"
    # Avant 23 h UTC, l'année locale est encore 2025.
    assert horloge.annee_porto_novo(datetime(2025, 12, 31, 22, 59)) == "2025"
    # Une fois l'année passée, l'horloge suit sans particularité.
    assert horloge.annee_porto_novo(datetime(2026, 1, 1, 0, 30)) == "2026"


def test_date_porto_novo_bascule_a_minuit_locale():
    """La date locale change à 23 h UTC, pas à minuit UTC.

    C'est exactement la fenêtre décrite dans l'issue : entre minuit et 1 h
    au Bénin, une vente datée de la veille en UTC doit compter pour le jour
    de caisse déjà entamé à Porto-Novo.
    """
    assert horloge.date_porto_novo(datetime(2025, 12, 31, 23, 30)) == "2026-01-01"
    assert horloge.date_porto_novo(datetime(2025, 12, 31, 22, 59)) == "2025-12-31"


def test_heure_porto_novo_par_defaut_present():
    """Sans argument, l'horloge renvoie l'heure présente (avec fuseau)."""
    locale = horloge.heure_porto_novo()
    assert locale.tzinfo is not None
    assert abs(locale - horloge.heure_porto_novo()) < timedelta(seconds=5)


def test_modificateur_jour_local():
    """Le modificateur SQLite relit un jour UTC comme un jour de Porto-Novo.

    C'est la conversion utilisée par le rapport de caisse et les statistiques :
    une vente enregistrée à 23 h 30 UTC le 1er janvier (00 h 30 locale le
    2 janvier) doit compter pour le 2 janvier.
    """
    modificateur = horloge.modificateur_jour_local()
    conn = sqlite3.connect(":memory:")
    try:
        jour = conn.execute(
            "SELECT date('2026-01-01 23:30:00', ?)", (modificateur,)
        ).fetchone()[0]
    finally:
        conn.close()
    assert jour == "2026-01-02"
