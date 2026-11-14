"""Écran ventes : historique, factures internes, détail et annulation.

Réservé au module « ventes » (pharmacien). L'annulation passe par le serveur,
qui crée un avoir et restaure le stock : le terminal ne fait qu'afficher et
transmettre, jamais de calcul de stock local.
"""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Static

from ..api_client import ErreurApi
from ..widgets.chrome import EcranAvecChrome
from ..widgets.confirmation import Confirmation
from ..widgets.icones import etiquette_app, suffixe_app

PAIEMENTS: dict[str, str] = {
    "especes": "espèces",
    "momo": "MoMo",
    "carte": "carte",
}


def _date_courte(valeur: object) -> str:
    if not valeur:
        return ""
    return str(valeur).replace("T", " ")[:16]


class EcranVentes(EcranAvecChrome):
    """L'historique des ventes, la plus récente en premier."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-ventes")
        self.ventes: list[dict] = []
        self.selection: str | None = None

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(
                etiquette_app(self.app, "facture", "Ventes et factures"), id="titre"
            )
            yield Static(
                "Historique des ventes (100 dernières). Sélectionnez une ligne "
                "pour voir le détail et la facture interne.",
                id="sous-titre",
            )
            with Horizontal():
                yield Button(
                    etiquette_app(self.app, "rafraichir", "Rafraîchir"),
                    id="rafraichir",
                )
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")
            yield DataTable(id="tableau")
            yield Static(
                "Sélectionnez une vente pour afficher son détail.", id="detail"
            )
            yield Static("", id="etat")
            if "annuler_vente" in getattr(self.app.api, "permissions", []):
                yield Button(
                    etiquette_app(self.app, "annuler", "Annuler la vente sélectionnée"),
                    variant="warning",
                    id="annuler",
                )

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns(
            "Date", "Facture", "Client", "Vendeur", "Paiement", "Total", "Statut"
        )
        tableau.cursor_type = "row"
        self.charger()

    @work(exclusive=True)
    async def charger(self) -> None:
        try:
            self.ventes = await self.app.api.lister_ventes()
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        self._remplir_tableau()
        self._maj("#etat", f"{len(self.ventes)} vente(s) affichée(s)")

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for vente in self.ventes:
            tableau.add_row(
                _date_courte(vente.get("cree_le")),
                vente.get("facture_numero") or "—",
                vente.get("client_nom") or "—",
                vente.get("vendeur") or "—",
                PAIEMENTS.get(vente.get("mode_paiement", ""), vente.get("mode_paiement", "")),
                self.app.api.formater_prix(vente["total_min"]),
                "annulée" if vente.get("statut") == "annulee" else "validée",
                key=str(vente["id"]),
            )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None
        if self.selection is not None:
            self.charger_detail(int(self.selection))

    @work(exclusive=True)
    async def charger_detail(self, vente_id: int) -> None:
        try:
            vente = await self.app.api.obtenir_vente(vente_id)
        except ErreurApi as exc:
            self._maj("#detail", etiquette_app(self.app, "erreur", str(exc)))
            return
        if self.selection != str(vente_id):
            return  # une autre ligne a été sélectionnée entre-temps
        self._maj("#detail", self._texte_detail(vente))

    def _texte_detail(self, vente: dict) -> str:
        lignes = []
        for ligne in vente.get("lignes", []):
            lignes.append(
                f"  {ligne['code']}  {ligne['nom']} × {ligne['quantite']} — "
                f"{self.app.api.formater_prix(ligne['prix_unitaire_min'] * ligne['quantite'])}"
            )
        entete = (
            f"Vente n°{vente['id']} — {vente.get('facture_numero') or 'sans facture'}"
            f" — {_date_courte(vente.get('cree_le'))}"
        )
        pied = [
            f"Client : {vente.get('client_nom') or '—'}",
            f"Vendeur : {vente.get('vendeur') or '—'}",
            f"Paiement : {PAIEMENTS.get(vente.get('mode_paiement', ''), vente.get('mode_paiement', ''))}",
            f"Total TTC : {self.app.api.formater_prix(vente['total_min'])}",
        ]
        if vente.get("tva_min") is not None:
            pied.append(f"TVA : {self.app.api.formater_prix(vente['tva_min'])}")
        if vente.get("avoir_numero"):
            pied.append(f"Avoir : {vente['avoir_numero']}")
        return "\n".join([entete, *lignes, *pied])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "rafraichir":
            self.charger()
        elif event.button.id == "annuler":
            self._demander_annulation()
        elif event.button.id == "retour":
            self.app.pop_screen()

    def _demander_annulation(self) -> None:
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une vente.", severity="warning")
            return
        vente_id = int(self.selection)
        self.app.push_screen(
            Confirmation(
                "Annuler cette vente ? Le stock sera restauré et un avoir créé ; "
                "la vente reste tracée dans l'historique.",
                titre="Annuler la vente",
            ),
            callback=lambda confirme: (
                self._annuler(vente_id) if confirme else None
            ),
        )

    @work
    async def _annuler(self, vente_id: int) -> None:
        try:
            vente = await self.app.api.annuler_vente(vente_id)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        avoir = vente.get("avoir_numero") or "avoir créé"
        self.app.notify(
            suffixe_app(self.app, "ok", f"Vente n°{vente_id} annulée — {avoir}"),
            severity="information",
        )
        self.charger()

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
