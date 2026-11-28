"use client";

import { useEffect, useState } from "react";
import { Info, Loader2 } from "lucide-react";

import { useActivitesLlm, type DemandeEditable } from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

const METHODES = ["tfidf", "e5_gele"] as const;

/** Aperçu : top 5 du moteur de recherche de la validation DL, filtré sur les villes demandées.
 *  Ce n'est pas la recommandation (budget, créneaux : étapes 5 et 6). */
export function ActivitesApercu({ demande, source }: { demande: DemandeEditable | null; source: string | null }) {
  const { t } = useHydratedTranslation();
  const activites = useActivitesLlm();
  const [essais, setEssais] = useState(0);
  const { mutate, data, isPending, isError } = activites;

  useEffect(() => {
    if (!demande) return;
    setEssais(0);
    mutate(demande);
  }, [demande, mutate]);

  // e5 se charge en arrière-plan au premier usage : on relance toutes les 5 s (au plus 5 min).
  const enChargement = !!data && METHODES.some((m) => data.methodes[m]?.en_chargement);
  useEffect(() => {
    if (!enChargement || !demande || essais >= 60) return;
    const minuteur = setTimeout(() => {
      setEssais((n) => n + 1);
      mutate(demande);
    }, 5000);
    return () => clearTimeout(minuteur);
  }, [enChargement, demande, essais, mutate]);

  return (
    <div className="space-y-3">
      <p className="border-accent bg-accent/10 flex items-start gap-2 rounded-lg border border-dashed p-3 text-sm" data-testid="apercu">
        <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
        {t("llmTest.activities.preview")}
      </p>
      {!demande && <p className="text-muted-foreground text-sm">{t("llmTest.activities.waiting")}</p>}
      {demande && source && (
        <p className="text-muted-foreground text-xs">
          {t("llmTest.activities.source", { source })}
          {data?.requete ? ` · ${t("llmTest.activities.query")} « ${data.requete} »` : ""}
          {data?.villes.length ? ` · ${t("llmTest.activities.cities")} ${data.villes.join(", ")}` : ""}
        </p>
      )}
      {isPending && !data && <Loader2 aria-hidden className="size-4 animate-spin" />}
      {isError && <p role="alert" className="text-destructive text-sm">{t("llmTest.errors.unavailable")}</p>}
      {data && !data.requete && <p className="text-muted-foreground text-sm">{t("llmTest.activities.empty")}</p>}
      {data && data.requete && (
        <div className="grid gap-4 md:grid-cols-2">
          {METHODES.map((m) => {
            const s = data.methodes[m];
            return (
              <div key={m} className="space-y-2">
                <h4 className="text-sm font-semibold">{t(`dlTest.search.methods.${m}`)}</h4>
                {s?.en_chargement && (
                  <p className="text-muted-foreground flex items-center gap-2 text-xs">
                    <Loader2 aria-hidden className="size-3.5 animate-spin" />
                    {t("dlTest.firstCall")}
                  </p>
                )}
                {s?.erreur && <p className="text-destructive text-xs">{t("dlTest.unavailable")}</p>}
                {s && !s.en_chargement && !s.resultats.length && !s.erreur && (
                  <p className="text-muted-foreground text-xs">{t("llmTest.activities.none")}</p>
                )}
                <ol className="space-y-1 text-sm">
                  {s?.resultats.map((r) => (
                    <li key={r.titre} className="border-border/60 flex items-baseline gap-2 border-b pb-1 last:border-0">
                      <span className="text-muted-foreground w-4 tabular-nums">{r.rang}</span>
                      <span className="min-w-0 flex-1">
                        <span className="font-medium">{r.titre}</span>
                        <span className="text-muted-foreground block text-xs">
                          {r.ville} · {r.categorie ?? "—"}
                        </span>
                      </span>
                      <span className="text-muted-foreground text-xs tabular-nums" dir="ltr">
                        {r.score.toFixed(3)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
