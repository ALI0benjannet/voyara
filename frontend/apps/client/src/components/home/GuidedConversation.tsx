"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import { Check, Loader2, MapPinned, Minus, Plus, RotateCcw, Send, Sparkles } from "lucide-react";

import { cleErreurComprendre } from "@/features/ai/comprendre";
import {
  useItineraire,
  useTourDialogue,
  type LigneRecapitulatif,
  type Question,
  type ReponseClient,
  type ReponseItineraire,
  type ReponseTour,
} from "@/features/ai/planifier";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

import { DestinationPicker } from "./DestinationPicker";

type T = ReturnType<typeof useHydratedTranslation>["t"];

interface Echange {
  question: Question;
  reponse: string; // ce que le voyageur a répondu, tel qu'affiché
}

const P = "home.aiPlanner.dialogue";

/** Libellés de cuisine enregistrés dans la demande (app/dialogue/questions.py, `CUISINES`) → identifiants. */
const CUISINES_IDS: Record<string, string> = {
  "cuisine tunisienne": "tunisienne",
  "poisson et fruits de mer": "poisson",
  "cuisine végétarienne": "vegetarienne",
  "street food": "street_food",
  "restaurant gastronomique": "gastronomique",
};

/** Libellé d'un identifiant de choix (traduit ici, jamais par le serveur). */
export function libelleChoix(t: T, champ: string, id: string): string {
  if (champ === "duree") return t("home.aiPlanner.understood.days", { count: Number(id) });
  if (champ === "voyageurs") {
    const [adultes, enfants] = id.split("+").map(Number);
    const a = t("home.aiPlanner.understood.adults", { count: adultes });
    return enfants ? `${a} + ${t("home.aiPlanner.understood.children", { count: enfants })}` : a;
  }
  if (champ === "activites") return t(`home.aiPlanner.understood.themes.${id}`);
  if (champ === "budget")
    return id === "sans_limite"
      ? t("home.aiPlanner.understood.unlimited")
      : t(`${P}.upTo`, { montant: id });
  return t(`${P}.choices.${champ}.${id}`);
}

/** Texte affiché dans la bulle du voyageur pour une réponse donnée. */
function texteReponse(t: T, q: Question, r: ReponseClient): string {
  if (r.texte) return r.texte;
  if (r.ville) return r.ville;
  if (r.date_choisie) return new Date(r.date_choisie).toLocaleDateString();
  if (r.sans_limite) return t("home.aiPlanner.understood.unlimited");
  if (r.adultes !== undefined)
    return libelleChoix(t, "voyageurs", `${r.adultes}+${r.enfants ?? 0}`);
  if (r.nombre !== undefined)
    return q.champ === "duree" ? libelleChoix(t, "duree", String(r.nombre)) : `${r.nombre} DT`;
  return (r.choix ?? []).map((c) => libelleChoix(t, q.champ, c)).join(", ");
}

const boutonPrincipal =
  "presse bg-primary text-primary-foreground hover:bg-primary-hover focus-visible:ring-primary inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-semibold focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60";
const pastille =
  "presse border-border bg-card focus-visible:ring-primary rounded-full border px-3 py-1.5 text-sm font-medium focus-visible:ring-2 focus-visible:outline-none [@media(hover:hover)]:hover:border-primary";

