"use client";

import { useCallback, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { AlertTriangle, Loader2, MessageSquareText, Sparkles } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import {
  CHAMPS_NLU,
  cleErreurLlm,
  demandeEditable,
  estVide,
  METHODES_LLM,
  useExemplesLlm,
  useLancerComprendre,
  usePrechaufferLlm,
  type CleErreurLlm,
  type Exemple,
  type MethodeLlm,
  type ResultatComprendre,
  type VueTache,
} from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

import { ActivitesApercu } from "./ActivitesApercu";
import { Colonne, formaterValeur } from "./Colonne";
import { ResultatsMesures } from "./ResultatsMesures";
import { Signalement } from "./Signalement";

// Ordre de lancement : les règles (immédiates), puis l'hybride avant Ollama seul (un seul appel
// LLM à la fois côté serveur : l'hybride, plus rapide et utile aux activités, passe d'abord).
const ORDRE_LANCEMENT: MethodeLlm[] = ["regles", "hybride", "ollama"];

function Carte({ titre, children, className }: { titre: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("border-border bg-card rounded-2xl border p-5 shadow-sm", className)}>
      <h2 className="font-display mb-3 text-xl">{titre}</h2>
      {children}
    </section>
  );
}

/** Page temporaire « LLM test » : module 1 en direct (règles, Ollama seul, hybride). */
export function LlmTest() {
  const { t } = useHydratedTranslation();
  const exemples = useExemplesLlm();
  const prechauffage = usePrechaufferLlm();
  const lancer = useLancerComprendre();

  const [texte, setTexte] = useState("");
  const [texteAnalyse, setTexteAnalyse] = useState("");
  const [lancement, setLancement] = useState(0);
  const [taches, setTaches] = useState<Partial<Record<MethodeLlm, VueTache>>>({});
  const [erreurs, setErreurs] = useState<Partial<Record<MethodeLlm, CleErreurLlm>>>({});
  const [finies, setFinies] = useState<Partial<Record<MethodeLlm, VueTache>>>({});
  const [enCours, setEnCours] = useState(false);

  const tous = useMemo(() => [...(exemples.data?.dev ?? []), ...(exemples.data?.test ?? [])], [exemples.data]);
  const trouver = useCallback((s: string) => tous.find((e) => e.texte.trim() === s.trim()) ?? null, [tous]);
  const exempleCourant = trouver(texte);
  const exempleAnalyse = trouver(texteAnalyse);

  const analyser = async (e?: FormEvent) => {
    e?.preventDefault();
    const s = texte.trim();
    if (!s || enCours) return;
    setEnCours(true);
    setTexteAnalyse(s);
    setLancement((n) => n + 1);
    setTaches({});
    setErreurs({});
    setFinies({});
    for (const methode of ORDRE_LANCEMENT) {
      try {
        const vue = await lancer.mutateAsync({ texte: s, methode });
        setTaches((x) => ({ ...x, [methode]: vue }));
      } catch (err) {
        setErreurs((x) => ({ ...x, [methode]: cleErreurLlm(err) }));
      }
    }
    setEnCours(false);
  };

  const onFini = useCallback((methode: MethodeLlm, vue: VueTache) => {
    setFinies((x) => (x[methode]?.etat === vue.etat && x[methode]?.id === vue.id ? x : { ...x, [methode]: vue }));
  }, []);

  const resultats = useMemo(() => {
    const r: Partial<Record<MethodeLlm, ResultatComprendre>> = {};
    for (const m of METHODES_LLM) if (finies[m]?.resultat) r[m] = finies[m]!.resultat!;
    return r;
  }, [finies]);

  // Activités : demande comprise par l'hybride, ou par les règles si l'hybride a échoué.
  const hybrideFini = !!finies.hybride || !!erreurs.hybride;
  const sourceActivites: MethodeLlm | null = resultats.hybride ? "hybride" : hybrideFini && resultats.regles ? "regles" : null;
  const demandeActivites = useMemo(
    () => (sourceActivites ? demandeEditable(resultats[sourceActivites]!.predit) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sourceActivites, lancement, sourceActivites && resultats[sourceActivites]],
  );
  const libelleSource = sourceActivites
    ? sourceActivites === "hybride" && resultats.hybride?.repli
      ? t("llmTest.activities.fromFallback")
      : t(`llmTest.methods.${sourceActivites}`)
    : null;

  const ollama = prechauffage.data?.ollama ?? (prechauffage.isError ? "injoignable" : "chargement");

  return (
    <main className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-8">
      <header className="space-y-2">
        <span className="bg-accent/15 text-foreground inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold">
          <MessageSquareText aria-hidden className="size-3.5" />
          {t("llmTest.badge")}
        </span>
        <h1 className="font-display text-4xl">{t("llmTest.title")}</h1>
        <p className="text-muted-foreground max-w-3xl">{t("llmTest.subtitle")}</p>
        <p className="flex items-center gap-2 text-sm" data-testid="etat-ollama">
          {ollama === "chargement" && <Loader2 aria-hidden className="size-4 animate-spin" />}
          <span className={cn("size-2 rounded-full", ollama === "pret" ? "bg-emerald-500" : ollama === "chargement" ? "bg-amber-500" : "bg-red-500")} />
          {t(`llmTest.ollama.${ollama}`, { modele: prechauffage.data?.modele ?? "" })}
        </p>
      </header>

      <Carte titre={t("llmTest.understand.title")}>
        <form onSubmit={analyser} className="space-y-3">
          <select
            value={exempleCourant?.id ?? ""}
            onChange={(e) => {
              const ex = tous.find((x) => x.id === e.target.value);
              if (ex) setTexte(ex.texte);
            }}
            className="border-border bg-background h-10 w-full rounded-lg border px-3 text-sm"
            aria-label={t("llmTest.understand.examples")}
          >
            <option value="">{t("llmTest.understand.examples")}</option>
            {(["dev", "test"] as const).map((jeu) => (
              <optgroup key={jeu} label={t(`llmTest.understand.group.${jeu}`)}>
                {(exemples.data?.[jeu] ?? []).map((ex) => (
                  <option key={ex.id} value={ex.id}>
                    {ex.id} · {t(`dlTest.lang.${ex.langue}`, { defaultValue: ex.langue })} · {ex.texte.slice(0, 90)}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          {exemples.isError && <p role="alert" className="text-destructive text-sm">{t("llmTest.errors.unavailable")}</p>}

          {exempleCourant?.jeu === "test" && (
            <p role="note" data-testid="bandeau-test"
              className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
              {t("llmTest.understand.testWarning")}
            </p>
          )}
          {exempleCourant && <AttenduExemple exemple={exempleCourant} />}

          <textarea
            value={texte}
            onChange={(e) => setTexte(e.target.value)}
            rows={3}
            maxLength={2000}
            dir="auto"
            placeholder={t("llmTest.understand.placeholder")}
            className="border-border bg-background w-full rounded-lg border p-3 text-sm"
            aria-label={t("llmTest.understand.label")}
          />
          <button
            type="submit"
            disabled={!texte.trim() || enCours}
            aria-busy={enCours}
            className="bg-primary text-primary-foreground inline-flex items-center gap-2 rounded-full px-5 py-2 text-sm font-medium disabled:opacity-60"
          >
            {enCours ? <Loader2 aria-hidden className="size-4 animate-spin" /> : <Sparkles aria-hidden className="size-4" />}
            {t("llmTest.understand.submit")}
          </button>
          <p className="text-muted-foreground text-xs">{t("llmTest.understand.help")}</p>
        </form>

        <div className="mt-5 grid gap-4 lg:grid-cols-3">
          {METHODES_LLM.map((m) => (
            <Colonne
              key={`${m}-${lancement}`}
              methode={m}
              initiale={taches[m] ?? null}
              erreurLancement={erreurs[m] ?? null}
              onFini={onFini}
            />
          ))}
        </div>

        {texteAnalyse && Object.keys(resultats).length > 0 && (
          <div className="border-border mt-5 border-t pt-4">
            <h3 className="mb-2 text-sm font-semibold">{t("llmTest.report.title")}</h3>
            <Signalement texte={texteAnalyse} resultats={resultats} estTest={exempleAnalyse?.jeu === "test"} />
          </div>
        )}
      </Carte>

      <Carte titre={t("llmTest.activities.title")}>
        <ActivitesApercu demande={demandeActivites} source={libelleSource} />
      </Carte>

      <Carte titre={t("llmTest.results.title")}>
        <ResultatsMesures />
      </Carte>
    </main>
  );
}

function AttenduExemple({ exemple }: { exemple: Exemple }) {
  const { t } = useHydratedTranslation();
  const champs = CHAMPS_NLU.map(({ champ, lire }) => ({ champ, valeur: lire(exemple.attendu) })).filter(
    (c) => !estVide(c.valeur),
  );
  return (
    <div className="bg-muted/50 rounded-lg p-3 text-sm" data-testid="attendu">
      <p className="mb-1 font-semibold">
        {t("llmTest.understand.expected", { id: exemple.id, jeu: t(`llmTest.understand.set.${exemple.jeu}`) })}
      </p>
      <ul className="flex flex-wrap gap-x-4 gap-y-1">
        {champs.map((c) => (
          <li key={c.champ}>
            <span className="text-muted-foreground">{t(`llmTest.fields.${c.champ}`, { defaultValue: c.champ })} : </span>
            <span dir="auto">{formaterValeur(c.champ, c.valeur, t)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
