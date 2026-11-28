"use client";

import { useEffect } from "react";
import type { TFunction } from "i18next";
import { AlertTriangle, CheckCircle2, HelpCircle, Loader2, XCircle } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import { estFinie, useEtatTache, type MethodeLlm, type VueTache } from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

/** Valeur d'un champ du module 1 → texte lisible dans la langue de l'interface. */
export function formaterValeur(champ: string, v: unknown, t: TFunction): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return t(v ? "llmTest.values.yes" : "llmTest.values.no");
  if (Array.isArray(v)) {
    if (!v.length) return "—";
    return v.map((x) => formaterValeur(champ === "preferences" ? "theme" : champ, x, t)).join(", ");
  }
  const s = String(v);
  if (champ === "theme") return t(`home.aiPlanner.understood.themes.${s}`, { defaultValue: s });
  if (champ === "type_voyage") return t(`home.aiPlanner.understood.types.${s}`, { defaultValue: s });
  if (["vol", "voiture", "transfert"].includes(champ)) return t(`llmTest.values.${s}`, { defaultValue: s });
  if (champ === "champs_manquants") return t(`llmTest.missing.${s}`, { defaultValue: s });
  if (champ === "budget_base") return t(`llmTest.budgetBase.${s}`, { defaultValue: s });
  if (champ === "langue") return t(`dlTest.lang.${s}`, { defaultValue: s });
  return s;
}

const secondes = (ms: number) => (ms / 1000).toLocaleString("fr-FR", { maximumFractionDigits: 1 });

/** Une colonne : une méthode du module 1, son état, ses champs (verts / rouges si attendu connu). */
export function Colonne({
  methode,
  initiale,
  erreurLancement,
  onFini,
}: {
  methode: MethodeLlm;
  initiale: VueTache | null;
  erreurLancement: string | null;
  onFini: (methode: MethodeLlm, vue: VueTache) => void;
}) {
  const { t } = useHydratedTranslation();
  const etat = useEtatTache(initiale);
  const vue = etat.data ?? null;

  useEffect(() => {
    if (vue && estFinie(vue)) onFini(methode, vue);
  }, [vue, methode, onFini]);

  const res = vue?.resultat ?? null;
  return (
    <section
      data-testid={`colonne-${methode}`}
      aria-busy={!!vue && !estFinie(vue)}
      className="border-border bg-card flex min-w-0 flex-col gap-3 rounded-2xl border p-4 shadow-sm"
    >
      <header className="space-y-1">
        <h3 className="font-display text-lg">{t(`llmTest.methods.${methode}`)}</h3>
        <p className="text-muted-foreground text-xs">{t(`llmTest.methodsHelp.${methode}`)}</p>
      </header>

      {erreurLancement && (
        <p role="alert" className="text-destructive text-sm">
          {t(`llmTest.errors.${erreurLancement}`)}
        </p>
      )}
      {!vue && !erreurLancement && <p className="text-muted-foreground text-sm">{t("llmTest.waitingInput")}</p>}
      {vue && !estFinie(vue) && (
        <p className="text-muted-foreground flex items-center gap-2 text-sm">
          <Loader2 aria-hidden className="size-4 animate-spin" />
          {t(vue.etat === "en_attente" ? "llmTest.queued" : "llmTest.running", { s: secondes(vue.ecoule_ms) })}
          {vue.delai_s ? ` · ${t("llmTest.timeout", { s: vue.delai_s })}` : ""}
        </p>
      )}
      {etat.isError && !estFinie(vue) && (
        <p role="alert" className="text-destructive text-sm">{t("llmTest.errors.unavailable")}</p>
      )}
      {vue?.etat === "erreur" && (
        <p role="alert" className="text-destructive text-sm">{t("llmTest.errors.computation")}</p>
      )}

      {res && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="bg-muted rounded-full px-2 py-0.5 font-medium" data-testid="methode-effective">
              {t(`llmTest.effective.${res.reponse.methode}`)}
            </span>
            <span className="tabular-nums">{t("llmTest.latency", { s: secondes(res.reponse.latence_ms) })}</span>
            {res.repli && (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-900">
                {t("llmTest.fallback")}
              </span>
            )}
          </div>
          {res.au_dela_delai_api && (
            <p className="flex items-start gap-1.5 text-xs text-amber-800">
              <AlertTriangle aria-hidden className="mt-0.5 size-3.5 shrink-0" />
              {t("llmTest.beyondApi", { s: res.delai_api_s })}
            </p>
          )}
          {res.reponse.question_clarification && (
            <p className="border-primary/40 bg-primary/5 flex items-start gap-2 rounded-lg border p-2 text-sm">
              <HelpCircle aria-hidden className="text-primary mt-0.5 size-4 shrink-0" />
              <span>
                <span className="font-semibold">{t("llmTest.question")} </span>
                <span dir="auto">{res.reponse.question_clarification}</span>
              </span>
            </p>
          )}
          <ul className="space-y-1 text-sm">
            {res.comparaison.map((l) => (
              <li
                key={l.champ}
                data-champ={l.champ}
                data-juste={l.juste === null ? "inconnu" : String(l.juste)}
                className={cn(
                  "flex items-start gap-2 rounded-md px-2 py-1",
                  l.juste === true && "bg-emerald-50 text-emerald-900",
                  l.juste === false && "bg-red-50 text-red-900",
                )}
              >
                {l.juste === true && <CheckCircle2 aria-label={t("llmTest.correct")} className="mt-0.5 size-4 shrink-0" />}
                {l.juste === false && <XCircle aria-label={t("llmTest.wrong")} className="mt-0.5 size-4 shrink-0" />}
                <span className="min-w-0">
                  <span className="text-muted-foreground">{t(`llmTest.fields.${l.champ}`, { defaultValue: l.champ })} : </span>
                  <span dir="auto" className="font-medium break-words">{formaterValeur(l.champ, l.predit, t)}</span>
                  {l.juste === false && (
                    <span className="block text-xs">
                      {t("llmTest.expected")} : <span dir="auto">{formaterValeur(l.champ, l.attendu, t)}</span>
                    </span>
                  )}
                </span>
              </li>
            ))}
            {!res.comparaison.length && <li className="text-muted-foreground">{t("llmTest.nothing")}</li>}
          </ul>
          {res.comparaison.some((l) => l.juste !== null) && (
            <p className="text-muted-foreground text-xs" data-testid="score-colonne">
              {t("llmTest.score", {
                ok: res.comparaison.filter((l) => l.juste).length,
                total: res.comparaison.length,
              })}
            </p>
          )}
        </>
      )}
    </section>
  );
}
