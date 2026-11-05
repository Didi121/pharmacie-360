"""L'horloge unique de l'application : Africa/Porto-Novo.

Le jour de caisse, l'année de facturation, le rapport de caisse et les
statistiques se basent tous sur la même heure locale : celle du Bénin
(Africa/Porto-Novo, UTC+1, sans changement d'heure). Entre minuit et 1 h
à Porto-Novo, une vente datée de la veille en UTC ne peut donc plus tomber
sur la veille du rapport de caisse.

Convention inchangée pour le stockage : les dates restent enregistrées en
UTC dans la base (datetime('now') de SQLite). Seule la borne de « jour »
(et l'année des numéros de documents) est calculée avec cette horloge.
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

FUSEAU: str = "Africa/Porto-Novo"


def heure_porto_novo(instant: datetime | None = None) -> datetime:
    """Convertit un instant en heure locale de Porto-Novo.

    Par défaut, l'instant présent. Un datetime sans fuseau est lu comme de
    l'UTC (convention des dates stockées dans la base) — jamais comme
    l'heure du PC, sinon une machine réglée sur un autre fuseau fausserait
    le jour de caisse.
    """
    if instant is None:
        instant = datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(ZoneInfo(FUSEAU))


def annee_porto_novo(instant: datetime | None = None) -> str:
    """L'année locale courante à Porto-Novo (AAAA), pour numéroter factures et avoirs."""
    return heure_porto_novo(instant).strftime("%Y")


def date_porto_novo(instant: datetime | None = None) -> str:
    """La date locale courante à Porto-Novo (AAAA-MM-JJ), pour le jour de caisse."""
    return heure_porto_novo(instant).strftime("%Y-%m-%d")


def modificateur_jour_local() -> str:
    """Le modificateur SQLite qui lit un jour stocké en UTC comme un jour local.

    Porto-Novo est à UTC+1 toute l'année (pas de changement d'heure) : une
    vente enregistrée à 23 h 30 UTC le 1er janvier est déjà le 2 janvier sur
    place. `date(cree_le, <modificateur>)` rend donc le jour de caisse local
    d'une date stockée (ex. « +60 minutes »).
    """
    decalage = heure_porto_novo(
        datetime(2026, 1, 1, tzinfo=timezone.utc)
    ).utcoffset()
    minutes = int(decalage.total_seconds() // 60)
    return f"{minutes:+d} minutes"
