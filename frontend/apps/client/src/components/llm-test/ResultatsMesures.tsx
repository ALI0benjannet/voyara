"use client";

import { cn } from "@voyara/ui/lib/utils";

import { useResultatsLlm, type LigneResultatNlu } from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

const n3 = (v?: number | null) => (typeof v === "number" ? v.toFixed(3) : "—");
const ic = (v?: [number, number] | null) => (v ? `[${v[0].toFixed(3)} ; ${v[1].toFixed(3)}]` : "");

/** Résultats mesurés à l'étape 4 (docs/ia/resultats/nlu_*), jamais recalculés par la page. */
export function ResultatsMesures() {
  const { t } = useHydratedTranslation();
  const { data, isError, isPending } = useResultatsLlm();

  if (isPending) return <p className="text-muted-foreground text-sm">{t("llmTest.loading")}</p>;
  if (isError || !data) return <p role="alert" className="text-destructive text-sm">{t("llmTest.errors.unavailable")}</p>;

  const groupes: LigneResultatNlu["jeu"][] = ["test_ech30", "test"];
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto">
        <table className="w-full text-sm" data-testid="tableau-resultats">
          <thead>
            <tr className="text-muted-foreground border-border border-b text-xs">
              {["set", "method", "n", "f1Macro", "f1Transport", "latency", "api"].map((c) => (
                <th key={c} className="px-2 py-1.5 text-start font-medium">{t(`llmTest.results.col.${c}`)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groupes.flatMap((jeu) =>
              data.lignes
                .filter((l) => l.jeu === jeu)
                .map((l) => (
                  <tr
                    key={l.fichier}
                    className={cn("border-border/60 border-b last:border-0", l.methode === "hybride" && jeu === "test" && "bg-primary/5")}
                  >
                    <td className="px-2 py-1.5">{t(`llmTest.results.sets.${jeu}`)}</td>
                    <td className="px-2 py-1.5 font-medium">{t(`llmTest.methods.${l.methode}`)}</td>
                    {l.mesure ? (
                      <>
                        <td className="px-2 py-1.5 tabular-nums">{l.n ?? "—"}</td>
                        <td className="px-2 py-1.5 tabular-nums">
                          <span className="font-semibold">{n3(l.f1_macro)}</span>{" "}
                          <span className="text-muted-foreground text-xs" dir="ltr">{ic(l.ic_macro)}</span>
                        </td>
                        <td className="px-2 py-1.5 tabular-nums">
                          <span className="font-semibold">{n3(l.f1_transport)}</span>{" "}
                          <span className="text-muted-foreground text-xs" dir="ltr">{ic(l.ic_transport)}</span>
                        </td>
                        <td className="px-2 py-1.5 tabular-nums">
                          {typeof l.latence_s === "number" ? t("llmTest.latency", { s: l.latence_s }) : "—"}
                        </td>
                        <td className="px-2 py-1.5 text-xs">
                          {l.conditions_api
                            ? t("llmTest.results.apiCell", {
                                n: l.conditions_api.depassements,
                                total: l.conditions_api.total,
                                s: l.conditions_api.delai_s,
                                f1: n3(l.conditions_api.f1_macro),
                              })
                            : "—"}
                        </td>
                      </>
                    ) : (
                      <td colSpan={5} className="text-muted-foreground px-2 py-1.5 italic">
                        {t("llmTest.results.notMeasured")}
                      </td>
                    )}
                  </tr>
                )),
            )}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground text-xs">{t("llmTest.results.help")}</p>
    </div>
  );
}
