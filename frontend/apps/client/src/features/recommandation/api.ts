import { useMutation } from "@tanstack/react-query";

import { api } from "@voyara/api/axios";
import { endpoints } from "@voyara/api/endpoints";

/** Module 3 du moteur IA (étape 6) : `POST /api/ai/recommander` — Top 5 activités et hébergements
 *  (score explicable, MMR, raisons en fr / en / ar) et Top 3 transport. Aucun LLM sur ce chemin ;
 *  `POST /api/ai/recommander/reformuler` reformule les raisons avec le LLM (facultatif, délai + repli). */

export type LangueRaisons = "fr" | "en" | "ar";
export type Raisons = Record<LangueRaisons, string[]>;

export interface Composante {
  valeur: number | null;
  poids: number;
  contribution: number;
  faits: Record<string, unknown>;
}

export interface Recommandation {
  rang: number;
  source: "activite" | "hebergement";
  source_id: number;
  titre: string;
  ville: string | null;
  type: string | null;
  prix: number | null;
  devise: string;
  lien: string | null;
  score: number;
  composantes: Record<string, Composante>;
  raisons: Raisons;
  rang_recherche: number;
  redondance_mmr: number;
  attributs: Record<string, unknown>;
}

export interface OptionTransport {
  rang: number;
  score: number;
  score_confort: number;
  composantes: Record<string, Composante>;
  raisons: Raisons;
  offre: Record<string, unknown>;
}

export interface RechercheTransportClassee {
  cle: string;
  type: "vol" | "voiture" | "transfert";
  statut: string;
  priorite: "prix" | "confort" | "equilibre";
  avertissement: string | null;
  nb_offres: number;
  options: OptionTransport[];
}

export interface BudgetReco {
  total_dt: number | null;
  transport_dt: number;
  transport_deduit: boolean;
  restant_dt: number | null;
  cible_activite_dt: number | null;
  cible_nuit_dt: number | null;
  nb_personnes: number;
  illimite: boolean;
}

export interface ReponseRecommander {
  requetes: Record<"activites" | "hebergements", string>;
  activites: Recommandation[];
  hebergements: Recommandation[];
  transport: RechercheTransportClassee[];
  budget: BudgetReco;
  meteo: { ville: string; nb_jours: number; jours_pluie: number; temp_max_moyenne: number | null } | null;
  exclus: Record<string, number>;
  nb_candidats: Record<"activites" | "hebergements", number>;
  mode_recherche: string;
  avertissements: string[];
  parametres_version: string;
  latence_ms: number;
}

export interface ReponseReformuler {
  langue: LangueRaisons;
  phrases: string[];
  repli: boolean;
  motif: string | null;
  provider: string | null;
  latence_ms: number;
}

export const langueRaisons = (langue: string): LangueRaisons => (langue === "en" || langue === "ar" ? langue : "fr");

export function useRecommander() {
  return useMutation({
    mutationFn: (demande: Record<string, unknown>) =>
      api
        .post<ReponseRecommander>(endpoints.ai.recommander, { demande, transport: true }, { timeout: 35_000 })
        .then((r) => r.data),
  });
}

export function useReformuler() {
  return useMutation({
    mutationFn: (corps: { langue: LangueRaisons; phrases: string[] }) =>
      api.post<ReponseReformuler>(endpoints.ai.reformuler, corps, { timeout: 35_000 }).then((r) => r.data),
  });
}
