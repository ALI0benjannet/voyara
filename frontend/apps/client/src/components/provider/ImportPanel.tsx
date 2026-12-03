"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { CheckCircle2, Download, FileWarning } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import { FIELD_CLASS, SubmitButton, errorMessage } from "@/components/provider/ProviderUi";
import {
  acceptees,
  downloadTemplate,
  useImportOffers,
  type ImportReport,
} from "@/features/prestataire/hooks";
import { importErrorText, sortImportErrors } from "@/features/prestataire/rules";

/**
 * Import CSV/JSON (collecte, lot 3) : le prestataire envoie toutes ses offres en
 * une fois. Chaque ligne est contrôlée ; les lignes valides sont enregistrées,
 * les autres listées avec leur motif (« ligne 12 : … »). Réimporter le même
 * fichier met les offres à jour (même `ref_externe`) au lieu de les dupliquer.
 */
export function ImportPanel() {
  const { t } = useTranslation();
  const importOffers = useImportOffers();
  const [fileName, setFileName] = useState<string | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const input = event.currentTarget.elements.namedItem("fichier") as HTMLInputElement | null;
    const file = input?.files?.[0];
    if (!file || file.size === 0) {
      toast.error(t("provider.import.noFile"));
      return;
    }
    importOffers.mutate(file, {
      onSuccess: (result) => setReport(result),
      onError: (error) => {
        setReport(null);
        toast.error(errorMessage(t, error));
      },
    });
  };

  const template = (format: "csv" | "json") =>
    downloadTemplate(format).catch((error) => toast.error(errorMessage(t, error)));

  return (
    <div className="space-y-6">
      <section className="border-border bg-card space-y-3 rounded-2xl border p-5">
        <h2 className="font-semibold">{t("provider.import.templateTitle")}</h2>
        <p className="text-muted-foreground text-sm">{t("provider.import.templateHelp")}</p>
        <div className="flex flex-wrap gap-2">
          {(["csv", "json"] as const).map((format) => (
            <button
              key={format}
              type="button"
              onClick={() => template(format)}
              className="hover:bg-muted inline-flex items-center gap-2 rounded-lg border px-4 py-2 text-sm font-semibold"
            >
              <Download className="size-4" />
              {t(`provider.import.download.${format}`)}
            </button>
          ))}
        </div>
      </section>

      <form onSubmit={handleSubmit} className="space-y-4">
        <span
          className={cn(
            FIELD_CLASS,
            "focus-within:ring-ring flex items-center gap-3 py-2 focus-within:ring-2",
          )}
        >
          <label className="bg-secondary text-foreground hover:bg-secondary/80 shrink-0 cursor-pointer rounded-lg px-3 py-1.5 font-medium transition-colors">
            {t("provider.import.chooseFile")}
            <input
              name="fichier"
              type="file"
              accept=".csv,.json,text/csv,application/json"
              className="sr-only"
              onChange={(event) => {
                setFileName(event.currentTarget.files?.[0]?.name ?? null);
                setReport(null);
              }}
            />
          </label>
          <span className="text-muted-foreground truncate" dir="auto">
            {fileName ?? t("provider.fields.noFile")}
          </span>
        </span>
        <div className="flex justify-end">
          <SubmitButton pending={importOffers.isPending}>
            {t("provider.import.submit")}
          </SubmitButton>
        </div>
      </form>

      {report && <ImportReportView report={report} />}
    </div>
  );
}

function ImportReportView({ report }: { report: ImportReport }) {
  const { t } = useTranslation();
  const errors = sortImportErrors(report.erreurs);

  return (
    <section aria-live="polite" className="space-y-4">
      <div className="flex items-start gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-emerald-900">
        <CheckCircle2 className="mt-0.5 size-5 shrink-0" />
        <div className="space-y-1 text-sm">
          <p className="font-semibold">
            {t("provider.import.summary", { accepted: acceptees(report), read: report.lues })}
          </p>
          <p>
            {t("provider.import.details", {
              pending: report.en_attente,
              updated: report.mises_a_jour,
              created: report.creees,
            })}
          </p>
          {report.en_attente > 0 && <p>{t("provider.moderationNote")}</p>}
        </div>
      </div>

      {errors.length > 0 && (
        <div className="space-y-2">
          <h3 className="flex items-center gap-2 font-semibold text-red-700">
            <FileWarning className="size-5" />
            {t("provider.import.errorsTitle", { count: errors.length })}
          </h3>
          <ul className="divide-border border-border bg-card divide-y rounded-2xl border text-sm">
            {errors.map((error) => (
              <li key={`${error.ligne}-${error.ref_externe}`} className="flex gap-3 px-4 py-3">
                <span className="text-muted-foreground shrink-0 font-semibold">
                  {t("provider.import.line", { line: error.ligne })}
                </span>
                {error.ref_externe && (
                  <code className="bg-muted shrink-0 rounded px-1.5" dir="ltr">
                    {error.ref_externe}
                  </code>
                )}
                {/* Messages rédigés en français par le serveur : `dir="auto"` les
                    garde lisibles dans la page arabe (droite à gauche). */}
                <span dir="auto">{importErrorText(error)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
