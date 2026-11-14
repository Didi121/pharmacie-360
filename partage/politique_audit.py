"""Liste blanche d'audit et catégories de consentement (plan §8.1 et §8.3).

Source unique pour l'officine et la console : les deux processus l'importent,
aucun n'importe le code de l'autre.
"""
from __future__ import annotations

CATEGORIES: tuple[str, ...] = ("ventes", "clients", "prix")
ACTIONS_VENTES: tuple[str, ...] = ("vente", "annulation_vente")
ACTIONS_CLIENTS: tuple[str, ...] = ("ajout_client", "suppression_client")

LISTE_BLANCHE_AUDIT: tuple[str, ...] = (
    "connexion",
    "deconnexion",
    "creation_compte",
    "definition_modules",
    "definition_permissions",
    "activation_compte",
    "desactivation_compte",
    "changement_mot_de_passe",
    "reinitialisation_mot_de_passe",
    "ajout_forme",
    "identite_officine",
    "licence_enregistree",
    "licence_activee",
    "licence_suspendue",
    "sauvegarde",
    "mise_a_jour_demarree",
    "mise_a_jour_reussie",
    "mise_a_jour_echec",
    "mise_a_jour_retour_arriere",
    "ouverture_acces_maintenance",
    "fermeture_acces_maintenance",
    "consentement_accorde",
    "consentement_revoque",
)


def details_contient_prix(details: str) -> bool:
    """Vrai si le texte de journal porte un changement de prix."""
    texte = (details or "").lower()
    return "prix de vente" in texte or "prix d'achat" in texte


def categorie_pour_action(action: str, details: str) -> str | None:
    """Catégorie exigée, ou ``None`` si l'action est libre ou hors périmètre."""
    if action in LISTE_BLANCHE_AUDIT:
        return None
    if action in ACTIONS_VENTES:
        return "ventes"
    if action in ACTIONS_CLIENTS:
        return "clients"
    if action == "modification_medicament" and details_contient_prix(details):
        return "prix"
    return None
