"""Petits outils de texte pour les tableaux du terminal.

Un nom de médicament ou une DCI peut être très long. Dans un tableau, une
colonne « au contenu » pousse alors le stock et le prix hors de l'écran. On
fixe donc la largeur des colonnes et on tronque proprement avec « … » ;
le nom complet reste visible sous le tableau pour la ligne sélectionnée.
"""
from __future__ import annotations


def tronquer(texte: object, largeur: int) -> str:
    """Coupe ``texte`` à ``largeur`` cellules, avec un « … » final si nécessaire.

    ``largeur <= 0`` renvoie une chaîne vide ; ``largeur == 1`` renvoie « … ».
    """
    valeur = str(texte or "")
    if largeur <= 0:
        return ""
    if len(valeur) <= largeur:
        return valeur
    if largeur == 1:
        return "…"
    return valeur[: largeur - 1] + "…"
