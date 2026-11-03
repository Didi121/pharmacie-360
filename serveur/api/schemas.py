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


class DemandeCompte(BaseModel):
    nom_utilisateur: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(pharmacien|vendeur|caissier)$")


class DemandeMedicament(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    nom: str = Field(min_length=1, max_length=128)
    dosage: str = Field(default="", max_length=64)
    forme: str = Field(default="", max_length=64)
    prix_achat_min: int = Field(ge=0)
    prix_vente_min: int = Field(ge=0)
    stock: int = Field(ge=0)
    seuil_alerte: int = Field(default=5, ge=0)


class DemandeModificationMedicament(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    nom: str | None = Field(default=None, min_length=1, max_length=128)
    dosage: str | None = Field(default=None, max_length=64)
    forme: str | None = Field(default=None, max_length=64)
    prix_achat_min: int | None = Field(default=None, ge=0)
    prix_vente_min: int | None = Field(default=None, ge=0)
    stock: int | None = Field(default=None, ge=0)
    seuil_alerte: int | None = Field(default=None, ge=0)


class DemandeReapprovisionnement(BaseModel):
    quantite: int = Field(gt=0)


class LignePanier(BaseModel):
    medicament_id: int = Field(gt=0)
    quantite: int = Field(gt=0)


class DemandeVente(BaseModel):
    lignes: list[LignePanier] = Field(min_length=1)


class DemandeQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class LigneInventaire(BaseModel):
    medicament_id: int = Field(gt=0)
    stock_reel: int = Field(ge=0)


class DemandeInventaire(BaseModel):
    ajustements: list[LigneInventaire] = Field(min_length=1)
