"""Promotions datées des offres (collecte, lot 3).

Une promotion est un triplet `prix_promo` / `promo_debut` / `promo_fin`. Elle n'est
active qu'entre ses deux dates (bornes incluses) : le prix affiché est calculé à la
lecture, si bien que le prix normal revient **seul** le lendemain de `promo_fin`,
sans tâche planifiée. (La tâche d'expiration du lot 1 efface ensuite les colonnes
échues ; elle n'est pas nécessaire à l'affichage.)
"""

from datetime import date
from typing import Protocol

from pydantic import BaseModel, Field, model_validator


class AvecPromo(Protocol):
    prix_promo: float | None
    promo_debut: date | None
    promo_fin: date | None


def promo_active(offre: AvecPromo, aujourd_hui: date | None = None) -> bool:
    if offre.prix_promo is None or offre.promo_debut is None or offre.promo_fin is None:
        return False
    jour = aujourd_hui or date.today()
    return offre.promo_debut <= jour <= offre.promo_fin


def prix_actuel(offre: AvecPromo, prix_normal: float, aujourd_hui: date | None = None) -> float:
    return float(offre.prix_promo) if promo_active(offre, aujourd_hui) else float(prix_normal)


def verifier_promo(
    prix_normal: float | None,
    prix_promo: float | None,
    debut: date | None,
    fin: date | None,
) -> list[str]:
    """Règles d'une promotion, partagées par le formulaire, l'import et l'API.

    Renvoie la liste des erreurs (messages en français, vide si tout va bien).
    Une promo est « tout ou rien » : les trois champs ensemble, ou aucun."""
    renseignes = [v is not None for v in (prix_promo, debut, fin)]
    if not any(renseignes):
        return []
    if not all(renseignes):
        return ["une promotion demande un prix promo, une date de début et une date de fin"]
    erreurs = []
    if prix_promo <= 0:
        erreurs.append("le prix promo doit être supérieur à 0")
    elif prix_normal is not None and prix_promo >= prix_normal:
        erreurs.append("le prix promo doit être inférieur au prix normal")
    if fin < debut:
        erreurs.append("date de fin de promo avant la date de début")
    return erreurs


class PromoIn(BaseModel):
    """Corps de `PATCH /prestataire/{activities|stays}/{id}/promo`.
    Les trois champs à `null` retirent la promotion."""

    prix_promo: float | None = Field(default=None, gt=0)
    promo_debut: date | None = None
    promo_fin: date | None = None

    @model_validator(mode="after")
    def _coherence(self):
        erreurs = verifier_promo(None, self.prix_promo, self.promo_debut, self.promo_fin)
        if erreurs:
            raise ValueError(" ; ".join(erreurs))
        return self
