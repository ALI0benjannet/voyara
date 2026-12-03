"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  BedDouble,
  Car,
  CarTaxiFront,
  Coffee,
  MapPin,
  MapPinned,
  Plane,
  Route,
  Utensils,
  type LucideIcon,
} from "lucide-react";

import {
  aUnePosition,
  cleEtape,
  couleurJour,
  dateDuJour,
  decouperDuree,
  donneesCarte,
} from "@/features/ai/frise";
import {
  POSTES_BUDGET,
  type EtapeItineraire,
  type ReponseItineraire,
  type TypeEtape,
} from "@/features/ai/planifier";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

import { CarteItineraireLoader } from "./CarteItineraireLoader";

const P = "home.aiPlanner.dialogue.itinerary";

const ICONES: Record<TypeEtape, LucideIcon> = {
  activite: MapPin,
  repas: Utensils,
  detente: Coffee,
  trajet: Route,
  vol: Plane,
  transfert: CarTaxiFront,
  location_voiture: Car,
};

type T = ReturnType<typeof useHydratedTranslation>["t"];

function duree(t: T, minutes: number): string {
  const { h, m } = decouperDuree(minutes);
  if (h === 0) return t(`${P}.duration.minutes`, { m });
  return m === 0 ? t(`${P}.duration.hours`, { h }) : t(`${P}.duration.hoursMinutes`, { h, m });
}

const dt = (montant: number) => `${Math.round(montant)} DT`;

/** Libellé principal d'une étape : son nom si le serveur le connaît, sinon son type (traduit). */
function titreEtape(t: T, e: EtapeItineraire): string {
  if (e.type === "repas") {
    return t(`${P}.meals.${e.heure_debut < "16:00" ? "lunch" : "dinner"}`);
  }
  return e.nom || t(`${P}.types.${e.type}`);
}

/** Itinéraire complet (étape 9) : frise jour par jour, carte des étapes et budget par poste.
 *  Choisir une étape dans la frise met son repère en avant sur la carte, et inversement. */
