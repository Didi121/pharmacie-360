"""Modèles Pydantic : validation de tout ce qui entre dans l'API.

Grâce à ces schémas, une donnée invalide est refusée AVANT d'atteindre la
logique métier (FastAPI renvoie automatiquement un statut 422).
"""
from pydantic import BaseModel, Field


class DemandeConnexion(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=128)


class ReponseConnexion(BaseModel):
    jeton: str
    nom_utilisateur: str
    role: str
    modules: list[str] = []
    permissions: list[str] = []
    # Bandeau de licence (SA-20) : None tant qu'aucune clé n'est enregistrée.
    licence: dict | None = None


class DemandeCompte(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(pharmacien|vendeur|caissier|assistant)$")


class DemandeModules(BaseModel):
    """La liste des modules accordés à un compte (définie par l'administrateur)."""
    modules: list[str]


class DemandePermissions(BaseModel):
    """La liste des opérations autorisées à un compte (définie par l'administrateur)."""
    permissions: list[str]


class DemandeActivation(BaseModel):
    actif: bool


class DemandeMotDePasse(BaseModel):
    """Changement de mot de passe par l'utilisateur lui-même."""
    mot_de_passe_actuel: str = Field(min_length=1, max_length=128)
    nouveau_mot_de_passe: str = Field(min_length=8, max_length=128)


class DemandeReinitialisation(BaseModel):
    """Réinitialisation d'un mot de passe par un pharmacien."""
    nouveau_mot_de_passe: str = Field(min_length=8, max_length=128)


class DemandeOfficine(BaseModel):
    """Identité locale de l'officine (SA-01). Aucun secret ici."""
    nom: str = Field(min_length=1, max_length=128)
    ville: str = Field(min_length=1, max_length=128)
    pays: str = Field(default="Bénin", max_length=64)


class DemandeLicence(BaseModel):
    """Clé de licence saisie en clair (HTTPS local) — jamais stockée telle quelle."""
    cle: str = Field(min_length=1, max_length=128)


class DemandeActivationLicence(BaseModel):
    """Seconde saisie de la clé pour activer auprès de la console (SA-09)."""
    cle: str = Field(min_length=1, max_length=128)


class DemandeMedicament(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    nom: str = Field(min_length=1, max_length=128)
    dosage: str = Field(default="", max_length=64)
    forme: str = Field(default="", max_length=64)
    prix_achat_min: int = Field(ge=0)
    prix_vente_min: int = Field(ge=0)
    stock: int = Field(ge=0)
    seuil_alerte: int = Field(default=5, ge=0)
    fournisseur_id: int | None = Field(default=None, gt=0)
    numero_lot: str = Field(default="", max_length=100)
    date_peremption: str = Field(default="", max_length=10)
    liste: str = Field(default="", max_length=12)
    tva_taux: int = Field(default=-1, ge=-1, le=100)
    dci: str = Field(default="", max_length=500)


class DemandeModificationMedicament(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    nom: str | None = Field(default=None, min_length=1, max_length=128)
    dosage: str | None = Field(default=None, max_length=64)
    forme: str | None = Field(default=None, max_length=64)
    prix_achat_min: int | None = Field(default=None, ge=0)
    prix_vente_min: int | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)
    seuil_alerte: int | None = Field(default=None, ge=0)
    fournisseur_id: int | None = Field(default=None, gt=0)
    numero_lot: str | None = Field(default=None, max_length=100)
    date_peremption: str | None = Field(default=None, max_length=10)
    liste: str | None = Field(default=None, max_length=12)
    tva_taux: int | None = Field(default=None, ge=-1, le=100)
    dci: str | None = Field(default=None, max_length=500)


class DemandeReapprovisionnement(BaseModel):
    """Entrée de stock : quantité + traçabilité + prix facultatifs (chantier K).

    prix_achat_min / prix_vente_min / montant_ht_min : absents = « ne pas
    toucher » (le serveur calcule vente = achat × 1,31 si l'achat est saisi
    sans vente, et HT = quantité × achat si le HT n'est pas saisi).
    """
    quantite: int = Field(gt=0)
    numero_lot: str = Field(default="", max_length=100)
    date_peremption: str = Field(default="", max_length=10)
    fournisseur_id: int | None = Field(default=None, gt=0)
    prix_achat_min: int | None = Field(default=None, ge=0)
    prix_vente_min: int | None = Field(default=None, ge=0)
    montant_ht_min: int | None = Field(default=None, ge=0)
    # Chantier P (#43) : None = taux du produit ; -1 = exonéré ligne ;
    # 1..100 = taux explicite. Ne modifie jamais medicaments.tva_taux.
    tva_ligne: int | None = Field(default=None, ge=-1, le=100)


class DemandeOrdonnance(BaseModel):
    """La grille officielle d'une ligne contrôlée (chantier F, issue #16).

    Les champs sont laissés permissifs ici (chaîne vide possible) : la règle
    « une chaîne vide est refusée, message en français » vit dans la logique
    métier (serveur/core/registre.py), qui répond 400 avec un message clair.
    """
    date_prescription: str = Field(default="", max_length=10)
    numero_ordonnance: str = Field(default="", max_length=64)
    prescripteur_nom: str = Field(default="", max_length=128)
    prescripteur_numero: str = Field(default="", max_length=64)
    prescripteur_contact: str = Field(default="", max_length=64)
    prescripteur_qualite: str = Field(default="", max_length=128)
    formation_sanitaire: str = Field(default="", max_length=128)
    patient: str = Field(default="", max_length=256)


class LignePanier(BaseModel):
    medicament_id: int = Field(gt=0)
    quantite: int = Field(gt=0)
    ordonnance: DemandeOrdonnance | None = None


class DemandeVente(BaseModel):
    lignes: list[LignePanier] = Field(min_length=1)
    mode_paiement: str = Field(default="especes", pattern="^(especes|momo|carte)$")
    reference_paiement: str = Field(default="", max_length=100)
    client_nom: str = Field(default="", max_length=128)
    client_telephone: str = Field(default="", max_length=32)


class LigneInventaire(BaseModel):
    medicament_id: int = Field(gt=0)
    stock_reel: int = Field(ge=0)


class DemandeInventaire(BaseModel):
    ajustements: list[LigneInventaire] = Field(min_length=1)


class DemandeQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class DemandeFournisseur(BaseModel):
    nom: str = Field(min_length=1, max_length=128)
    telephone: str = Field(default="", max_length=32)
    email: str = Field(default="", max_length=128)
    ifu_actif: bool = True


class DemandeModificationFournisseur(BaseModel):
    nom: str | None = Field(default=None, min_length=1, max_length=128)
    telephone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=128)
    ifu_actif: bool | None = Field(default=None)


class DemandeClient(BaseModel):
    nom: str = Field(min_length=1, max_length=128)
    telephone: str = Field(default="", max_length=32)


class LigneCommande(BaseModel):
    medicament_id: int = Field(gt=0)
    quantite: int = Field(gt=0)


class DemandeCommande(BaseModel):
    fournisseur_id: int = Field(gt=0)
    lignes: list[LigneCommande] = Field(min_length=1)
    memoriser_fournisseur: bool = False


class DemandeModificationCommande(BaseModel):
    """Modification d'un brouillon : fournisseur et lignes remplacés en bloc."""
    fournisseur_id: int = Field(gt=0)
    lignes: list[LigneCommande] = Field(min_length=1)
    memoriser_fournisseur: bool = False


class DemandeStatutCommande(BaseModel):
    statut: str = Field(pattern="^(brouillon|envoyee|recue)$")


class LigneReception(BaseModel):
    """Une ligne (un lot) de réception, avec les prix facultatifs du chantier K."""
    medicament_id: int = Field(gt=0)
    quantite: int = Field(gt=0)
    numero_lot: str = Field(default="", max_length=100)
    date_peremption: str = Field(default="", max_length=10)
    prix_achat_min: int | None = Field(default=None, ge=0)
    prix_vente_min: int | None = Field(default=None, ge=0)
    montant_ht_min: int | None = Field(default=None, ge=0)
    tva_ligne: int | None = Field(default=None, ge=-1, le=100)


class DemandeReception(BaseModel):
    lignes: list[LigneReception] = Field(min_length=1)


class DemandeOuvertureMaintenance(BaseModel):
    """Ouverture d'un accès maintenance temporaire (SA-16)."""
    motif: str = Field(min_length=10, max_length=500)
    duree_minutes: int = Field(default=60, ge=1, le=120)


class DemandeFermetureMaintenance(BaseModel):
    """Fermeture manuelle : identifiant optionnel (sinon le plus récent ouvert)."""
    id: int | None = Field(default=None, gt=0)


class DemandeConsentement(BaseModel):
    """Accord explicite pour copier une catégorie d'audit (SA-18)."""
    categorie: str = Field(min_length=1, max_length=32)
    duree_jours: int = Field(ge=1, le=30)


class DemandeRevocationConsentement(BaseModel):
    """Révocation immédiate d'une catégorie active."""
    categorie: str = Field(min_length=1, max_length=32)
