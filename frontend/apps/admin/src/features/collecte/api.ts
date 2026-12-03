import { api } from "@voyara/api/axios";

/**
 * Collecte des offres (2e source de données) : routes admin du socle de collecte (lot 1, Ons),
 * `services/catalog/app/collecte/routes.py`, sous `/api/v1/collecte` (JWT admin). Les noms de champs
 * sont ceux des tables `sources_donnees`, `collectes` et `offres_importees`.
 */

export type Canal = "partenaire" | "api" | "scraping";
export type Confiance = "auto" | "manuelle";
export type StatutCollecte = "en_cours" | "ok" | "erreur";
export type EtatOffre = "en_attente" | "publiee" | "rejetee" | "doublon";
export type TypeOffre = "sejour" | "vol" | "voiture" | "transfert" | "activite";

export interface Source {
  id: number;
  nom: string;
  canal: Canal;
  url: string | null;
  prestataire_id: number | null;
  /** Configuration du connecteur, sans secret : seulement le NOM de la variable d'une clé (`cle_env`). */
  configuration: Record<string, unknown>;
  /** Minutes entre deux passages (15 min à 7 jours). */
  frequence_min: number;
  /** Référence de l'accord écrit (courriel archivé) ou CGU relues et datées. */
  preuve_autorisation: string | null;
  /** Date de l'accord (AAAA-MM-JJ) ; sans elle, une source de scraping n'a pas d'accord établi. */
  autorisation_le: string | null;
  actif: boolean;
  confiance: Confiance;
  dernier_passage: string | null;
  prochain_passage: string | null;
  cree_le: string;
}

export interface SourceInput {
  nom: string;
  canal: Canal;
  url: string | null;
  prestataire_id: number | null;
  configuration: Record<string, unknown>;
  frequence_min: number;
  preuve_autorisation: string | null;
  autorisation_le: string | null;
  actif: boolean;
  confiance: Confiance;
}

export type SourceModification = Partial<
  Pick<
    SourceInput,
    | "url"
    | "configuration"
    | "frequence_min"
    | "preuve_autorisation"
    | "autorisation_le"
    | "actif"
    | "confiance"
  >
>;

export interface Collecte {
  id: number;
  source_id: number;
  debut: string;
  fin: string | null;
  statut: StatutCollecte;
  lues: number;
  creees: number;
  mises_a_jour: number;
  en_attente: number;
  rejetees: number;
  doublons: number;
  expirees: number;
  erreur: string | null;
}

/** Offre telle que normalisée par le pipeline (contrat `OffreNormalisee`). */
export interface OffreNormalisee {
  type_offre: TypeOffre;
  source_id: number;
  ref_externe: string;
  source_url: string | null;
  titre: string;
  ville: string | null;
  prix_dt: number;
  prix_promo_dt: number | null;
  promo_debut: string | null;
  promo_fin: string | null;
  valide_jusqu_au: string | null;
  details: Record<string, unknown>;
  collecte_le: string;
}

export interface OffreImportee {
  id: number;
  source_id: number;
  collecte_id: number | null;
  type_offre: TypeOffre;
  ref_externe: string;
  etat: EtatOffre;
  motif_rejet: string | null;
  offre_id: number | null;
  titre: string | null;
  prix_dt: number | null;
  source_url: string | null;
  collecte_le: string | null;
  donnees: OffreNormalisee;
  maj_le: string;
}

const BASE = "/api/v1/collecte";