export function FriseItineraire({ data }: { data: ReponseItineraire }) {
  const { t, language } = useHydratedTranslation();
  const it = data.itineraire;
  const carte = useMemo(
    () => donneesCarte(it.jours, data.hebergement),
    [it.jours, data.hebergement],
  );
  const [etapeChoisie, setEtapeChoisie] = useState<string | null>(null);
  const lignes = useRef<Map<string, HTMLButtonElement>>(new Map());
  const pointChoisi = etapeChoisie ? (carte.pointDeLEtape[etapeChoisie]?.id ?? null) : null;
  const avecCarte = carte.points.length > 0 || carte.hebergement !== null;

  // Repère cliqué sur la carte → première étape de ce lieu, rendue visible dans la frise.
  const choisirPoint = (pointId: string) => {
    const point = carte.points.find((p) => p.id === pointId);
    if (point?.cles[0]) setEtapeChoisie(point.cles[0]);
  };
  useEffect(() => {
    if (!etapeChoisie) return;
    const reduit =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    lignes.current
      .get(etapeChoisie)
      ?.scrollIntoView?.({ block: "nearest", behavior: reduit ? "auto" : "smooth" });
  }, [etapeChoisie]);

  const postes = POSTES_BUDGET.filter((p) => (it.budget[p] ?? 0) > 0);

  return (
    <section
      aria-label={t(`${P}.title`)}
      className="entree-douce border-border mt-3 rounded-xl border p-3"
    >
      <h3 className="text-foreground flex items-center gap-2 text-sm font-semibold">
        <MapPinned aria-hidden className="text-primary size-4" /> {t(`${P}.title`)}
      </h3>

      {data.hebergement?.titre && (
        <p className="text-muted-foreground mt-1 flex flex-wrap items-center gap-x-2 text-xs">
          <BedDouble aria-hidden className="size-3.5" />
          {data.hebergement.lien ? (
            <a
              href={data.hebergement.lien}
              className="text-foreground font-medium underline-offset-2 hover:underline"
            >
              {data.hebergement.titre}
            </a>
          ) : (
            <span className="text-foreground font-medium">{data.hebergement.titre}</span>
          )}
          {data.hebergement.prix_nuit != null && (
            <span className="tabular-nums">
              {t(`${P}.perNight`, { prix: Math.round(data.hebergement.prix_nuit) })}
            </span>
          )}
        </p>
      )}

      <div className={`mt-3 grid gap-3 ${avecCarte ? "lg:grid-cols-2" : ""}`}>
        <ol className="space-y-3" aria-label={t(`${P}.timeline`)}>
          {it.jours.map((jour, j) => (
            <li key={jour.date} className="bg-background/60 rounded-lg p-2">
              <p className="flex items-center gap-2 text-xs font-semibold">
                <span
                  aria-hidden
                  className="size-2.5 rounded-full"
                  style={{ background: couleurJour(j) }}
                />
                {t(`${P}.day`, { n: j + 1 })} ·{" "}
                {dateDuJour(jour.date).toLocaleDateString(language, {
                  weekday: "short",
                  day: "numeric",
                  month: "short",
                })}
              </p>
              {jour.creneaux.map((creneau, c) =>
                creneau.etapes.length === 0 ? null : (
                  <div key={creneau.moment} className="mt-1.5">
                    <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                      {t(`${P}.moments.${creneau.moment}`)}
                    </p>
                    <ul className="border-border ms-1 mt-1 space-y-1 border-s ps-3">
                      {creneau.etapes.map((e, r) => {
                        const cle = cleEtape(j, c, r);
                        const Icone = ICONES[e.type];
                        const point = carte.pointDeLEtape[cle];
                        const choisie = cle === etapeChoisie;
                        return (
                          <li key={cle} className="relative">
                            <button
                              type="button"
                              ref={(el) => {
                                if (el) lignes.current.set(cle, el);
                                else lignes.current.delete(cle);
                              }}
                              aria-pressed={choisie}
                              disabled={!aUnePosition(e)}
                              onClick={() => setEtapeChoisie(choisie ? null : cle)}
                              className={`flex w-full items-start gap-2 rounded-md px-1.5 py-1 text-start text-xs transition-colors ${
                                choisie
                                  ? "bg-primary/10 ring-primary/40 ring-1"
                                  : "hover:bg-muted/60"
                              } disabled:cursor-default disabled:hover:bg-transparent`}
                            >
                              <Icone
                                aria-hidden
                                className="text-primary mt-0.5 size-3.5 shrink-0"
                              />
                              <span className="min-w-0 flex-1">
                                <span className="text-foreground block font-medium">
                                  <span className="tabular-nums">{e.heure_debut.slice(0, 5)}</span>{" "}
                                  · {titreEtape(t, e)}
                                </span>
                                <span className="text-muted-foreground block">
                                  {e.nom && e.type !== "repas"
                                    ? `${t(`${P}.types.${e.type}`)} · `
                                    : ""}
                                  {duree(t, e.duree_min)}
                                  {e.cout_estime_dt > 0 && (
                                    <span className="tabular-nums"> · {dt(e.cout_estime_dt)}</span>
                                  )}
                                </span>
                              </span>
                              {point && (
                                <span
                                  aria-label={t(`${P}.map.onMap`, { n: point.numero })}
                                  className="grid size-5 shrink-0 place-items-center rounded-full text-[10px] font-bold text-white"
                                  style={{ background: couleurJour(j) }}
                                >
                                  {point.numero}
                                </span>
                              )}
                            </button>
                            {e.type === "activite" &&
                              e.source_id &&
                              e.source.startsWith("catalog") && (
                                <a
                                  href={`/activities/${e.source_id}`}
                                  className="text-primary ms-7 text-[11px] underline-offset-2 hover:underline"
                                >
                                  {t(`${P}.see`)}
                                </a>
                              )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ),
              )}
            </li>
          ))}
        </ol>

        {avecCarte && (
          <div className="lg:sticky lg:top-3 lg:self-start">
            <CarteItineraireLoader
              donnees={carte}
              selection={pointChoisi}
              onSelect={choisirPoint}
              className="border-border h-72 overflow-hidden rounded-lg border lg:h-96"
            />
            <p className="text-muted-foreground mt-1 text-[11px]">{t(`${P}.map.hint`)}</p>
          </div>
        )}
      </div>

      <section aria-label={t(`${P}.budget.title`)} className="mt-3">
        <h4 className="text-xs font-semibold">{t(`${P}.budget.title`)}</h4>
        <dl className="mt-1 grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 text-xs">
          {postes.map((p) => (
            <div key={p} className="contents">
              <dt className="text-muted-foreground">{t(`${P}.budget.postes.${p}`)}</dt>
              <dd className="text-end tabular-nums">{dt(it.budget[p] ?? 0)}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-1 text-sm font-semibold">
          {t(`${P}.total`, { total: Math.round(it.budget.total) })}
        </p>
        {it.budget.transport_inclus === false &&
          postes.some((p) => ["vols", "transferts", "location_voiture"].includes(p)) && (
            <p className="text-muted-foreground text-[11px]">{t(`${P}.budget.transportApart`)}</p>
          )}
      </section>

      {data.assoupli && <p className="text-muted-foreground mt-1 text-xs">{t(`${P}.relaxed`)}</p>}
      {it.avertissements.map((a) => (
        <p key={a} className="text-muted-foreground text-xs">
          ⚠ {a}
        </p>
      ))}
    </section>
  );
}