/** Zone de réponse : une forme par format de question (quiz, suggestions, curseur, compteurs, lieu, date, texte). */
function ZoneReponse({
  q,
  envoyer,
  occupe,
}: {
  q: Question;
  envoyer: (r: ReponseClient) => void;
  occupe: boolean;
}) {
  const { t } = useHydratedTranslation();
  const b = q.bornes;
  const [nombre, setNombre] = useState<number>(Number(b.defaut ?? b.min ?? 1));
  const [adultes, setAdultes] = useState(2);
  const [enfants, setEnfants] = useState(0);
  const [selection, setSelection] = useState<string[]>([]);
  const [texte, setTexte] = useState("");
  const [ville, setVille] = useState<string | null>(null);
  const [jour, setJour] = useState("");
  const base = { champ: q.champ } as const;

  if (q.format === "choix_unique")
    return (
      <div
        role="radiogroup"
        aria-label={t(`${P}.questions.${q.champ}.${q.variante}`)}
        className="flex flex-wrap gap-2"
      >
        {q.choix.map((c) => (
          <button
            key={c}
            type="button"
            role="radio"
            aria-checked={false}
            disabled={occupe}
            onClick={() => envoyer({ ...base, choix: [c] })}
            className={pastille}
          >
            {libelleChoix(t, q.champ, c)}
          </button>
        ))}
      </div>
    );

  if (q.format === "choix_multiple")
    return (
      <div className="space-y-3">
        <div className="flex flex-wrap gap-2">
          {q.choix.map((c) => {
            const pris = selection.includes(c);
            return (
              <button
                key={c}
                type="button"
                aria-pressed={pris}
                disabled={occupe}
                onClick={() =>
                  setSelection((s) =>
                    pris
                      ? s.filter((x) => x !== c)
                      : c === "aucune"
                        ? ["aucune"]
                        : [...s.filter((x) => x !== "aucune"), c],
                  )
                }
                className={`${pastille} ${pris ? "border-primary bg-primary/10 text-primary" : ""}`}
              >
                {pris && <Check aria-hidden className="me-1 inline size-3.5" />}
                {libelleChoix(t, q.champ, c)}
              </button>
            );
          })}
        </div>
        <button
          type="button"
          disabled={occupe || !selection.length}
          className={boutonPrincipal}
          onClick={() => envoyer({ ...base, choix: selection })}
        >
          <Check aria-hidden className="size-4" /> {t(`${P}.validate`)}
        </button>
      </div>
    );

  if (q.format === "curseur") {
    const budget = q.champ === "budget";
    return (
      <div className="space-y-3">
        <label className="flex items-center gap-3">
          <input
            type="range"
            min={Number(b.min)}
            max={Number(b.max)}
            step={Number(b.pas)}
            value={nombre}
            onChange={(e) => setNombre(Number(e.target.value))}
            disabled={occupe}
            aria-label={t(`${P}.questions.${q.champ}.${q.variante}`)}
            className="accent-primary flex-1"
          />
          <output className="text-foreground min-w-24 text-end text-sm font-semibold tabular-nums">
            {budget ? `${nombre} DT` : libelleChoix(t, "duree", String(nombre))}
          </output>
        </label>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={occupe}
            className={boutonPrincipal}
            onClick={() => envoyer({ ...base, nombre })}
          >
            <Check aria-hidden className="size-4" /> {t(`${P}.validate`)}
          </button>
          {budget && (
            <button
              type="button"
              disabled={occupe}
              className={pastille}
              onClick={() => envoyer({ ...base, sans_limite: true })}
            >
              {t("home.aiPlanner.understood.unlimited")}
            </button>
          )}
        </div>
      </div>
    );
  }

  if (q.format === "compteurs") {
    const compteur = (
      libelle: string,
      v: number,
      set: (n: number) => void,
      min: number,
      max: number,
    ) => (
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm">{libelle}</span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-label={`${libelle} −`}
            disabled={occupe || v <= min}
            onClick={() => set(v - 1)}
            className={`${pastille} p-1.5`}
          >
            <Minus aria-hidden className="size-3.5" />
          </button>
          <span aria-live="polite" className="w-6 text-center text-sm font-semibold tabular-nums">
            {v}
          </span>
          <button
            type="button"
            aria-label={`${libelle} +`}
            disabled={occupe || v >= max}
            onClick={() => set(v + 1)}
            className={`${pastille} p-1.5`}
          >
            <Plus aria-hidden className="size-3.5" />
          </button>
        </div>
      </div>
    );
    return (
      <div className="space-y-2">
        {compteur(
          t(`${P}.adults`),
          adultes,
          setAdultes,
          Number(b.adultes_min ?? 1),
          Number(b.adultes_max ?? 20),
        )}
        {compteur(
          t(`${P}.children`),
          enfants,
          setEnfants,
          Number(b.enfants_min ?? 0),
          Number(b.enfants_max ?? 10),
        )}
        <button
          type="button"
          disabled={occupe}
          className={boutonPrincipal}
          onClick={() => envoyer({ ...base, adultes, enfants })}
        >
          <Check aria-hidden className="size-4" /> {t(`${P}.validate`)}
        </button>
      </div>
    );
  }

  if (q.format === "lieu")
    return (
      <div className="space-y-3">
        <DestinationPicker
          valeur={ville}
          onChange={(v) => setVille(v)}
          autoFocus
          avecPosition={q.champ === "ville_depart"}
          etiquette={t(`${P}.questions.${q.champ}.${q.variante}`)}
        />
        <button
          type="button"
          disabled={occupe || !ville}
          className={boutonPrincipal}
          onClick={() => ville && envoyer({ ...base, ville })}
        >
          <Check aria-hidden className="size-4" /> {t(`${P}.validate`)}
        </button>
      </div>
    );

  if (q.format === "date")
    return (
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="date"
          value={jour}
          min={new Date().toISOString().slice(0, 10)}
          disabled={occupe}
          onChange={(e) => setJour(e.target.value)}
          aria-label={t(`${P}.questions.${q.champ}.${q.variante}`)}
          className="border-border bg-background rounded-xl border px-3 py-2 text-sm"
        />
        <button
          type="button"
          disabled={occupe || !jour}
          className={boutonPrincipal}
          onClick={() => envoyer({ ...base, date_choisie: jour })}
        >
          <Check aria-hidden className="size-4" /> {t(`${P}.validate`)}
        </button>
      </div>
    );

  const soumettre = (e: FormEvent) => {
    e.preventDefault();
    if (texte.trim()) envoyer({ ...base, texte: texte.trim() });
  };
  return (
    <form onSubmit={soumettre} className="flex items-center gap-2">
      <input
        type="text"
        value={texte}
        onChange={(e) => setTexte(e.target.value)}
        maxLength={500}
        disabled={occupe}
        autoFocus
        placeholder={t(`${P}.freePlaceholder`)}
        aria-label={t(`${P}.questions.${q.champ}.${q.variante}`)}
        className="border-border bg-background focus:border-primary min-w-0 flex-1 rounded-xl border px-3 py-2 text-sm transition-[border-color] duration-150 focus:outline-none"
      />
      <button type="submit" disabled={occupe || !texte.trim()} className={boutonPrincipal}>
        <Send aria-hidden className="size-4 rtl:-scale-x-100" /> {t(`${P}.send`)}
      </button>
    </form>
  );
}

