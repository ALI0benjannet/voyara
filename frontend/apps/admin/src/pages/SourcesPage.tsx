import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Database, History, Pencil, Plus } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import {
  autorisation,
  estPlanifiable,
  frequencesProposees,
  lireConfiguration,
  peutActiver,
  type Canal,
  type Confiance,
  type Source,
} from "@/features/collecte/api";
import { useSourceMutations, useSources } from "@/features/collecte/hooks";
import {
  AutorisationBadge,
  BUTTON_PRIMARY,
  BUTTON_SECONDARY,
  CanalBadge,
  INPUT_CLASS,
  useDate,
  useDateHeure,
  useFrequence,
} from "@/features/collecte/ui";

const CANAUX: Canal[] = ["partenaire", "api", "scraping"];

/** Registre des sources de la collecte (lot 5) : d'où viennent les offres, à quelle fréquence,
 *  publiées directement (confiance « auto ») ou via la file d'attente. Une source de scraping ne
 *  s'active qu'avec un accord daté (plan de collecte §2, règle 1) : une mention « EN ATTENTE » ou des
 *  CGU relues ne suffisent pas. */
export default function SourcesPage() {
  const { t } = useTranslation();
  const { data: sources, isLoading } = useSources();
  const [showForm, setShowForm] = useState(false);
  const sansAccord = (sources ?? []).filter(
    (s) => s.actif && s.canal === "scraping" && !peutActiver(s),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display flex items-center gap-2 text-2xl font-semibold">
            <Database className="text-primary size-5" />
            {t("admin.collecte.sources.title")}
          </h1>
          <p className="text-muted-foreground mt-1 max-w-3xl text-sm">
            {t("admin.collecte.sources.subtitle")}
          </p>
        </div>
        <button type="button" onClick={() => setShowForm((v) => !v)} className={BUTTON_PRIMARY}>
          <Plus className="size-4" />
          {t("admin.collecte.sources.add")}
        </button>
      </div>

      {sansAccord.length > 0 && (
        <p
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          {t("admin.collecte.sources.activeWithoutAgreement", {
            count: sansAccord.length,
            noms: sansAccord.map((s) => s.nom).join(", "),
          })}
        </p>
      )}

      {showForm && <SourceForm onDone={() => setShowForm(false)} />}

      <div className="bg-card overflow-x-auto rounded-lg border">
        {isLoading ? (
          <div className="bg-muted m-4 h-24 animate-pulse rounded" />
        ) : (sources ?? []).length === 0 ? (
          <p className="text-muted-foreground p-6 text-center text-sm">
            {t("admin.collecte.sources.empty")}
          </p>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-muted-foreground text-start text-xs uppercase">
              <tr>
                {["name", "channel", "frequency", "trust", "proof", "lastRun", "active", ""].map(
                  (col) => (
                    <th key={col} className="px-3 py-2 text-start font-semibold">
                      {col && t(`admin.collecte.sources.cols.${col}`)}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {(sources ?? []).map((source) => (
                <SourceRow key={source.id} source={source} />
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function SourceRow({ source }: { source: Source }) {
  const { t } = useTranslation();
  const { update } = useSourceMutations();
  const dateHeure = useDateHeure();
  const date = useDate();
  const frequence = useFrequence();
  const [editionPreuve, setEditionPreuve] = useState(false);
  const activable = peutActiver(source);
  const etat = autorisation(source);

  return (
    <tr className="align-top">
      <td className="px-3 py-3">
        <div className="font-semibold">{source.nom}</div>
        {source.url && (
          <div className="text-muted-foreground max-w-64 truncate text-xs" dir="ltr">
            {source.url}
          </div>
        )}
        {source.prestataire_id && (
          <div className="text-muted-foreground text-xs">
            {t("admin.collecte.sources.provider", { id: source.prestataire_id })}
          </div>
        )}
      </td>
      <td className="px-3 py-3">
        <CanalBadge canal={source.canal} />
      </td>
      <td className="px-3 py-3">
        {estPlanifiable(source) ? (
          <select
            value={source.frequence_min}
            onChange={(e) =>
              update.mutate({ id: source.id, payload: { frequence_min: Number(e.target.value) } })
            }
            className={cn(INPUT_CLASS, "w-auto py-1")}
            aria-label={t("admin.collecte.sources.cols.frequency")}
          >
            {frequencesProposees(source.frequence_min).map((f) => (
              <option key={f} value={f}>
                {frequence(f)}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-muted-foreground text-xs">
            {t("admin.collecte.sources.pushed")}
          </span>
        )}
      </td>
      <td className="px-3 py-3">
        <select
          value={source.confiance}
          onChange={(e) =>
            update.mutate({ id: source.id, payload: { confiance: e.target.value as Confiance } })
          }
          className={cn(INPUT_CLASS, "w-auto py-1")}
          aria-label={t("admin.collecte.sources.cols.trust")}
        >
          {(["manuelle", "auto"] as const).map((c) => (
            <option key={c} value={c}>
              {t(`admin.collecte.confiance.${c}`)}
            </option>
          ))}
        </select>
      </td>
      <td className="max-w-72 px-3 py-3">
        <AutorisationBadge etat={etat} />
        {source.preuve_autorisation && (
          <p
            className="text-muted-foreground mt-1 line-clamp-2 text-xs"
            title={source.preuve_autorisation}
            dir="auto"
          >
            {source.preuve_autorisation}
          </p>
        )}
        {source.autorisation_le && (
          <p className="text-muted-foreground text-xs">
            {t("admin.collecte.sources.agreedOn", { date: date(source.autorisation_le) })}
          </p>
        )}
        {source.canal === "scraping" &&
          (editionPreuve ? (
            <PreuveForm source={source} onDone={() => setEditionPreuve(false)} />
          ) : (
            <button
              type="button"
              onClick={() => setEditionPreuve(true)}
              className="text-primary mt-1 inline-flex items-center gap-1 text-xs font-semibold hover:underline"
            >
              <Pencil className="size-3.5" />
              {t("admin.collecte.sources.editProof")}
            </button>
          ))}
      </td>
      <td className="text-muted-foreground px-3 py-3 text-xs">
        <div>{dateHeure(source.dernier_passage)}</div>
        {source.actif && estPlanifiable(source) && source.prochain_passage && (
          <div>
            {t("admin.collecte.sources.next")} {dateHeure(source.prochain_passage)}
          </div>
        )}
      </td>
      <td className="px-3 py-3">
        <label
          className={cn(
            "inline-flex items-center gap-2 text-xs font-semibold",
            !activable && !source.actif && "cursor-not-allowed opacity-60",
          )}
          title={activable ? undefined : t("admin.collecte.sources.proofRequired")}
        >
          <input
            type="checkbox"
            checked={source.actif}
            // Activer exige un accord daté ; désactiver est toujours possible.
            disabled={!activable && !source.actif}
            onChange={(e) =>
              update.mutate({ id: source.id, payload: { actif: e.currentTarget.checked } })
            }
            className="accent-primary size-4"
          />
          {t(source.actif ? "admin.collecte.sources.on" : "admin.collecte.sources.off")}
        </label>
      </td>
      <td className="px-3 py-3">
        <Link
          to={`/collectes?source=${source.id}`}
          className="text-primary inline-flex items-center gap-1 text-xs font-semibold hover:underline"
        >
          <History className="size-3.5" />
          {t("admin.collecte.sources.history")}
        </Link>
      </td>
    </tr>
  );
}

/** Preuve d'autorisation d'une source de scraping : référence de l'accord + date de l'accord. */
function PreuveForm({ source, onDone }: { source: Source; onDone: () => void }) {
  const { t } = useTranslation();
  const { update } = useSourceMutations();
  const [preuve, setPreuve] = useState(source.preuve_autorisation ?? "");
  const [le, setLe] = useState(source.autorisation_le ?? "");

  const enregistrer = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    update.mutate(
      {
        id: source.id,
        payload: { preuve_autorisation: preuve.trim() || null, autorisation_le: le || null },
      },
      { onSuccess: onDone },
    );
  };

  return (
    <form onSubmit={enregistrer} className="mt-2 space-y-2">
      <label className="block space-y-1 text-xs">
        <span className="font-medium">{t("admin.collecte.sources.proofRef")}</span>
        <textarea
          value={preuve}
          onChange={(e) => setPreuve(e.target.value)}
          maxLength={2000}
          rows={3}
          className={INPUT_CLASS}
          dir="auto"
        />
      </label>
      <label className="block space-y-1 text-xs">
        <span className="font-medium">{t("admin.collecte.sources.proofDate")}</span>
        <input
          type="date"
          value={le}
          onChange={(e) => setLe(e.target.value)}
          className={INPUT_CLASS}
        />
      </label>
      <div className="flex gap-2">
        <button type="submit" disabled={update.isPending} className={BUTTON_PRIMARY}>
          {t("admin.common.save")}
        </button>
        <button type="button" onClick={onDone} className={BUTTON_SECONDARY}>
          {t("admin.common.cancel")}
        </button>
      </div>
    </form>
  );
}

function SourceForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const { create } = useSourceMutations();
  const frequence = useFrequence();
  const [canal, setCanal] = useState<Canal>("api");
  const [configuration, setConfiguration] = useState("");
  const [preuve, setPreuve] = useState("");
  const [le, setLe] = useState("");
  const config = lireConfiguration(configuration);
  const accord = canal !== "scraping" || (preuve.trim() !== "" && le !== "");

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (config === null) return;
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim() || null;
    const prestataire = text("prestataire_id");
    create.mutate(
      {
        nom: String(form.get("nom")).trim(),
        canal,
        url: text("url"),
        prestataire_id: canal === "partenaire" && prestataire ? Number(prestataire) : null,
        configuration: config,
        frequence_min: Number(form.get("frequence_min") ?? 1440),
        preuve_autorisation: canal === "scraping" ? preuve.trim() || null : null,
        autorisation_le: canal === "scraping" ? le || null : null,
        confiance: form.get("confiance") === "auto" ? "auto" : "manuelle",
        // Une source de scraping sans accord daté naît désactivée.
        actif: accord && form.get("actif") === "on",
      },
      { onSuccess: onDone },
    );
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-card grid gap-4 rounded-lg border p-4 md:grid-cols-3"
    >
      <label className="space-y-1 text-sm">
        <span className="font-medium">{t("admin.collecte.sources.cols.name")}</span>
        <input name="nom" required minLength={2} maxLength={150} className={INPUT_CLASS} />
      </label>
      <label className="space-y-1 text-sm">
        <span className="font-medium">{t("admin.collecte.sources.cols.channel")}</span>
        <select
          value={canal}
          onChange={(e) => setCanal(e.target.value as Canal)}
          className={INPUT_CLASS}
        >
          {CANAUX.map((c) => (
            <option key={c} value={c}>
              {t(`admin.collecte.canal.${c}`)}
            </option>
          ))}
        </select>
      </label>
      <label className="space-y-1 text-sm">
        <span className="font-medium">{t("admin.collecte.sources.url")}</span>
        <input
          name="url"
          maxLength={2000}
          dir="ltr"
          placeholder="https://…"
          className={INPUT_CLASS}
        />
      </label>
      {canal === "partenaire" && (
        <label className="space-y-1 text-sm">
          <span className="font-medium">{t("admin.collecte.sources.providerId")}</span>
          <input name="prestataire_id" type="number" min={1} className={INPUT_CLASS} />
        </label>
      )}
      {canal !== "partenaire" && (
        <label className="space-y-1 text-sm">
          <span className="font-medium">{t("admin.collecte.sources.cols.frequency")}</span>
          <select name="frequence_min" defaultValue="1440" className={INPUT_CLASS}>
            {frequencesProposees().map((f) => (
              <option key={f} value={f}>
                {frequence(f)}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="space-y-1 text-sm">
        <span className="font-medium">{t("admin.collecte.sources.cols.trust")}</span>
        <select name="confiance" defaultValue="manuelle" className={INPUT_CLASS}>
          {(["manuelle", "auto"] as const).map((c) => (
            <option key={c} value={c}>
              {t(`admin.collecte.confiance.${c}`)}
            </option>
          ))}
        </select>
      </label>
      {canal !== "partenaire" && (
        <label className="space-y-1 text-sm md:col-span-3">
          <span className="font-medium">{t("admin.collecte.sources.configuration")}</span>
          <textarea
            value={configuration}
            onChange={(e) => setConfiguration(e.target.value)}
            rows={4}
            dir="ltr"
            spellCheck={false}
            placeholder='{"connecteur": "api_partenaire", "url": "https://…", "cle_env": "PARTENAIRE_X_CLE"}'
            aria-invalid={config === null}
            className={cn(INPUT_CLASS, "font-mono text-xs")}
          />
          <span
            className={cn("text-xs", config === null ? "text-red-700" : "text-muted-foreground")}
          >
            {t(
              config === null
                ? "admin.collecte.sources.configurationInvalid"
                : "admin.collecte.sources.configurationHint",
            )}
          </span>
        </label>
      )}
      {canal === "scraping" && (
        <>
          <label className="space-y-1 text-sm md:col-span-2">
            <span className="font-medium">{t("admin.collecte.sources.proofRef")}</span>
            <input
              value={preuve}
              onChange={(e) => setPreuve(e.target.value)}
              maxLength={2000}
              className={INPUT_CLASS}
            />
          </label>
          <label className="space-y-1 text-sm">
            <span className="font-medium">{t("admin.collecte.sources.proofDate")}</span>
            <input
              type="date"
              value={le}
              onChange={(e) => setLe(e.target.value)}
              className={INPUT_CLASS}
            />
          </label>
        </>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 md:col-span-3">
        {accord ? (
          <label className="inline-flex items-center gap-2 text-sm">
            <input name="actif" type="checkbox" defaultChecked className="accent-primary size-4" />
            {t("admin.collecte.sources.activeNow")}
          </label>
        ) : (
          <p className="text-xs text-amber-800">{t("admin.collecte.sources.scrapingNote")}</p>
        )}
        <button
          type="submit"
          disabled={create.isPending || config === null}
          className={BUTTON_PRIMARY}
        >
          {t("admin.collecte.sources.create")}
        </button>
      </div>
    </form>
  );
}
