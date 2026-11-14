"""Glyphes du terminal : un seul catalogue, trois rendus.

Les emoji larges (hôpital, détective avec sélecteur de variation, etc.)
décalent les colonnes selon la police. Ici chaque glyphe tient dans une
cellule.

La variable d'environnement ``PHARMA_ICONES`` choisit le rendu :

- ``nerd`` — glyphes Nerd Font (zone à usage privé, chasse 1 dans ces polices) ;
- ``unicode`` — symboles Unicode étroits, sans emoji ;
- ``aucune`` — le texte seul ;
- ``auto`` (défaut) — ``nerd`` si l'environnement annonce une police Nerd Font,
  sinon ``unicode``.

Hors d'un terminal interactif (tests, captures), ``auto`` reste sur
``unicode`` : les glyphes privés s'afficheraient en carrés. Pour forcer le
rendu Nerd Font malgré tout : ``PHARMA_ICONES=nerd`` ou ``NERD_FONT=1``.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

MODES = ("nerd", "unicode", "aucune")

# (glyphe Nerd Font, glyphe Unicode de chasse 1). Les points de code Nerd Font
# sont ceux de Font Awesome intégrés par les polices « Nerd Font » (nf-fa-*).
GLYPHES: dict[str, tuple[str, str]] = {
    "pharmacie": ("\uf0fa", "\u271a"),
    "accueil": ("\uf015", "\u2302"),
    "stock": ("\uf187", "\u25a3"),
    "caisse": ("\uf07a", "\u00a4"),
    "alertes": ("\uf0f3", "!"),
    "produits": ("\uf040", "\u270e"),
    "journal": ("\uf022", "\u25a4"),
    "registre": ("\uf02d", "\u00a7"),
    "assistant": ("\uf075", "\u25c8"),
    "deconnexion": ("\uf08b", "\u23fb"),
    "connexion": ("\uf090", "\u2192"),
    "retour": ("\uf060", "\u2190"),
    "envoyer": ("\uf064", "\u2192"),
    "annuler": ("\uf00d", "\u00d7"),
    "rafraichir": ("\uf021", "\u21bb"),
    "ajouter": ("\uf067", "+"),
    "enregistrer": ("\uf0c7", "\u2193"),
    "supprimer": ("\uf1f8", "\u00d7"),
    "encaisser": ("\uf0d6", "\u00a4"),
    "vider": ("\uf014", "\u00d7"),
    "valider": ("\uf00c", "\u2713"),
    "voir_plus": ("\uf063", "\u2193"),
    "nouvelle": ("\uf016", "+"),
    "recherche": ("\uf002", "\u2315"),
    "utilisateur": ("\uf007", "@"),
    "serveur_ok": ("\uf111", "\u25cf"),
    "serveur_ko": ("\uf10c", "\u25cb"),
    "horloge": ("\uf017", "\u25f7"),
    "rupture": ("\uf071", "!"),
    "alerte": ("\uf0f3", "!"),
    "peremption": ("\uf017", "\u25f7"),
    "ok": ("\uf00c", "\u2713"),
    "erreur": ("\uf00d", "\u00d7"),
    "panier": ("\uf07a", "\u00a4"),
    "commande": ("\uf120", ">"),
    "facture": ("\uf15c", "\u2116"),
    "reception": ("\uf0c1", "\u21a4"),
    "grille": ("\uf0f6", "\u00a7"),
}

_INDICES_OUI = {"1", "true", "oui", "yes", "nerd"}


class JeuIcones:
    """Un rendu figé pour toute la session (les libellés ne changent pas en cours de route)."""

    def __init__(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(
                f"Mode d'icônes inconnu : {mode!r}. Attendu : {', '.join(MODES)}."
            )
        self.mode = mode

    @classmethod
    def depuis_environnement(cls) -> JeuIcones:
        return cls(resoudre_mode())

    def glyphe(self, nom: str) -> str:
        """Le glyphe demandé, ou une chaîne vide (mode « aucune », ou nom inconnu)."""
        paire = GLYPHES.get(nom)
        if paire is None or self.mode == "aucune":
            return ""
        return paire[0] if self.mode == "nerd" else paire[1]

    def etiquette(self, nom: str, texte: str) -> str:
        """``glyphe texte``, ou ``texte`` seul quand il n'y a pas de glyphe."""
        glyphe = self.glyphe(nom)
        if not glyphe:
            return texte
        return f"{glyphe} {texte}"

    def suffixe(self, nom: str, texte: str) -> str:
        """``texte glyphe`` — pour une marque de fin de message (réussi, erreur)."""
        glyphe = self.glyphe(nom)
        if not glyphe:
            return texte
        return f"{texte} {glyphe}"


def resoudre_mode(valeur: str | None = None) -> str:
    """Choisit ``nerd``, ``unicode`` ou ``aucune``.

    ``valeur`` force le choix (les tests s'en servent). Sans argument, on lit
    ``PHARMA_ICONES``. Une valeur inconnue retombe sur ``unicode`` : mieux vaut
    un symbole étroit qu'un emoji large ou un glyphe absent.
    """
    if valeur is None:
        brut = os.environ.get("PHARMA_ICONES", "")
    else:
        brut = valeur
    brut = brut.strip().lower()
    if brut in MODES:
        return brut
    if brut in {"", "auto"}:
        return "nerd" if _police_nerd_annoncee() else "unicode"
    return "unicode"


def _police_nerd_annoncee() -> bool:
    """Vrai seulement si quelque chose dit que la police du terminal est une Nerd Font.

    On ne devine pas à partir des polices installées quand la sortie n'est pas
    un terminal : une police présente sur la machine n'est pas celle qui dessine
    l'écran (captures, tests).
    """
    if os.environ.get("NERD_FONT", "").strip().lower() in _INDICES_OUI:
        return True
    for cle in ("PHARMA_POLICE", "TERM_FONT"):
        if "nerd" in os.environ.get(cle, "").lower():
            return True
    if not _sortie_interactive():
        return False
    return _fc_list_nerd()


def _sortie_interactive() -> bool:
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


def _fc_list_nerd() -> bool:
    """Vrai si fontconfig connaît une famille dont le nom contient « Nerd Font »."""
    if shutil.which("fc-list") is None:
        return False
    try:
        resultat = subprocess.run(
            ["fc-list", ":family"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "nerd font" in resultat.stdout.lower()


def etiquette_app(app: object, nom: str, texte: str) -> str:
    """Libellé préfixé avec le jeu d'icônes de l'application, s'il existe."""
    jeu = getattr(app, "icones", None)
    if not isinstance(jeu, JeuIcones):
        jeu = JeuIcones.depuis_environnement()
    return jeu.etiquette(nom, texte)


def suffixe_app(app: object, nom: str, texte: str) -> str:
    """Libellé suffixé (marque de succès ou d'erreur) avec le jeu de l'application."""
    jeu = getattr(app, "icones", None)
    if not isinstance(jeu, JeuIcones):
        jeu = JeuIcones.depuis_environnement()
    return jeu.suffixe(nom, texte)