function valeurRecap(t: T, l: LigneRecapitulatif): string {
  const v = l.valeur as never;
  switch (l.champ) {
    case "duree":
      return libelleChoix(t, "duree", String(v));
    case "voyageurs": {
      const o = v as { adultes?: number; enfants?: number } | number;
      return typeof o === "number"
        ? t("home.aiPlanner.understood.people", { count: o })
        : libelleChoix(t, "voyageurs", `${o.adultes ?? 2}+${o.enfants ?? 0}`);
    }
    case "budget":
      return v === "sans_limite" ? t("home.aiPlanner.understood.unlimited") : `${v} DT`;
    case "activites":
      return (v as string[])
        .map((x) => t(`home.aiPlanner.understood.themes.${x}`, { defaultValue: x }))
        .join(", ");
    case "cuisine":
      return (v as string[])
        .map((x) => (CUISINES_IDS[x] ? libelleChoix(t, "cuisine", CUISINES_IDS[x]) : x))
        .join(", ");
    case "deplacement": {
      const d = v as { voiture: string; transfert: string; marche_max: number | null };
      if (d.voiture === "oui") return t(`${P}.choices.deplacement.voiture`);
      if (d.transfert === "oui") return t(`${P}.choices.deplacement.taxi`);
      if (d.marche_max === 1) return t(`${P}.choices.deplacement.peu_marcher`);
      if (d.marche_max === 3) return t(`${P}.choices.deplacement.a_pied`);
      return t(`${P}.recap.indifferent`);
    }
    case "date_debut":
      return new Date(String(v)).toLocaleDateString();
    default:
      return String(v);
  }
}

