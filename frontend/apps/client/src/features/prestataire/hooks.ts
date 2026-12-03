import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@voyara/api/axios";
import { endpoints } from "@voyara/api/endpoints";

import type { Activity } from "@/features/catalog/api";

export type Statut = "en_attente" | "publiee" | "refusee";

export type ProviderActivity = Activity & { statut: Statut; ref_externe?: string | null };

/** Une offre envoyée par import, formulaire ou API, telle que la voit la file du lot 1. */
export type EtatOffreEnvoyee = "en_attente" | "publiee" | "rejetee" | "doublon";

export interface OffreEnvoyee {
  id: number;
  type_offre: "sejour" | "activite";
  ref_externe: string;
  etat: EtatOffreEnvoyee;
  motif_rejet: string | null;
  offre_id: number | null;
  titre: string | null;
  prix_dt: number | null;
  prix_promo_dt: number | null;
  promo_debut: string | null;
  promo_fin: string | null;
  maj_le: string;
}

/** Une ligne d'offre au format de l'import (mêmes colonnes que le modèle CSV). */
export type LigneOffre = Record<string, string | number | null>;

export interface ActivityInput {
  titre: string;
  description: string;
  prix: number;
  duree: number;
  localisation: string;
  category_id: number;
}

/** Les trois champs ensemble, ou les trois à `null` pour retirer la promo. */
export interface PromoInput {
  prix_promo: number | null;
  promo_debut: string | null;
  promo_fin: string | null;
}

/** Promotion modifiable ici : activités du prestataire (ses séjours se mettent à jour par import ou API). */
export type OfferKind = "activity";

/** Rapport d'import (fichier ou API) — voir `RapportImport` côté catalog. */
export interface ImportError {
  ligne: number;
  ref_externe: string | null;
  messages: string[];
}

export interface ImportReport {
  lues: number;
  /** Publiées tout de suite (prestataire en confiance « auto »). */
  creees: number;
  /** Offres déjà validées, mises à jour (prix, promo). */
  mises_a_jour: number;
  /** Nouvelles offres, en attente de validation par l'équipe Voyara. */
  en_attente: number;
  rejetees: number;
  doublons: number;
  erreurs: ImportError[];
}

/** Offres prises en compte par un envoi (le reste figure dans `erreurs`). */
export const acceptees = (r: ImportReport) => r.creees + r.mises_a_jour + r.en_attente;

export interface ApiKey {
  id: number;
  nom: string;
  prefixe: string;
  cree_le: string;
  derniere_utilisation: string | null;
  revoquee_le: string | null;
}

/** Réponse de création : la clé en clair n'est renvoyée qu'à cette occasion. */
export type CreatedApiKey = ApiKey & { cle: string };

export const prestataireKeys = {
  activities: ["prestataire", "activities"] as const,
  sent: ["prestataire", "offres-envoyees"] as const,
  apiKeys: ["prestataire", "api-keys"] as const,
};

const prestataireApi = {
  activities: () =>
    api.get<ProviderActivity[]>(endpoints.prestataire.activities).then((r) => r.data),
  createActivity: (payload: ActivityInput) =>
    api.post<ProviderActivity>(endpoints.prestataire.activities, payload).then((r) => r.data),
  uploadPhoto: (id: number, photo: File) => {
    const form = new FormData();
    form.append("photo", photo);
    return api.post(endpoints.prestataire.activityPhoto(id), form).then((r) => r.data);
  },
  deleteActivity: (id: number) => api.delete(endpoints.prestataire.activity(id)),

  sent: () => api.get<OffreEnvoyee[]>(endpoints.prestataire.offresImportees).then((r) => r.data),
  sendOffers: (offres: LigneOffre[]) =>
    api.post<ImportReport>(endpoints.prestataire.offres, { offres }).then((r) => r.data),

  setPromo: (_kind: OfferKind, id: number, payload: PromoInput) =>
    api.patch(endpoints.prestataire.activityPromo(id), payload).then((r) => r.data),

  importFile: (file: File) => {
    const form = new FormData();
    form.append("fichier", file);
    return api.post<ImportReport>(endpoints.prestataire.import, form).then((r) => r.data);
  },
  template: (format: "csv" | "json") =>
    api
      .get<Blob>(endpoints.prestataire.importTemplate, {
        params: { format },
        responseType: "blob",
      })
      .then((r) => r.data),

  apiKeys: () => api.get<ApiKey[]>(endpoints.prestataire.apiKeys).then((r) => r.data),
  createApiKey: (nom: string) =>
    api.post<CreatedApiKey>(endpoints.prestataire.apiKeys, { nom }).then((r) => r.data),
  revokeApiKey: (id: number) => api.delete(endpoints.prestataire.apiKey(id)),
};

export function useMyActivities() {
  return useQuery({ queryKey: prestataireKeys.activities, queryFn: prestataireApi.activities });
}

export function useMyOffresEnvoyees() {
  return useQuery({ queryKey: prestataireKeys.sent, queryFn: prestataireApi.sent });
}

/** Crée l'activité puis, si fournie, envoie sa photo (deux appels : JSON puis multipart). */
export function useCreateActivity() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ payload, photo }: { payload: ActivityInput; photo: File | null }) => {
      const activity = await prestataireApi.createActivity(payload);
      if (photo) await prestataireApi.uploadPhoto(activity.id, photo);
      return activity;
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.activities }),
  });
}

export function useDeleteActivity() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: prestataireApi.deleteActivity,
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.activities }),
  });
}

/** Une ou plusieurs offres en JSON (formulaire « Proposer un séjour ») : même chemin que l'import. */
export function useSendOffers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: prestataireApi.sendOffers,
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.sent }),
  });
}

export function useSetPromo() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, id, payload }: { kind: OfferKind; id: number; payload: PromoInput }) =>
      prestataireApi.setPromo(kind, id, payload),
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.activities }),
  });
}

/** Import d'un fichier : les offres acceptées apparaissent dans « Mes offres ». */
export function useImportOffers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: prestataireApi.importFile,
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: prestataireKeys.activities });
      queryClient.invalidateQueries({ queryKey: prestataireKeys.sent });
    },
  });
}

/** Télécharge le modèle de fichier (JWT envoyé par axios, d'où le passage par un Blob). */
export async function downloadTemplate(format: "csv" | "json") {
  const blob = await prestataireApi.template(format);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `modele-offres-voyara.${format}`;
  link.click();
  URL.revokeObjectURL(url);
}

export function useApiKeys() {
  return useQuery({ queryKey: prestataireKeys.apiKeys, queryFn: prestataireApi.apiKeys });
}

export function useCreateApiKey() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: prestataireApi.createApiKey,
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.apiKeys }),
  });
}

export function useRevokeApiKey() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: prestataireApi.revokeApiKey,
    onSettled: () => queryClient.invalidateQueries({ queryKey: prestataireKeys.apiKeys }),
  });
}
