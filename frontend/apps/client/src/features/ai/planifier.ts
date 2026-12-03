import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api } from "@voyara/api/axios";
import { endpoints } from "@voyara/api/endpoints";

import type { DemandeVoyage } from "./comprendre";

/** Contrat de `POST /api/ai/planifier/tour` (services/ai/app/dialogue/schemas.py). */
export type FormatQuestion =
  "lieu" | "date" | "curseur" | "compteurs" | "choix_unique" | "choix_multiple" | "texte_libre";

export type ChampDialogue =
  | "destination"
  | "ville_depart"
  | "date_debut"
  | "duree"
  | "voyageurs"
  | "activites"
  | "budget"
  | "deplacement"
  | "cuisine";

export interface EtatDialogue {
  poses: string[];
  formats: string[];
  repondus: string[];
  incompris: string[];
  termine: boolean;
}

export interface Question {
  champ: ChampDialogue;
  format: FormatQuestion;
  variante: 0 | 1;
  texte: string;
  choix: string[];
  bornes: Record<string, number | string>;
  numero: number;
  maximum: number;
  reposee: boolean;
}

export interface ReponseClient {
  champ: ChampDialogue;
  choix?: string[];
  nombre?: number;
  adultes?: number;
  enfants?: number;
  ville?: string;
  date_choisie?: string;
  sans_limite?: boolean;
  texte?: string;
}

export interface LigneRecapitulatif {
  champ: ChampDialogue;
  valeur: unknown;
  par_defaut: boolean;
}

/** La demande complète renvoyée par le serveur (plus de champs que l'aperçu de `comprendre`). */
export type DemandeComplete = DemandeVoyage & Record<string, unknown>;

export interface ReponseTour {
  demande: DemandeComplete;
  etat: EtatDialogue;
  question: Question | null;
  termine: boolean;
  recapitulatif: LigneRecapitulatif[];
  par_defaut: string[];
  methodes: string[];
}

export interface RequeteTour {
  texte?: string;
  destination_choisie?: string;
  demande?: DemandeComplete;
  etat?: EtatDialogue;
  reponse?: ReponseClient;
}

/** Une réponse libre peut passer par le LLM (25 s au plus côté serveur) : même marge que `comprendre`. */
export const DELAI_TOUR_MS = 35_000;
/** Le solveur répond en quelques secondes ; le gateway coupe à 30 s. */
export const DELAI_ITINERAIRE_MS = 35_000;

export const tourApi = (corps: RequeteTour) =>
  api
    .post<ReponseTour>(endpoints.ai.planifierTour, corps, { timeout: DELAI_TOUR_MS })
    .then((r) => r.data);

/** Un tour à la fois : aucun nouvel essai automatique (pas de réponse envoyée deux fois). */
export function useTourDialogue() {
  return useMutation({ mutationFn: tourApi });
}

// ---------------------------------------------------------------- itinéraire (fin du dialogue)

export type TypeEtape =
  "activite" | "repas" | "detente" | "trajet" | "vol" | "transfert" | "location_voiture";
export type Moment = "matin" | "midi" | "apres_midi" | "soir";

/** Postes du budget, dans l'ordre de présentation (services/ai/app/itineraire/modeles.py). */
export const POSTES_BUDGET = [
  "vols",
  "transferts",
  "location_voiture",
  "hebergement",
  "restaurants",
  "activites",
  "deplacements",
] as const;
export type PosteBudget = (typeof POSTES_BUDGET)[number];

export interface EtapeItineraire {
  type: TypeEtape;
  source: string;
  source_id: number | null;
  heure_debut: string;
  duree_min: number;
  cout_estime_dt: number;
  distance_depuis_precedent_km?: number | null;
  raisons?: string[];
  /** Étape 9 : nom et position posés par le serveur à partir des faits connus (absents = inconnus). */
  nom?: string | null;
  latitude?: number | null;
  longitude?: number | null;
}

export interface JourItineraire {
  date: string;
  creneaux: { moment: Moment; etapes: EtapeItineraire[] }[];
}

export interface HebergementRetenu {
  source_id?: number | null;
  titre: string | null;
  prix_nuit: number | null;
  lien: string | null;
  latitude?: number | null;
  longitude?: number | null;
}

export interface OffreTransportRetenue {
  cle: string;
  type: "vol" | "voiture" | "transfert";
  id: number | null;
  nom: string | null;
  numero_vol: string | null;
  depart_le: string | null;
  arrivee_le: string | null;
  prix_total: number | null;
}

export interface ReponseItineraire {
  itineraire: {
    jours: JourItineraire[];
    budget: { total: number; transport_inclus?: boolean } & Partial<Record<PosteBudget, number>>;
    avertissements: string[];
  };
  hebergement: HebergementRetenu | null;
  offres_transport?: OffreTransportRetenue[];
  assoupli: boolean;
}

export const itineraireApi = (demande: DemandeComplete) =>
  api
    .post<ReponseItineraire>(endpoints.ai.itineraire, { demande }, { timeout: DELAI_ITINERAIRE_MS })
    .then((r) => r.data);

export function useItineraire() {
  return useMutation({ mutationFn: itineraireApi });
}

// ---------------------------------------------------------------- lieux (sélecteur de destination)

export interface SuggestionLieu {
  libelle: string;
  ville: string;
  latitude: number;
  longitude: number;
  source: "referentiel" | "photon";
  distance_km: number;
}

export const suggestionsApi = (q: string) =>
  api
    .get<{ suggestions: SuggestionLieu[]; avertissements: string[] }>(
      endpoints.ai.lieux.suggestions,
      {
        params: { q, limite: 8 },
        timeout: 8_000,
      },
    )
    .then((r) => r.data);

export const procheApi = (lat: number, lon: number) =>
  api
    .get<{ ville: SuggestionLieu | null }>(endpoints.ai.lieux.proche, {
      params: { lat, lon },
      timeout: 8_000,
    })
    .then((r) => r.data.ville);

/** Valeur retardée : on n'interroge le serveur qu'une fois la frappe posée (250 ms). */
export function useValeurRetardee<T>(valeur: T, delaiMs = 250): T {
  const [retardee, setRetardee] = useState(valeur);
  useEffect(() => {
    const minuteur = setTimeout(() => setRetardee(valeur), delaiMs);
    return () => clearTimeout(minuteur);
  }, [valeur, delaiMs]);
  return retardee;
}

/** Suggestions pour la saisie (1 caractère suffit pour les villes couvertes ; Photon à partir de 3). */
export function useSuggestionsLieux(saisie: string) {
  const q = useValeurRetardee(saisie.trim());
  return useQuery({
    queryKey: ["ai", "lieux", q],
    queryFn: () => suggestionsApi(q),
    enabled: q.length >= 1,
    staleTime: 5 * 60_000,
    retry: false,
  });
}