function Itineraire({ data }: { data: ReponseItineraire }) {
  const { t } = useHydratedTranslation();
  const it = data.itineraire;
  return (
    <section
      aria-label={t(`${P}.itinerary.title`)}
      className="entree-douce border-border mt-3 rounded-xl border p-3"
    >
      <h3 className="text-foreground flex items-center gap-2 text-sm font-semibold">
        <MapPinned aria-hidden className="text-primary size-4" /> {t(`${P}.itinerary.title`)}
      </h3>
      {data.hebergement?.titre && (
        <p className="text-muted-foreground mt-1 text-xs">
          {t(`${P}.itinerary.hotel`, { titre: data.hebergement.titre })}
        </p>
      )}
      <ol className="mt-2 space-y-2">
        {it.jours.map((jour, i) => (
          <li key={jour.date} className="bg-background/60 rounded-lg p-2">
            <p className="text-xs font-semibold">
              {t(`${P}.itinerary.day`, { n: i + 1 })} · {new Date(jour.date).toLocaleDateString()}
            </p>
            <ul className="mt-1 space-y-0.5">
              {jour.creneaux
                .flatMap((c) => c.etapes)
                .map((e, j) => (
                  <li
                    key={j}
                    className="text-muted-foreground flex items-center justify-between gap-2 text-xs"
                  >
                    <span>
                      <span className="text-foreground tabular-nums">
                        {e.heure_debut.slice(0, 5)}
                      </span>{" "}
                      · {t(`${P}.itinerary.types.${e.type}`)}
                      {e.type === "activite" && e.source_id && e.source.startsWith("catalog") && (
                        <a
                          href={`/activities/${e.source_id}`}
                          className="text-primary ms-1 underline-offset-2 hover:underline"
                        >
                          {t(`${P}.itinerary.see`)}
                        </a>
                      )}
                    </span>
                    {e.cout_estime_dt > 0 && (
                      <span className="tabular-nums">{Math.round(e.cout_estime_dt)} DT</span>
                    )}
                  </li>
                ))}
            </ul>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-sm font-semibold">
        {t(`${P}.itinerary.total`, { total: Math.round(it.budget.total) })}
      </p>
      {data.assoupli && (
        <p className="text-muted-foreground text-xs">{t(`${P}.itinerary.relaxed`)}</p>
      )}
      {it.avertissements.map((a) => (
        <p key={a} className="text-muted-foreground text-xs">
          ⚠ {a}
        </p>
      ))}
    </section>
  );
}

/** Conversation guidée : une question, une réponse, au plus 4 questions, puis récapitulatif et itinéraire.
 *  L'alternance est garantie des deux côtés : la saisie est bloquée pendant chaque tour, et le serveur
 *  refuse (409) toute réponse qui ne correspond pas à la question posée. */
export function GuidedConversation({
  depart,
  onRecommencer,
}: {
  depart: ReponseTour;
  onRecommencer: () => void;
}) {
  const { t } = useHydratedTranslation();
  const [etat, setEtat] = useState<ReponseTour>(depart);
  const [echanges, setEchanges] = useState<Echange[]>([]);
  const tour = useTourDialogue();
  const itineraire = useItineraire();
  const q = etat.question;

  const envoyer = (r: ReponseClient) => {
    if (!q || tour.isPending) return; // jamais deux réponses pour une question
    tour.mutate(
      { demande: etat.demande, etat: etat.etat, reponse: r },
      {
        onSuccess: (suivant) => {
          setEchanges((e) => [...e, { question: q, reponse: texteReponse(t, q, r) }]);
          setEtat(suivant);
        },
      },
    );
  };

  const bulle = (contenu: ReactNode, voyageur = false, cle?: string) => (
    <div key={cle} className={`entree-douce flex ${voyageur ? "justify-end" : "justify-start"}`}>
      <p
        className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
          voyageur
            ? "bg-primary text-primary-foreground rounded-ee-sm"
            : "bg-background/80 text-foreground border-border rounded-es-sm border"
        }`}
      >
        {contenu}
      </p>
    </div>
  );

  return (
    <div className="mt-3 space-y-2" aria-live="polite">
      {echanges.map((e, i) => (
        <div key={i} className="space-y-2">
          {bulle(t(`${P}.questions.${e.question.champ}.${e.question.variante}`))}
          {bulle(e.reponse, true)}
        </div>
      ))}

      {q && (
        <div key={`${q.numero}-${q.champ}`} className="entree-douce space-y-2">
          <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
            {t(`${P}.progress`, { n: q.numero, max: q.maximum })}
          </p>
          {bulle(
            <>
              {q.reposee && <span className="block text-xs opacity-80">{t(`${P}.rephrased`)}</span>}
              {t(`${P}.questions.${q.champ}.${q.variante}`)}
            </>,
          )}
          <div className="ps-1 pt-1">
            <ZoneReponse
              key={`${q.numero}-${q.champ}`}
              q={q}
              envoyer={envoyer}
              occupe={tour.isPending}
            />
          </div>
          {tour.isPending && (
            <p className="text-muted-foreground inline-flex items-center gap-2 text-xs">
              <Loader2 aria-hidden className="size-3.5 animate-spin" /> {t(`${P}.thinking`)}
            </p>
          )}
          {tour.isError && (
            <p role="alert" className="text-destructive text-xs font-medium">
              {t(`home.aiPlanner.errors.${cleErreurComprendre(tour.error)}`)}
            </p>
          )}
        </div>
      )}

      {etat.termine && (
        <section className="entree-douce border-border bg-background/60 rounded-xl border p-3">
          <h3 className="text-sm font-semibold">{t(`${P}.recap.title`)}</h3>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            {etat.recapitulatif.map((l) => (
              <div key={l.champ} className="contents">
                <dt className="text-muted-foreground">{t(`${P}.recap.fields.${l.champ}`)}</dt>
                <dd className="text-foreground">
                  {valeurRecap(t, l)}
                  {l.par_defaut && (
                    <span className="bg-gold/20 ms-2 rounded-full px-2 py-0.5 text-[11px] font-semibold">
                      {t(`${P}.recap.default`)}
                    </span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
          <div className="mt-3 flex flex-wrap gap-2">
            {!itineraire.isSuccess && (
              <button
                type="button"
                disabled={itineraire.isPending}
                aria-busy={itineraire.isPending}
                onClick={() => itineraire.mutate(etat.demande)}
                className={boutonPrincipal}
              >
                {itineraire.isPending ? (
                  <Loader2 aria-hidden className="size-4 animate-spin" />
                ) : (
                  <Sparkles aria-hidden className="size-4" />
                )}
                {itineraire.isPending ? t(`${P}.itinerary.loading`) : t(`${P}.recap.build`)}
              </button>
            )}
            <button type="button" onClick={onRecommencer} className={pastille}>
              <RotateCcw aria-hidden className="me-1 inline size-3.5" /> {t(`${P}.recap.restart`)}
            </button>
          </div>
          {itineraire.isError && (
            <p role="alert" className="text-destructive mt-2 text-xs font-medium">
              {t(`${P}.itinerary.error`)}
            </p>
          )}
          {itineraire.isSuccess && <Itineraire data={itineraire.data} />}
        </section>
      )}
    </div>
  );
}
