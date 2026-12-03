from datetime import date, time

from pydantic import BaseModel, ConfigDict, computed_field

from app import promotions


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CategoryRead(ORMModel):
    id: int
    nom: str
    nom_en: str | None = None
    nom_ar: str | None = None


class ActivityRead(ORMModel):
    id: int
    titre: str
    description: str
    titre_en: str | None = None
    titre_ar: str | None = None
    description_en: str | None = None
    description_ar: str | None = None
    prix: float
    duree: int
    localisation: str
    latitude: float | None = None
    longitude: float | None = None
    photos: str | None = None
    category_id: int
    category: CategoryRead | None = None
    statut: str = "publiee"
    # Promotion datée (collecte, lot 3) : active seulement entre ses deux dates, prix normal ensuite.
    prix_promo: float | None = None
    promo_debut: date | None = None
    promo_fin: date | None = None

    @computed_field
    @property
    def promo_active(self) -> bool:
        return promotions.promo_active(self)

    @computed_field
    @property
    def prix_actuel(self) -> float:
        """Prix du jour, promotion en cours comprise."""
        return promotions.prix_actuel(self, self.prix)


class AvailabilityRead(ORMModel):
    id: int
    activity_id: int
    date: date
    heure: time
    places_disponibles: int
    # Capacité d'origine : permet au client d'afficher « 6 places sur 8 ».
    places_totales: int = 0