export const collecteApi = {
  sources: () => api.get<Source[]>(`${BASE}/sources`).then((r) => r.data),
  createSource: (payload: SourceInput) =>
    api.post<Source>(`${BASE}/sources`, payload).then((r) => r.data),
  updateSource: (id: number, payload: SourceModification) =>
    api.patch<Source>(`${BASE}/sources/${id}`, payload).then((r) => r.data),
  /** Lance la collecte tout de suite et renvoie son compte rendu (même chemin que la collecte planifiée). */
  run: (id: number) => api.post<Collecte>(`${BASE}/sources/${id}/lancer`).then((r) => r.data),

  collectes: (sourceId?: number) =>
    api
      .get<Collecte[]>(`${BASE}/collectes`, { params: { source_id: sourceId } })
      .then((r) => r.data),

  queue: (etat: EtatOffre) =>
    api.get<OffreImportee[]>(`${BASE}/offres-importees`, { params: { etat } }).then((r) => r.data),
  approve: (id: number) =>
    api.post<OffreImportee>(`${BASE}/offres-importees/${id}/valider`).then((r) => r.data),
  reject: (id: number, motif: string) =>
    api
      .post<OffreImportee>(`${BASE}/offres-importees/${id}/rejeter`, { motif })
      .then((r) => r.data),
};

/** Durée d'une collecte en secondes (une décimale), `null` si elle tourne encore. */
export function dureeSecondes(collecte: Pick<Collecte, "debut" | "fin">): number | null {
  if (!collecte.fin) return null;
  const ms = new Date(collecte.fin).getTime() - new Date(collecte.debut).getTime();
  return Math.max(0, Math.round(ms / 100) / 10);
}

/** État de l'autorisation d'une source (plan de collecte §2, règle 1).
 *  - `non_requise` : canal partenaire ou API (contrat ou clé officielle) ;
 *  - `accord` : scraping avec une preuve ET une date d'accord ;
 *  - `en_attente` : une mention existe (ex. « EN ATTENTE… », CGU relues) mais aucune date d'accord ;
 *  - `absente` : scraping sans rien. */
export type Autorisation = "non_requise" | "accord" | "en_attente" | "absente";

export function autorisation(
  source: Pick<Source, "canal" | "preuve_autorisation" | "autorisation_le">,
): Autorisation {
  if (source.canal !== "scraping") return "non_requise";
  const preuve = (source.preuve_autorisation ?? "").trim();
  if (preuve && source.autorisation_le) return "accord";
  return preuve ? "en_attente" : "absente";
}

/** Une source de scraping ne s'active qu'avec un accord daté ; la désactiver reste toujours possible. */
export function peutActiver(
  source: Pick<Source, "canal" | "preuve_autorisation" | "autorisation_le">,
): boolean {
  const a = autorisation(source);
  return a === "non_requise" || a === "accord";
}

/** Les sources partenaires reçoivent leurs offres (import, API du prestataire) : rien à aller chercher. */
export const estPlanifiable = (source: Pick<Source, "canal">) => source.canal !== "partenaire";

export type UniteFrequence = "jours" | "heures" | "minutes";

/** Fréquence en minutes → la plus grande unité exacte (1440 → 1 jour, 360 → 6 heures).
 *  Le libellé est traduit par l'interface (`admin.collecte.units.*`). */
export function decomposerFrequence(minutes: number): { valeur: number; unite: UniteFrequence } {
  if (minutes % 1440 === 0) return { valeur: minutes / 1440, unite: "jours" };
  if (minutes % 60 === 0) return { valeur: minutes / 60, unite: "heures" };
  return { valeur: minutes, unite: "minutes" };
}

/** Choix proposés (minutes), dans les bornes du serveur (15 min à 7 jours). */
export const FREQUENCES = [60, 360, 720, 1440, 10080];

/** Choix proposés + la valeur actuelle si elle n'en fait pas partie (saisie par API ou script). */
export function frequencesProposees(actuelle?: number): number[] {
  return actuelle && !FREQUENCES.includes(actuelle)
    ? [...FREQUENCES, actuelle].sort((a, b) => a - b)
    : FREQUENCES;
}

/** Texte JSON de la configuration → objet ; `null` si ce n'est pas un objet JSON. */
export function lireConfiguration(texte: string): Record<string, unknown> | null {
  if (!texte.trim()) return {};
  try {
    const valeur: unknown = JSON.parse(texte);
    return valeur && typeof valeur === "object" && !Array.isArray(valeur)
      ? (valeur as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}
