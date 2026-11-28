import { useMutation, useQuery } from "@tanstack/react-query";
import axios from "axios";

import { api } from "@voyara/api/axios";
import { endpoints } from "@voyara/api/endpoints";

/** Page temporaire « LLM test » : module 1 (règles, Ollama seul, hybride) comparé en direct
 *  (services/ai/app/llm_test). Les méthodes LLM tournent en arrière-plan côté serveur : un POST
 *  rend un identifiant, la page interroge l'état toutes les 2 s (le gateway coupe à 30 s). */

export type MethodeLlm = "regles" | "ollama" | "hybride";
export const METHODES_LLM: MethodeLlm[] = ["regles", "ollama", "hybride"];
export type Jeu = "dev" | "test";

type Valeur = unknown;
type Attendu = Record<string, Valeur>;

/** Champs notés par scripts/evaluer_nlu.py, dans le même ordre, lus dans le format « attendu ». */
export const CHAMPS_NLU: { champ: string; lire: (a: Attendu) => Valeur }[] = [
  ...["destination", "autres_villes", "date_debut", "duree_jours", "nb_nuits", "budget_montant",
    "budget_devise", "budget_base", "budget_illimite", "nb_voyageurs", "nb_adultes", "nb_enfants",
    "type_voyage", "preferences", "activites_souhaitees"].map((champ) => ({ champ, lire: (a: Attendu) => a[champ] })),
  ...["niveau_marche_max", "mobilite_reduite"].map((champ) => ({
    champ, lire: (a: Attendu) => (a.contraintes as Attendu | undefined)?.[champ],
  })),
  ...["langue", "ville_depart"].map((champ) => ({ champ, lire: (a: Attendu) => a[champ] })),
  ...["vol", "voiture", "transfert"].map((champ) => ({
    champ, lire: (a: Attendu) => (a.besoins_transport as Attendu | undefined)?.[champ],
  })),
  ...["vol_direct", "boite_auto", "priorite"].map((champ) => ({
    champ, lire: (a: Attendu) => (a.preferences_transport as Attendu | undefined)?.[champ],
  })),
  ...["budget_inclut_transport", "hors_sujet", "champs_manquants"].map((champ) => ({
    champ, lire: (a: Attendu) => a[champ],
  })),
];

/** Valeur vide au sens de l'évaluation : null, liste vide, « indifferent », false — et 0, car en
 *  Python `0 in (None, "indifferent", False)` est vrai (0 == False) : « 0 enfant » compte comme
 *  « rien d'extrait » dans scripts/evaluer_nlu.py. */
export const estVide = (v: Valeur) =>
  v === null || v === undefined || v === false || v === 0 || v === "indifferent" || (Array.isArray(v) && v.length === 0);

export interface Exemple {
  id: string;
  jeu: Jeu;
  langue: string;
  texte: string;
  date_reference: string;
  attendu: Attendu;
}

export interface LigneComparaison {
  champ: string;
  predit: Valeur;
  attendu: Valeur;
  /** null : phrase libre, pas d'attendu connu. */
  juste: boolean | null;
}

export interface ResultatComprendre {
  reponse: {
    methode: "regles" | "hybride" | "llm";
    provider: string;
    latence_ms: number;
    question_clarification: string | null;
    champs_manquants: string[];
    avertissements: string[];
  };
  predit: Attendu;
  repli: boolean;
  au_dela_delai_api: boolean;
  delai_api_s: number;
  comparaison: LigneComparaison[];
  exemple: { id: string; jeu: Jeu } | null;
}

export type EtatTache = "en_attente" | "en_cours" | "termine" | "erreur";

export interface VueTache {
  id: string;
  methode: MethodeLlm;
  etat: EtatTache;
  ecoule_ms: number;
  attente_ms: number;
  resultat: ResultatComprendre | null;
  erreur: string | null;
  delai_s?: number;
}

export const estFinie = (t?: VueTache | null) => t?.etat === "termine" || t?.etat === "erreur";

export interface LigneResultatNlu {
  methode: MethodeLlm;
  jeu: "test" | "test_ech30";
  fichier: string;
  mesure: boolean;
  n?: number | null;
  f1_macro?: number | null;
  ic_macro?: [number, number] | null;
  f1_transport?: number | null;
  ic_transport?: [number, number] | null;
  latence_s?: number | null;
  conditions_api?: { delai_s?: number; depassements?: number; total?: number; f1_macro?: number; f1_transport?: number } | null;
}

export interface ResultatsNlu {
  lignes: LigneResultatNlu[];
  par_champ_ech30: Partial<Record<MethodeLlm, { champ: string; support: number; f1: number | null; dans_macro: boolean }[]>>;
}

export type EtatOllama = "pret" | "chargement" | "erreur" | "injoignable" | "indisponible";

export interface ActivitePropose {
  rang: number;
  titre: string;
  ville: string | null;
  categorie: string | null;
  score: number;
}

