"""Écran produits : ajouter, modifier, supprimer des articles (module « produits »)."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Input, Select, Static

from ..api_client import ErreurApi
from ..widgets.badges import texte_stock
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app, suffixe_app
from ..widgets.texte import tronquer

# Largeurs fixes : le stock et le prix restent visibles malgré les noms longs.
LARGEUR_CODE = 10
LARGEUR_NOM = 34
LARGEUR_STOCK = 20
LARGEUR_PRIX = 14

# La classification réglementaire (Bénin) — chantier F, issue #16.
# Textual attend (libellé affiché, valeur envoyée).
OPTIONS_LISTE: tuple[tuple[str, str], ...] = (
    ("Non classée", ""),
    ("Liste 1 — délivrance sur ordonnance", "1"),
    ("Liste 2 — délivrance libre", "2"),
    ("Stupéfiants — registre obligatoire", "stupéfiants"),
)


class EcranProduits(EcranAvecChrome):
    """Gestion du catalogue : formulaire + tableau + actions."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-produits")
        self.produits: list[dict] = []
        self.selection: str | None = None

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "produits", "Produits"), id="titre")
            with Horizontal():
                yield Input(placeholder="Code", id="p-code")
                yield Input(placeholder="Nom", id="p-nom")
            with Horizontal():
                yield Input(placeholder="Prix d'achat", id="p-achat", restrict="[0-9]*")
                yield Input(placeholder="Prix public (× 1,31)", id="p-vente", restrict="[0-9]*")
            with Horizontal():
                yield Input(placeholder="Stock initial", id="p-stock", restrict="[0-9]*")
                yield Input(placeholder="Seuil d'alerte", id="p-seuil", restrict="[0-9]*")
                yield Input(placeholder="TVA % (vide = exonéré)", id="p-tva", restrict="[-0-9]*")
            yield Select(
                options=list(OPTIONS_LISTE),
                prompt="Classification réglementaire (Bénin)",
                id="p-liste",
                allow_blank=False,
                value="",
            )
            yield Static(
                "Stock initial : seulement à la création (lot d'ouverture). "
                "Sur une fiche déjà créée, ce champ est figé — une entrée ou un inventaire change le stock.",
                id="aide-stock",
            )
            with Horizontal():
                yield Button(etiquette_app(self.app, "ajouter", "Ajouter"), variant="primary", id="ajouter")
                yield Button(etiquette_app(self.app, "enregistrer", "Enregistrer la sélection"), id="enregistrer")
                yield Button(etiquette_app(self.app, "supprimer", "Supprimer la sélection"), id="supprimer")
                yield Button(etiquette_app(self.app, "nouvelle", "Nouvelle fiche"), id="nouvelle")
            yield DataTable(id="tableau")
            yield Static("", id="etat")
            yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_column("Code", width=LARGEUR_CODE)
        tableau.add_column("Nom", width=LARGEUR_NOM)
        tableau.add_column("Stock", width=LARGEUR_STOCK)
        tableau.add_column("Prix de vente", width=LARGEUR_PRIX)
        tableau.cursor_type = "row"
        self.charger()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None
        produit = next(
            (p for p in self.produits if str(p["id"]) == self.selection), None
        )
        if produit is not None:
            self._remplir_formulaire(produit)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "ajouter":
            self._ajouter()
        elif identifiant == "enregistrer":
            self._enregistrer()
        elif identifiant == "supprimer":
            self._supprimer()
        elif identifiant == "nouvelle":
            self.selection = None
            self._vider_formulaire()
        elif identifiant == "retour":
            self.app.pop_screen()

    # --- Formulaire -------------------------------------------------------

    def on_input_changed(self, event: Input.Changed) -> None:
        """Le prix public se calcule tout seul (achat × 1,31) tant qu'il n'est pas saisi."""
        if event.input.id != "p-achat":
            return
        try:
            vente = self.query_one("#p-vente", Input)
        except NoMatches:
            return
        try:
            achat = int(event.value.strip() or 0)
        except ValueError:
            return
        vente.value = str((achat * 131 + 50) // 100) if achat > 0 else ""

    def _champs_formulaire(self, *, pour_modification: bool = False) -> dict:
        try:
            select = self.query_one("#p-liste", Select)
            valeur = select.value
            liste = "" if valeur in (None, Select.NULL) else str(valeur)
            champs = {
                "code": self.query_one("#p-code", Input).value.strip(),
                "nom": self.query_one("#p-nom", Input).value.strip(),
                "prix_achat_min": int(self.query_one("#p-achat", Input).value.strip() or 0),
                "prix_vente_min": int(self.query_one("#p-vente", Input).value.strip() or 0),
                "seuil_alerte": int(self.query_one("#p-seuil", Input).value.strip() or 5),
                "liste": liste,
                "tva_taux": int(self.query_one("#p-tva", Input).value.strip() or -1),
            }
            # Une fiche existante n'envoie pas le stock : le serveur refuse
            # toute modification qui le contient, et le stock réel vit dans les lots.
            if not pour_modification:
                champs["stock"] = int(self.query_one("#p-stock", Input).value.strip() or 0)
            return champs
        except ValueError:
            self.app.notify("Valeurs invalides (nombres entiers attendus).", severity="error")
            return {}

    def _figer_stock(self, figer: bool) -> None:
        """Le stock affiché d'une fiche existante n'est pas un champ de saisie."""
        try:
            self.query_one("#p-stock", Input).disabled = figer
        except NoMatches:
            pass

    def _remplir_formulaire(self, produit: dict) -> None:
        try:
            self.query_one("#p-code", Input).value = produit["code"]
            self.query_one("#p-nom", Input).value = produit["nom"]
            self.query_one("#p-achat", Input).value = str(produit["prix_achat_min"])
            self.query_one("#p-vente", Input).value = str(produit["prix_vente_min"])
            self.query_one("#p-stock", Input).value = str(produit["stock"])
            self._figer_stock(True)
            self.query_one("#p-seuil", Input).value = str(produit["seuil_alerte"])
            select = self.query_one("#p-liste", Select)
            liste = produit.get("liste") or ""
            select.value = liste if liste in ("", "1", "2", "stupéfiants") else ""
            # -1 (exonéré) s'affiche vide : c'est le défaut, pas une saisie.
            tva = produit.get("tva_taux", -1)
            self.query_one("#p-tva", Input).value = "" if tva in (None, "", -1) else str(tva)
        except NoMatches:
            pass

    def _vider_formulaire(self) -> None:
        for identifiant in ("#p-code", "#p-nom", "#p-achat", "#p-vente", "#p-stock", "#p-seuil", "#p-tva"):
            try:
                self.query_one(identifiant, Input).value = ""
            except NoMatches:
                pass
        self._figer_stock(False)
        try:
            self.query_one("#p-liste", Select).value = ""
        except NoMatches:
            pass

    # --- Actions ----------------------------------------------------------

    def _ajouter(self) -> None:
        champs = self._champs_formulaire()
        if not champs:
            return
        self._envoyer("ajouter", None, champs)

    def _enregistrer(self) -> None:
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une ligne du tableau.", severity="warning")
            return
        champs = self._champs_formulaire(pour_modification=True)
        if not champs:
            return
        self._envoyer("modifier", int(self.selection), champs)

    def _supprimer(self) -> None:
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une ligne du tableau.", severity="warning")
            return
        self._envoyer("supprimer", int(self.selection), None)

    @work
    async def _envoyer(self, action: str, medicament_id: int | None, champs: dict | None) -> None:
        try:
            if action == "ajouter":
                produit = await self.app.api.ajouter_medicament(champs)
                message = suffixe_app(self.app, "ok", f"Produit « {produit['nom']} » ajouté")
                self._vider_formulaire()
            elif action == "modifier":
                produit = await self.app.api.modifier_medicament(medicament_id, champs)
                message = suffixe_app(self.app, "ok", f"Produit « {produit['nom']} » modifié")
            else:
                await self.app.api.supprimer_medicament(medicament_id)
                message = suffixe_app(self.app, "ok", "Produit supprimé")
                self._vider_formulaire()
                self.selection = None
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(message, severity="information")
        self.charger()

    # --- Chargement -------------------------------------------------------

    @work(exclusive=True)
    async def charger(self) -> None:
        try:
            self.produits = await self.app.api.lister_medicaments("")
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self._remplir_tableau()

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return
        tableau.clear()
        for produit in self.produits:
            tableau.add_row(
                tronquer(produit["code"], LARGEUR_CODE),
                tronquer(produit["nom"], LARGEUR_NOM),
                texte_stock(produit, getattr(self.app, "icones", None)),
                self.app.api.formater_prix(produit["prix_vente_min"]),
                key=str(produit["id"]),
            )

    def action_retour(self) -> None:
        self.app.pop_screen()
