"use client";

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { toApiError } from "@voyara/api/errors";
import { cn } from "@voyara/ui/lib/utils";

import type { Statut } from "@/features/prestataire/hooks";

/** Briques partagées par les onglets de l'Espace prestataire. */

export const FIELD_CLASS =
  "border-border bg-card w-full rounded-xl border px-4 py-3 text-sm transition focus-visible:ring-ring focus:outline-none focus-visible:ring-2";

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-2">
      <span className="text-foreground/85 block text-sm font-medium">{label}</span>
      {children}
    </label>
  );
}

export function SubmitButton({
  pending,
  children,
  className,
}: {
  pending: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <button
      type="submit"
      disabled={pending}
      className={cn(
        "bg-primary text-primary-foreground hover:bg-primary-hover rounded-lg px-6 py-3 text-sm font-semibold transition-colors disabled:opacity-60",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function StatutBadge({ statut }: { statut: Statut }) {
  const { t } = useTranslation();
  const tone = {
    en_attente: "bg-amber-100 text-amber-800",
    publiee: "bg-emerald-100 text-emerald-800",
    refusee: "bg-red-100 text-red-700",
  }[statut];
  return (
    <span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", tone)}>
      {t(`provider.statut.${statut}`)}
    </span>
  );
}

/** Message d'erreur d'API : clé i18n traduite, ou texte du serveur tel quel. */
export function errorMessage(t: (key: string) => string, error: unknown) {
  const { message } = toApiError(error);
  return message.startsWith("errors.") ? t(message) : message;
}