export interface ReponseActivites {
  requete: string;
  villes: string[];
  methodes: Partial<Record<"tfidf" | "e5_gele", {
    disponible: boolean;
    en_chargement?: boolean;
    erreur?: boolean;
    latence_ms?: number;
    resultats: ActivitePropose[];
  }>>;
}

/** Champs que la page laisse corriger (même liste que `DemandeEditable` côté serveur). */
export interface DemandeEditable {
  destination: string | null;
  autres_villes: string[];
  duree_jours: number | null;
  budget_montant: number | null;
  nb_voyageurs: number | null;
  nb_adultes: number | null;
  nb_enfants: number | null;
  type_voyage: string | null;
  preferences: string[];
  activites_souhaitees: string[];
  ville_depart: string | null;
  vol: string;
  voiture: string;
  transfert: string;
}

export function demandeEditable(p: Attendu): DemandeEditable {
  const transport = (p.besoins_transport as Attendu | undefined) ?? {};
  const texte = (v: Valeur) => (typeof v === "string" && v ? v : null);
  const entier = (v: Valeur) => (typeof v === "number" ? v : null);
  const liste = (v: Valeur) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  return {
    destination: texte(p.destination),
    autres_villes: liste(p.autres_villes),
    duree_jours: entier(p.duree_jours),
    budget_montant: entier(p.budget_montant),
    nb_voyageurs: entier(p.nb_voyageurs),
    nb_adultes: entier(p.nb_adultes),
    nb_enfants: entier(p.nb_enfants),
    type_voyage: texte(p.type_voyage),
    preferences: liste(p.preferences),
    activites_souhaitees: liste(p.activites_souhaitees),
    ville_depart: texte(p.ville_depart),
    vol: texte(transport.vol) ?? "indifferent",
    voiture: texte(transport.voiture) ?? "indifferent",
    transfert: texte(transport.transfert) ?? "indifferent",
  };
}

export const INTERVALLE_SONDAGE_MS = 2000;

export function useExemplesLlm() {
  return useQuery({
    queryKey: ["llm-test", "exemples"],
    queryFn: () => api.get<Record<Jeu, Exemple[]>>(endpoints.ai.llm.exemples).then((r) => r.data),
    staleTime: Infinity,
  });
}

export function useResultatsLlm() {
  return useQuery({
    queryKey: ["llm-test", "resultats"],
    queryFn: () => api.get<ResultatsNlu>(endpoints.ai.llm.resultats).then((r) => r.data),
    staleTime: Infinity,
  });
}

/** Préchauffage d'Ollama dès l'ouverture de la page, puis état toutes les 5 s tant qu'il charge. */
export function usePrechaufferLlm() {
  return useQuery({
    queryKey: ["llm-test", "prechauffer"],
    queryFn: () =>
      api.post<{ ollama: EtatOllama; modele: string | null }>(endpoints.ai.llm.prechauffer).then((r) => r.data),
    refetchInterval: (q) => (q.state.data?.ollama === "chargement" ? 5000 : false),
    staleTime: Infinity,
    retry: false,
  });
}

export function useLancerComprendre() {
  return useMutation({
    mutationFn: ({ texte, methode }: { texte: string; methode: MethodeLlm }) =>
      api.post<VueTache>(endpoints.ai.llm.comprendre, { texte, methode }).then((r) => r.data),
  });
}

/** État d'un calcul : interrogé toutes les 2 s jusqu'à la fin. */
export function useEtatTache(initiale: VueTache | null) {
  return useQuery({
    queryKey: ["llm-test", "tache", initiale?.id],
    queryFn: () => api.get<VueTache>(endpoints.ai.llm.tache(initiale!.id)).then((r) => r.data),
    enabled: !!initiale && !estFinie(initiale),
    initialData: initiale ?? undefined,
    refetchInterval: (q) => (estFinie(q.state.data) ? false : INTERVALLE_SONDAGE_MS),
    retry: 1,
  });
}

export function useActivitesLlm() {
  return useMutation({
    mutationFn: (demande: DemandeEditable) =>
      api.post<ReponseActivites>(endpoints.ai.llm.activites, demande, { timeout: 120_000 }).then((r) => r.data),
  });
}

export interface Signalement {
  texte: string;
  methode: MethodeLlm;
  sortie: DemandeEditable;
  correction: DemandeEditable;
  commentaire: string | null;
}

export function useSignaler() {
  return useMutation({
    mutationFn: (s: Signalement) =>
      api.post<{ enregistre: boolean; champs_corriges: string[] }>(endpoints.ai.llm.signaler, s).then((r) => r.data),
  });
}

export type CleErreurLlm = "rateLimited" | "unavailable" | "testSet" | "noChange" | "unexpected";

/** Erreur d'appel → clé i18n `llmTest.errors.*`. */
export function cleErreurLlm(error: unknown): CleErreurLlm {
  if (!axios.isAxiosError(error)) return "unexpected";
  const status = error.response?.status ?? 0;
  if (status === 429) return "rateLimited";
  if (status === 409) return "testSet";
  if (status === 422) return "noChange";
  if (status === 0 || status >= 500) return "unavailable";
  return "unexpected";
}
