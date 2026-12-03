"""Collecte des offres (2e source de données) : contrat commun du lot 1 (plan-collecte-offres.pdf)."""

from app.collecte.contrat import (
    Canal,
    Connecteur,
    OffreNormalisee,
    SourceDonnees,
    SourceDonneesSimple,
    TypeOffre,
)

__all__ = ["Canal", "Connecteur", "OffreNormalisee", "SourceDonnees", "SourceDonneesSimple", "TypeOffre"]
