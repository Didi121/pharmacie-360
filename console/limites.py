"""Limite d'échecs de l'activation (SA-09).

Même modèle que la limite de connexion de la caisse : en mémoire, un seul
processus, une fenêtre glissante par adresse. Cinq échecs en quinze minutes
bloquent les tentatives suivantes. Un succès remet le compteur à zéro.
"""
from __future__ import annotations

import time
from collections import defaultdict

from . import config

_ECHECS: dict[str, list[float]] = defaultdict(list)


def _nettoyer(cle: str, maintenant: float) -> None:
    _ECHECS[cle] = [
        horodatage
        for horodatage in _ECHECS[cle]
        if maintenant - horodatage < config.FENETRE_ECHECS_ACTIVATION_S
    ]


def trop_de_tentatives(cle: str) -> bool:
    """Vrai si l'adresse a atteint la limite dans la fenêtre courante."""
    maintenant = time.time()
    _nettoyer(cle, maintenant)
    return len(_ECHECS[cle]) >= config.MAX_ECHECS_ACTIVATION


def enregistrer_echec(cle: str) -> int:
    """Note un échec et renvoie le nombre d'échecs encore dans la fenêtre."""
    maintenant = time.time()
    _nettoyer(cle, maintenant)
    _ECHECS[cle].append(maintenant)
    return len(_ECHECS[cle])


def reinitialiser(cle: str) -> None:
    """Oublie les échecs d'une adresse (après une activation réussie)."""
    _ECHECS.pop(cle, None)
