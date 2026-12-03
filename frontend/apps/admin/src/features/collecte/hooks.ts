import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { toApiError } from "@voyara/api";

import { collecteApi, type EtatOffre, type SourceInput, type SourceModification } from "./api";

export const collecteKeys = {
  all: ["collecte"] as const,
  sources: ["collecte", "sources"] as const,
  collectes: (sourceId?: number) => ["collecte", "collectes", sourceId ?? "toutes"] as const,
  queue: (etat: EtatOffre) => ["collecte", "file", etat] as const,
};

function useErreur() {
  const { t } = useTranslation();
  return (error: unknown) => {
    const { message } = toApiError(error);
    toast.error(message.startsWith("errors.") ? t(message) : message);
  };
}

export function useSources() {
  return useQuery({ queryKey: collecteKeys.sources, queryFn: collecteApi.sources });
}

export function useCollectes(sourceId?: number) {
  return useQuery({
    queryKey: collecteKeys.collectes(sourceId),
    queryFn: () => collecteApi.collectes(sourceId),
  });
}

export function useFileAttente(etat: EtatOffre) {
  return useQuery({ queryKey: collecteKeys.queue(etat), queryFn: () => collecteApi.queue(etat) });
}

export function useSourceMutations() {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const onError = useErreur();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: collecteKeys.sources });

  const create = useMutation({
    mutationFn: (payload: SourceInput) => collecteApi.createSource(payload),
    onSuccess: () => {
      toast.success(t("admin.collecte.sources.created"));
      invalidate();
    },
    onError,
  });

  const update = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: SourceModification }) =>
      collecteApi.updateSource(id, payload),
    onSuccess: invalidate,
    onError,
  });

  return { create, update };
}

/** « Lancer maintenant » : rafraîchit l'historique, les sources et la file. */
export function useRunCollecte() {
  const queryClient = useQueryClient();
  const onError = useErreur();
  return useMutation({
    mutationFn: collecteApi.run,
    onSettled: () => queryClient.invalidateQueries({ queryKey: collecteKeys.all }),
    onError,
  });
}

export function useQueueDecision() {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const onError = useErreur();
  const invalidate = () => queryClient.invalidateQueries({ queryKey: collecteKeys.all });

  const approve = useMutation({
    mutationFn: collecteApi.approve,
    onSuccess: () => {
      toast.success(t("admin.collecte.queue.approved"));
      invalidate();
    },
    onError,
  });

  const reject = useMutation({
    mutationFn: ({ id, motif }: { id: number; motif: string }) => collecteApi.reject(id, motif),
    onSuccess: () => {
      toast.success(t("admin.collecte.queue.rejected"));
      invalidate();
    },
    onError,
  });

  return { approve, reject };
}
