"""Écran commandes fournisseurs : suggestions, brouillon, envoi, réception.

Le parcours suit le serveur, qui reste l'autorité :
suggestions → brouillon (modifiable) → envoyée → réception (le stock n'entre
qu'à la réception, avec un lot et une date de péremption par ligne).
"""
from __future__ import annotations

import asyncio

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Input, Select, Static

from ..api_client import ErreurApi
from ..widgets.chrome import EcranAvecChrome
from ..widgets.confirmation import Confirmation
from ..widgets.icones import etiquette_app, suffixe_app

STATUTS_LIBELLES: dict[str, str] = {
    "brouillon": "brouillon",
    "envoyee": "envoyée",
    "recue": "reçue",
}


def _date_courte(valeur: object) -> str:
    """Une date ISO lisible dans un tableau (« 2026-11-11T08:30 » → « 2026-11-11 08:30 »)."""
    if not valeur:
        return ""
    return str(valeur).replace("T", " ")[:16]


class EcranCommandes(EcranAvecChrome):
    """Commandes fournisseurs : liste, création depuis les suggestions, envoi, réception."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-commandes")
        self.commandes: list[dict] = []
        self.fournisseurs: list[dict] = []
        self.suggestions: list[dict] = []
        self.selection: str | None = None
        self.detail: dict | None = None

    def composer(self) -> ComposeResult:
        permissions = getattr(self.app.api, "permissions", [])
        with Vertical(id="conteneur"):
            yield Static(
                etiquette_app(self.app, "commande", "Commandes fournisseurs"),
                id="titre",
            )
            yield Static(
                "Choisissez un grossiste puis « Créer le brouillon » : les "
                "quantités suggérées forment la commande. Le stock n'entre "
                "qu'à la réception, avec le lot et la péremption.",
                id="sous-titre",
            )
            with Horizontal():
                yield Select(
                    options=[("Chargement…", "0")],
                    prompt="Fournisseur des suggestions",
                    id="fournisseur",
                    allow_blank=True,
                )
                if "creer_commande" in permissions:
                    yield Button(
                        etiquette_app(self.app, "ajouter", "Créer le brouillon"),
                        variant="primary",
                        id="nouvelle",
                    )
                yield Button(
                    etiquette_app(self.app, "rafraichir", "Rafraîchir"),
                    id="rafraichir",
                )
            yield DataTable(id="tableau")
            yield Static(
                "Sélectionnez une commande pour voir ses lignes.", id="detail"
            )
            yield Static("", id="etat")
            with Horizontal():
                if "envoyer_commande" in permissions:
                    yield Button(
                        etiquette_app(self.app, "envoyer", "Envoyer"),
                        id="envoyer",
                    )
                if "recevoir_commande" in permissions:
                    yield Button(
                        etiquette_app(self.app, "reception", "Réceptionner"),
                        variant="success",
                        id="receptionner",
                    )
                if "creer_commande" in permissions:
                    yield Button(
                        etiquette_app(self.app, "supprimer", "Supprimer"),
                        id="supprimer",
                    )
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("N°", "Statut", "Fournisseur", "Lignes", "Articles", "Créée")
        tableau.cursor_type = "row"
        self.charger()

    def on_screen_resume(self) -> None:
        """Au retour d'une réception (ou d'une confirmation), les chiffres ont bougé."""
        if self.commandes:
            self.charger()

    # --- Chargement -------------------------------------------------------

    @work(exclusive=True)
    async def charger(self) -> None:
        try:
            commandes, fournisseurs, suggestions = await asyncio.gather(
                self.app.api.lister_commandes(),
                self.app.api.lister_fournisseurs(),
                self.app.api.suggestions_commande(),
            )
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        self.commandes = commandes
        self.fournisseurs = fournisseurs
        self.suggestions = suggestions
        self._remplir_fournisseurs()
        self._remplir_tableau()
        self._maj(
            "#etat",
            f"{len(self.commandes)} commande(s) · "
            f"{len(self.suggestions)} article(s) à réapprovisionner",
        )

    def _remplir_fournisseurs(self) -> None:
        """Un choix par grossiste, avec le nombre de suggestions qui le concernent."""
        try:
            select = self.query_one("#fournisseur", Select)
        except NoMatches:
            return
        compte: dict[int, int] = {}
        for suggestion in self.suggestions:
            identifiant = suggestion.get("fournisseur_id")
            if identifiant is not None:
                compte[int(identifiant)] = compte.get(int(identifiant), 0) + 1
        options = [
            (f"{fournisseur['nom']} ({compte.get(int(fournisseur['id']), 0)})",
             str(fournisseur["id"]))
            for fournisseur in self.fournisseurs
        ]
        if not options:
            options = [("Aucun fournisseur", "0")]
        ancienne = select.value
        select.set_options(options)
        valeurs = {valeur for _, valeur in options}
        if ancienne not in valeurs:
            # Select.clear() remet « aucun choix » (Select.NULL avec
            # Textual 8) ; forcer Select.BLANK (False) est refusé par la
            # validation de valeur de Textual.
            select.clear()

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for commande in self.commandes:
            statut = STATUTS_LIBELLES.get(commande["statut"], commande["statut"])
            if commande.get("en_retard"):
                statut = f"{statut} · à relancer"
            tableau.add_row(
                f"n°{commande['id']}",
                statut,
                commande["fournisseur_nom"],
                str(commande["nb_lignes"]),
                str(commande["nb_articles"]),
                _date_courte(commande.get("cree_le")),
                key=str(commande["id"]),
            )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None
        if self.selection is not None:
            self.charger_detail(int(self.selection))

    @work(exclusive=True)
    async def charger_detail(self, commande_id: int) -> None:
        try:
            commande = await self.app.api.obtenir_commande(commande_id)
        except ErreurApi as exc:
            self._maj("#detail", etiquette_app(self.app, "erreur", str(exc)))
            return
        if self.selection != str(commande_id):
            return  # une autre ligne a été sélectionnée entre-temps
        self.detail = commande
        self._maj("#detail", self._texte_detail(commande))

    @staticmethod
    def _texte_detail(commande: dict) -> str:
        statut = STATUTS_LIBELLES.get(commande["statut"], commande["statut"])
        entete = (
            f"n°{commande['id']} — {statut} — {commande['fournisseur_nom']}"
            f"   créée {_date_courte(commande.get('cree_le'))}"
        )
        if commande.get("envoye_le"):
            entete += f"   envoyée {_date_courte(commande['envoye_le'])}"
        lignes = [
            f"  {ligne['code']}  {ligne['nom']} × {ligne['quantite']}"
            for ligne in commande.get("lignes", [])
        ]
        return "\n".join([entete, *lignes])

    # --- Actions ----------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "nouvelle":
            self._nouvelle_commande()
        elif identifiant == "rafraichir":
            self.charger()
        elif identifiant == "envoyer":
            self._envoyer()
        elif identifiant == "receptionner":
            self._receptionner()
        elif identifiant == "supprimer":
            self._demander_suppression()
        elif identifiant == "retour":
            self.app.pop_screen()

    def _identifiant_selectionne(self) -> int | None:
        if self.selection is None:
            self.app.notify(
                "Sélectionnez d'abord une commande du tableau.", severity="warning"
            )
            return None
        return int(self.selection)

    def _nouvelle_commande(self) -> None:
        try:
            valeur = self.query_one("#fournisseur", Select).value
        except NoMatches:
            return
        if valeur in (None, Select.NULL, "", "0"):
            self.app.notify("Choisissez d'abord un fournisseur.", severity="warning")
            return
        fournisseur_id = int(valeur)
        # Les articles sans fournisseur habituel sont inclus : le grossiste
        # choisi pour la commande est justement celui qui les livrera.
        lignes = [
            {"medicament_id": suggestion["medicament_id"],
             "quantite": suggestion["a_commander"]}
            for suggestion in self.suggestions
            if suggestion.get("fournisseur_id") in (None, fournisseur_id)
        ]
        if not lignes:
            self.app.notify(
                "Aucune suggestion pour ce fournisseur.", severity="warning"
            )
            return
        self._creer(fournisseur_id, lignes)

    @work
    async def _creer(self, fournisseur_id: int, lignes: list[dict]) -> None:
        try:
            commande = await self.app.api.creer_commande(fournisseur_id, lignes)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(
                self.app, "ok",
                f"Brouillon n°{commande['id']} créé ({len(lignes)} ligne(s))",
            ),
            severity="information",
        )
        self.charger()

    @work
    async def _envoyer(self) -> None:
        commande_id = self._identifiant_selectionne()
        if commande_id is None:
            return
        try:
            commande = await self.app.api.envoyer_commande(commande_id)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(self.app, "ok", f"Commande n°{commande['id']} envoyée"),
            severity="information",
        )
        self.charger()

    @work
    async def _receptionner(self) -> None:
        commande_id = self._identifiant_selectionne()
        if commande_id is None:
            return
        try:
            if self.detail is not None and int(self.detail["id"]) == commande_id:
                commande = self.detail
            else:
                commande = await self.app.api.obtenir_commande(commande_id)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        if commande["statut"] != "envoyee":
            self.app.notify(
                "Seule une commande envoyée peut être réceptionnée.",
                severity="warning",
            )
            return
        self.app.push_screen(EcranReceptionCommande(commande))

    def _demander_suppression(self) -> None:
        commande_id = self._identifiant_selectionne()
        if commande_id is None:
            return
        self.app.push_screen(
            Confirmation(
                f"Supprimer définitivement le brouillon n°{commande_id} ?",
                titre="Supprimer la commande",
            ),
            callback=lambda confirme: (
                self._supprimer(commande_id) if confirme else None
            ),
        )

    @work
    async def _supprimer(self, commande_id: int) -> None:
        try:
            await self.app.api.supprimer_commande(commande_id)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.selection = None
        self.detail = None
        self.app.notify(
            suffixe_app(self.app, "ok", f"Commande n°{commande_id} supprimée"),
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


class EcranReceptionCommande(EcranAvecChrome):
    """Réception : lot et péremption par ligne, puis entrée en stock."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self, commande: dict) -> None:
        super().__init__(classes="module-reception")
        self.commande = commande
        self.lignes: list[dict] = [dict(ligne) for ligne in commande.get("lignes", [])]
        # medicament_id -> {"numero_lot": str, "date_peremption": str}
        self.lots: dict[int, dict] = {}
        self.selection: str | None = None

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(
                etiquette_app(
                    self.app, "reception",
                    f"Réception de la commande n°{self.commande['id']}",
                ),
                id="titre",
            )
            yield Static(
                f"Fournisseur : {self.commande['fournisseur_nom']} — "
                "chaque ligne reçoit son numéro de lot et sa date de péremption. "
                "Les quantités commandées entrent en stock.",
                id="sous-titre",
            )
            yield DataTable(id="tableau")
            with Horizontal():
                yield Input(placeholder="N° de lot", id="lot")
                yield Input(placeholder="Péremption AAAA-MM-JJ", id="peremption")
                yield Button(
                    etiquette_app(self.app, "enregistrer", "Appliquer à la ligne"),
                    id="appliquer",
                )
            yield Static("", id="etat")
            with Horizontal():
                yield Button(
                    etiquette_app(self.app, "valider", "Réceptionner tout"),
                    variant="success",
                    id="receptionner",
                )
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("Code", "Nom", "Quantité", "Lot", "Péremption")
        tableau.cursor_type = "row"
        self._remplir_tableau()

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return
        tableau.clear()
        for ligne in self.lignes:
            lot = self.lots.get(int(ligne["medicament_id"]), {})
            tableau.add_row(
                ligne["code"],
                ligne["nom"],
                str(ligne["quantite"]),
                lot.get("numero_lot", ""),
                lot.get("date_peremption", ""),
                key=str(ligne["medicament_id"]),
            )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None
        if self.selection is None:
            return
        lot = self.lots.get(int(self.selection), {})
        try:
            self.query_one("#lot", Input).value = lot.get("numero_lot", "")
            self.query_one("#peremption", Input).value = lot.get(
                "date_peremption", ""
            )
        except NoMatches:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "appliquer":
            self._appliquer()
        elif event.button.id == "receptionner":
            self._receptionner()
        elif event.button.id == "retour":
            self.app.pop_screen()

    def _appliquer(self) -> None:
        if self.selection is None:
            self.app.notify(
                "Sélectionnez d'abord une ligne du tableau.", severity="warning"
            )
            return
        try:
            lot = self.query_one("#lot", Input).value.strip()
            peremption = self.query_one("#peremption", Input).value.strip()
        except NoMatches:
            return
        if not lot or not peremption:
            self.app.notify(
                "Renseignez le n° de lot et la date de péremption.", severity="warning"
            )
            return
        self.lots[int(self.selection)] = {
            "numero_lot": lot,
            "date_peremption": peremption,
        }
        self._remplir_tableau()
        self._maj("#etat", f"Ligne {self.selection} prête (lot {lot}).")

    @work
    async def _receptionner(self) -> None:
        manquantes = [
            ligne["nom"] for ligne in self.lignes
            if not self.lots.get(int(ligne["medicament_id"]))
        ]
        if manquantes:
            self.app.notify(
                "Lot et péremption manquants pour : " + ", ".join(manquantes),
                severity="error",
            )
            return
        lignes = [
            {
                "medicament_id": ligne["medicament_id"],
                "quantite": ligne["quantite"],
                "numero_lot": self.lots[int(ligne["medicament_id"])]["numero_lot"],
                "date_peremption": self.lots[int(ligne["medicament_id"])][
                    "date_peremption"
                ],
            }
            for ligne in self.lignes
        ]
        try:
            await self.app.api.receptionner_commande(
                int(self.commande["id"]), lignes
            )
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(
                self.app, "ok",
                f"Commande n°{self.commande['id']} réceptionnée : "
                f"{len(lignes)} ligne(s) en stock",
            ),
            severity="information",
        )
        self.app.pop_screen()

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
