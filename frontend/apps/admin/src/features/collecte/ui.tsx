import { useTranslation } from "react-i18next";

import { cn } from "@voyara/ui/lib/utils";

import {
  decomposerFrequence,
  type Autorisation,
  type Canal,
  type EtatOffre,
  type StatutCollecte,
} from "./api";

/** Briques d'affichage communes aux pages Sources, Collectes et File d'attente. */

const BADGE = "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold";

export function CanalBadge({ canal }: { canal: Canal }) {
  const { t } = useTranslation();
  const tone = {
    partenaire: "bg-emerald-100 text-emerald-800",
    api: "bg-sky-100 text-sky-800",
    scraping: "bg-violet-100 text-violet-800",
  }[canal];
  return <span className={cn(BADGE, tone)}>{t(`admin.collecte.canal.${canal}`)}</span>;
}

export function StatutBadge({ statut }: { statut: StatutCollecte }) {
  const { t } = useTranslation();
  const tone = {
    en_cours: "bg-amber-100 text-amber-800",
    ok: "bg-emerald-100 text-emerald-800",
    erreur: "bg-red-100 text-red-700",
  }[statut];
  return <span className={cn(BADGE, tone)}>{t(`admin.collecte.statut.${statut}`)}</span>;
}

export function EtatBadge({ etat }: { etat: EtatOffre }) {
  const { t } = useTranslation();
  const tone = {
    en_attente: "bg-amber-100 text-amber-800",
    publiee: "bg-emerald-100 text-emerald-800",
    rejetee: "bg-red-100 text-red-700",
    doublon: "bg-muted text-muted-foreground",
  }[etat];
  return <span className={cn(BADGE, tone)}>{t(`admin.collecte.etat.${etat}`)}</span>;
}

/** Date et heure dans la langue de l'interface ; « — » si absente. */
export function useDateHeure() {
  const { i18n } = useTranslation();
  return (iso: string | null | undefined) =>
    iso
      ? new Date(iso).toLocaleString(i18n.language, { dateStyle: "short", timeStyle: "short" })
      : "—";
}

/** « 6 heures », « 1 jour ». */
export function useFrequence() {
  const { t } = useTranslation();
  return (minutes: number) => {
    const f = decomposerFrequence(minutes);
    return t("admin.collecte.frequence.every", {
      count: f.valeur,
      unit: t(`admin.collecte.units.${f.unite}`, { count: f.valeur }),
    });
  };
}

/** Date seule (AAAA-MM-JJ) dans la langue de l'interface ; « — » si absente. */
export function useDate() {
  const { i18n } = useTranslation();
  return (iso: string | null | undefined) =>
    iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(i18n.language) : "—";
}

export function AutorisationBadge({ etat }: { etat: Autorisation }) {
  const { t } = useTranslation();
  const tone = {
    non_requise: "bg-muted text-muted-foreground",
    accord: "bg-emerald-100 text-emerald-800",
    en_attente: "bg-amber-100 text-amber-800",
    absente: "bg-red-100 text-red-700",
  }[etat];
  return <span className={cn(BADGE, tone)}>{t(`admin.collecte.autorisation.${etat}`)}</span>;
}

export const INPUT_CLASS =
  "border-input bg-card focus:border-primary w-full rounded-md border px-3 py-2 text-sm focus:outline-none";

export const BUTTON_PRIMARY =
  "bg-primary inline-flex items-center gap-1.5 rounded-md px-4 py-2 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50";

export const BUTTON_SECONDARY =
  "hover:bg-muted inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-sm font-semibold disabled:opacity-50";
