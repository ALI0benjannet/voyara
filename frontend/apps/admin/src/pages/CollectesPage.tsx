import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router-dom";
import { History, Play } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import { dureeSecondes, estPlanifiable, type Collecte, type Source } from "@/features/collecte/api";
import { useCollectes, useRunCollecte, useSources } from "@/features/collecte/hooks";
import { BUTTON_PRIMARY, INPUT_CLASS, StatutBadge, useDateHeure } from "@/features/collecte/ui";

const COMPTEURS = [
  "lues",
  "creees",
  "mises_a_jour",
  "en_attente",
  "rejetees",
  "doublons",
  "expirees",
] as const;

/** Nom d'une source d'après son identifiant (les routes du lot 1 ne renvoient que `source_id`). */
function nomSource(sources: Source[] | undefined, id: number): string {
  return sources?.find((s) => s.id === id)?.nom ?? `#${id}`;
}

/** Historique des collectes et bouton « Lancer maintenant » (lot 5) : l'admin lance
 *  une collecte et en voit le compte rendu sans terminal. En développement la
 *  collecte automatique est coupée (COLLECTE_AUTO=false) : ce bouton la remplace. */
export default function CollectesPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const filtre = params.get("source") ? Number(params.get("source")) : undefined;
  const { data: sources } = useSources();
  const { data: collectes, isLoading } = useCollectes(filtre);
  const run = useRunCollecte();
  const [aLancer, setALancer] = useState<string>("");
  const [dernier, setDernier] = useState<Collecte | null>(null);

  // Les sources partenaires reçoivent leurs offres : rien à lancer pour elles.
  const actives = (sources ?? []).filter((s) => s.actif && estPlanifiable(s));
  const cible = aLancer || (filtre && actives.some((s) => s.id === filtre) ? String(filtre) : "");

  const lancer = () => {
    if (!cible) return;
    run.mutate(Number(cible), { onSuccess: setDernier });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display flex items-center gap-2 text-2xl font-semibold">
          <History className="text-primary size-5" />
          {t("admin.collecte.collectes.title")}
        </h1>
        <p className="text-muted-foreground mt-1 max-w-3xl text-sm">
          {t("admin.collecte.collectes.subtitle")}
        </p>
      </div>

      <section className="bg-card flex flex-wrap items-end gap-3 rounded-lg border p-4">
        <label className="min-w-64 flex-1 space-y-1 text-sm">
          <span className="font-medium">{t("admin.collecte.collectes.sourceToRun")}</span>
          <select
            value={cible}
            onChange={(e) => setALancer(e.target.value)}
            className={INPUT_CLASS}
          >
            <option value="">{t("admin.collecte.collectes.chooseSource")}</option>
            {actives.map((s) => (
              <option key={s.id} value={s.id}>
                {s.nom} · {t(`admin.collecte.canal.${s.canal}`)}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={lancer}
          disabled={!cible || run.isPending}
          className={BUTTON_PRIMARY}
        >
          <Play className="size-4" />
          {run.isPending
            ? t("admin.collecte.collectes.running")
            : t("admin.collecte.collectes.runNow")}
        </button>
        {actives.length === 0 && (
          <p className="text-muted-foreground w-full text-xs">
            {t("admin.collecte.collectes.noActive")}{" "}
            <Link to="/sources" className="text-primary font-semibold hover:underline">
              {t("admin.collecte.sources.title")}
            </Link>
          </p>
        )}
      </section>

      {dernier && (
        <ResultatCollecte collecte={dernier} nom={nomSource(sources, dernier.source_id)} />
      )}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">{t("admin.collecte.collectes.history")}</h2>
          <select
            value={filtre ?? ""}
            onChange={(e) => setParams(e.target.value ? { source: e.target.value } : {})}
            className={cn(INPUT_CLASS, "w-auto")}
            aria-label={t("admin.collecte.collectes.filter")}
          >
            <option value="">{t("admin.collecte.collectes.allSources")}</option>
            {(sources ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.nom}
              </option>
            ))}
          </select>
        </div>
        <HistoriqueCollectes collectes={collectes ?? []} sources={sources} loading={isLoading} />
      </section>
    </div>
  );
}

