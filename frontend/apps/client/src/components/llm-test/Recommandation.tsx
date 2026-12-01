"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import type { TFunction } from "i18next";
import { AlertTriangle, Loader2, Sparkles } from "lucide-react";

import { cleErreurLlm } from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";
import {
  langueRaisons,
  useRecommander,
  useReformuler,
  type Composante,
  type LangueRaisons,
  type OptionTransport,
  type Recommandation as Reco,
  type RechercheTransportClassee,
} from "@/features/recommandation/api";

const montant = (v: unknown) => (typeof v === "number" ? Math.round(v * 10) / 10 : "—");
const heure = (iso: unknown) => (typeof iso === "string" ? iso.slice(11, 16) : "—");

/** Barres des composantes du score (valeur et poids normalisé), ou « non applicable ». */
function DetailScore({ composantes, t }: { composantes: Record<string, Composante>; t: TFunction }) {
  return (
    <details className="text-xs">
      <summary className="text-muted-foreground cursor-pointer">{t("llmTest.reco.details")}</summary>
      <ul className="mt-1 space-y-0.5">
        {Object.entries(composantes).map(([nom, c]) => (
          <li key={nom} className="flex items-center gap-2" data-testid={`composante-${nom}`}>
            <span className="w-24 shrink-0">{t(`llmTest.reco.criteria.${nom}`, { defaultValue: nom })}</span>
            {c.valeur === null ? (
              <span className="text-muted-foreground">{t("llmTest.reco.notApplicable")}</span>
            ) : (
              <>
                <span className="bg-muted relative h-1.5 w-24 overflow-hidden rounded">
                  <span className="bg-primary absolute inset-y-0 start-0" style={{ width: `${c.valeur * 100}%` }} />
                </span>
                <span className="text-muted-foreground tabular-nums" dir="ltr">
                  {c.valeur.toFixed(2)} × {c.poids.toFixed(2)}
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Raisons dans la langue de l'interface, avec reformulation facultative par le LLM (délai et repli). */
function Raisons({ raisons, langue, t }: { raisons: string[]; langue: LangueRaisons; t: TFunction }) {
  const reformuler = useReformuler();
  const { data, isPending, isError, reset } = reformuler;
  useEffect(() => reset(), [langue, raisons, reset]);
  const phrases = data && !data.repli ? data.phrases : raisons;
  return (
    <div className="space-y-1">
      <ul className="list-disc space-y-0.5 ps-5 text-sm">
        {phrases.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          className="text-primary inline-flex items-center gap-1 underline-offset-2 hover:underline disabled:opacity-50"
          disabled={isPending}
          onClick={() => reformuler.mutate({ langue, phrases: raisons })}
        >
          {isPending ? <Loader2 aria-hidden className="size-3 animate-spin" /> : <Sparkles aria-hidden className="size-3" />}
          {t(isPending ? "llmTest.reco.rephrasing" : "llmTest.reco.rephrase")}
        </button>
        {data && !data.repli && <span className="text-muted-foreground">{t("llmTest.reco.rephrased", { provider: data.provider })}</span>}
        {data?.repli && <span className="text-muted-foreground">{t("llmTest.reco.rephraseFallback", { motif: data.motif })}</span>}
        {isError && <span className="text-destructive">{t("llmTest.errors.unavailable")}</span>}
      </div>
    </div>
  );
}

function Carte({ r, langue, t }: { r: Reco; langue: LangueRaisons; t: TFunction }) {
  const nuit = r.source === "hebergement";
  return (
    <li className="border-border/60 space-y-1.5 rounded-lg border p-3" data-testid={`reco-${r.source}-${r.source_id}`}>
      <div className="flex items-baseline gap-2">
        <span className="text-muted-foreground w-4 tabular-nums">{r.rang}</span>
        <span className="min-w-0 flex-1 font-medium">
          {r.lien ? <Link href={r.lien} className="hover:underline">{r.titre}</Link> : r.titre}
          <span className="text-muted-foreground block text-xs font-normal">
            {r.ville ?? "—"} · {r.prix === null ? "—" : `${montant(r.prix)} DT${nuit ? ` ${t("llmTest.reco.perNight")}` : ""}`}
          </span>
        </span>
        <span className="text-xs tabular-nums" dir="ltr" title={t("llmTest.reco.score")}>
          {(r.score * 100).toFixed(0)}/100
        </span>
      </div>
      <Raisons raisons={r.raisons[langue]} langue={langue} t={t} />
      <DetailScore composantes={r.composantes} t={t} />
    </li>
  );
}

/** Résumé d'une offre : les parties techniques (aéroports, heures, montants) restent en LTR, isolées,
 *  pour que l'ordre reste lisible en arabe ; les libellés sont traduits. */
function ResumeOffre({ type, o, t }: { type: string; o: Record<string, unknown>; t: TFunction }) {
  const ltr = (texte: string) => <bdi dir="ltr">{texte}</bdi>;
  if (type === "vol") {
    const escales = Number(o.escales ?? 0);
    return (
      <span>
        {ltr(`${o.aeroport_depart} → ${o.aeroport_arrivee} · ${heure(o.depart_le)} → ${heure(o.arrivee_le)}`)} ·{" "}
        {escales ? t("llmTest.reco.stops", { n: escales }) : t("llmTest.reco.direct")} · {ltr(`${montant(o.prix_total)} DT`)}
      </span>
    );
  }
  if (type === "voiture") {
    return (
      <span>
        {ltr(`${o.marque} ${o.modele}`)} · {t(`llmTest.reco.gearbox.${o.transmission}`, { defaultValue: String(o.transmission) })} ·{" "}
        {ltr(`${montant(o.prix_total)} DT`)}
      </span>
    );
  }
  return (
    <span>
      {t(`llmTest.reco.vehicles.${o.type_vehicule}`, { defaultValue: String(o.type_vehicule) })} ·{" "}
      {t("llmTest.reco.capacity", { n: o.capacite })} · {ltr(`${montant(o.prix_total)} DT`)}
    </span>
  );
}

function Transport({ recherche, langue, t }: { recherche: RechercheTransportClassee; langue: LangueRaisons; t: TFunction }) {
  return (
    <div className="space-y-2" data-testid={`transport-${recherche.cle}`}>
      <h5 className="text-sm font-semibold">
        {t(`llmTest.reco.transportKeys.${recherche.cle}`, { defaultValue: recherche.cle })}
        <span className="text-muted-foreground ms-2 text-xs font-normal">
          {t("llmTest.reco.priority", { p: t(`llmTest.reco.priorities.${recherche.priorite}`) })}
        </span>
      </h5>
      {!recherche.options.length && <p className="text-muted-foreground text-xs">{recherche.avertissement ?? t("llmTest.reco.none")}</p>}
      <ol className="space-y-1.5">
        {recherche.options.map((o: OptionTransport) => (
          <li key={o.rang} className="text-sm">
            <span className="text-muted-foreground me-2 tabular-nums">{o.rang}</span>
            <ResumeOffre type={recherche.type} o={o.offre} t={t} />
            <ul className="text-muted-foreground list-disc ps-9 text-xs">
              {o.raisons[langue].map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Étape 6 : vraie recommandation (module 3) à partir de la demande comprise ; remplace l'ancien aperçu. */
export function Recommandation({ demande, source }: { demande: Record<string, unknown> | null; source: string | null }) {
  const { t, language } = useHydratedTranslation();
  const langue = langueRaisons(language);
  const { mutate, data, isPending, isError, error } = useRecommander();
  const [demandee, setDemandee] = useState(false);

  useEffect(() => {
    if (!demande) return;
    setDemandee(true);
    mutate(demande);
  }, [demande, mutate]);

  return (
    <div className="space-y-4">
      <p className="text-muted-foreground text-sm">{t("llmTest.reco.intro")}</p>
      {!demande && <p className="text-muted-foreground text-sm">{t("llmTest.reco.waiting")}</p>}
      {demande && source && <p className="text-muted-foreground text-xs">{t("llmTest.reco.source", { source })}</p>}
      {demandee && isPending && (
        <p className="flex items-center gap-2 text-sm">
          <Loader2 aria-hidden className="size-4 animate-spin" />
          {t("llmTest.reco.loading")}
        </p>
      )}
      {isError && <p role="alert" className="text-destructive text-sm">{t(`llmTest.errors.${cleErreurLlm(error)}`)}</p>}
      {data && (
        <>
          <p className="text-muted-foreground text-xs" dir="auto">
            {data.budget.total_dt === null
              ? t("llmTest.reco.noBudget")
              : t("llmTest.reco.budgetLine", {
                  total: montant(data.budget.total_dt),
                  transport: montant(data.budget.transport_dt),
                  reste: montant(data.budget.restant_dt),
                })}
            {" · "}
            {t("llmTest.reco.meta", { ms: data.latence_ms, mode: t(`llmTest.reco.modes.${data.mode_recherche}`, { defaultValue: data.mode_recherche }), version: data.parametres_version })}
          </p>
          {data.avertissements.length > 0 && (
            <ul className="border-accent bg-accent/10 space-y-0.5 rounded-lg border border-dashed p-3 text-xs" data-testid="reco-avertissements">
              {data.avertissements.map((a) => (
                <li key={a} className="flex items-start gap-1.5">
                  <AlertTriangle aria-hidden className="mt-0.5 size-3 shrink-0" />
                  <span dir="auto">{a}</span>
                </li>
              ))}
            </ul>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <section className="space-y-2">
              <h4 className="text-sm font-semibold">{t("llmTest.reco.activities")}</h4>
              {!data.activites.length && <p className="text-muted-foreground text-xs">{t("llmTest.reco.none")}</p>}
              <ol className="space-y-2">
                {data.activites.map((r) => <Carte key={r.source_id} r={r} langue={langue} t={t} />)}
              </ol>
            </section>
            <section className="space-y-2">
              <h4 className="text-sm font-semibold">{t("llmTest.reco.stays")}</h4>
              {!data.hebergements.length && <p className="text-muted-foreground text-xs">{t("llmTest.reco.none")}</p>}
              <ol className="space-y-2">
                {data.hebergements.map((r) => <Carte key={r.source_id} r={r} langue={langue} t={t} />)}
              </ol>
            </section>
          </div>
          {data.transport.length > 0 && (
            <section className="space-y-3">
              <h4 className="text-sm font-semibold">{t("llmTest.reco.transport")}</h4>
              <div className="grid gap-4 md:grid-cols-2">
                {data.transport.map((r) => <Transport key={r.cle} recherche={r} langue={langue} t={t} />)}
              </div>
            </section>
          )}
          <p className="text-muted-foreground text-xs">{t("llmTest.reco.noBooking")}</p>
        </>
      )}
    </div>
  );
}