function ResultatCollecte({ collecte, nom }: { collecte: Collecte; nom: string }) {
  const { t } = useTranslation();
  const ok = collecte.statut === "ok";
  return (
    <section
      aria-live="polite"
      className={cn(
        "space-y-3 rounded-lg border p-4",
        ok ? "border-emerald-200 bg-emerald-50" : "border-red-200 bg-red-50",
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <StatutBadge statut={collecte.statut} />
        <span className="font-semibold">{nom}</span>
        <span className="text-muted-foreground text-sm">
          {t("admin.collecte.collectes.duration", { seconds: dureeSecondes(collecte) ?? "—" })}
        </span>
      </div>
      <dl className="grid grid-cols-3 gap-3 sm:grid-cols-7">
        {COMPTEURS.map((k) => (
          <div key={k} className="bg-card rounded-md border px-3 py-2 text-center">
            <dt className="text-muted-foreground text-xs">{t(`admin.collecte.compteurs.${k}`)}</dt>
            <dd className="text-xl font-bold">{collecte[k]}</dd>
          </div>
        ))}
      </dl>
      {collecte.erreur && (
        <p className={cn("text-sm", ok ? "text-amber-900" : "text-red-800")} dir="auto">
          {collecte.erreur}
        </p>
      )}
      {ok && collecte.en_attente > 0 && (
        <Link to="/file-attente" className="text-primary text-sm font-semibold hover:underline">
          {t("admin.collecte.collectes.toQueue")}
        </Link>
      )}
    </section>
  );
}

function HistoriqueCollectes({
  collectes,
  sources,
  loading,
}: {
  collectes: Collecte[];
  sources: Source[] | undefined;
  loading: boolean;
}) {
  const { t } = useTranslation();
  const dateHeure = useDateHeure();

  if (loading) return <div className="bg-muted h-24 animate-pulse rounded" />;
  if (collectes.length === 0) {
    return (
      <p className="bg-card text-muted-foreground rounded-lg border p-6 text-center text-sm">
        {t("admin.collecte.collectes.empty")}
      </p>
    );
  }
  return (
    <div className="bg-card overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-muted-foreground text-xs uppercase">
          <tr>
            <th className="px-3 py-2 text-start">{t("admin.collecte.collectes.date")}</th>
            <th className="px-3 py-2 text-start">{t("admin.collecte.collectes.source")}</th>
            <th className="px-3 py-2 text-start">{t("admin.collecte.collectes.durationCol")}</th>
            <th className="px-3 py-2 text-start">{t("admin.collecte.collectes.status")}</th>
            {COMPTEURS.map((k) => (
              <th key={k} className="px-3 py-2 text-end">
                {t(`admin.collecte.compteurs.${k}`)}
              </th>
            ))}
            <th className="px-3 py-2 text-start">{t("admin.collecte.collectes.errors")}</th>
          </tr>
        </thead>
        <tbody className="divide-border divide-y">
          {collectes.map((c) => (
            <tr key={c.id} className="align-top">
              <td className="px-3 py-2 whitespace-nowrap">{dateHeure(c.debut)}</td>
              <td className="px-3 py-2">{nomSource(sources, c.source_id)}</td>
              <td className="px-3 py-2 whitespace-nowrap">
                {dureeSecondes(c) === null
                  ? "—"
                  : t("admin.collecte.collectes.seconds", { seconds: dureeSecondes(c) })}
              </td>
              <td className="px-3 py-2">
                <StatutBadge statut={c.statut} />
              </td>
              {COMPTEURS.map((k) => (
                <td key={k} className="px-3 py-2 text-end tabular-nums">
                  {c[k]}
                </td>
              ))}
              <td className="text-muted-foreground max-w-80 px-3 py-2 text-xs" dir="auto">
                {c.erreur ?? "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
