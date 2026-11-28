"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Flag, Loader2 } from "lucide-react";

import {
  cleErreurLlm,
  demandeEditable,
  useSignaler,
  type DemandeEditable,
  type MethodeLlm,
  type ResultatComprendre,
} from "@/features/llm-test/api";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

const THEMES = ["plage", "culture", "histoire", "nature", "gastronomie", "aventure", "detente", "shopping", "nautique", "desert"];
const TYPES = ["famille", "couple", "solo", "amis", "groupe"];
const BESOINS = ["oui", "non", "indifferent"];
const champClasse = "border-border bg-background h-9 w-full rounded-lg border px-2 text-sm";

const versListe = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const versNombre = (s: string) => (s.trim() === "" || Number.isNaN(Number(s)) ? null : Number(s));

/** « Signaler une erreur » : la sortie d'une méthode, modifiable, est enregistrée avec le texte
 *  dans retours_demo.jsonl (futur jeu de validation). Refusé pour un texte du jeu test. */
export function Signalement({
  texte,
  resultats,
  estTest,
}: {
  texte: string;
  resultats: Partial<Record<MethodeLlm, ResultatComprendre>>;
  estTest: boolean;
}) {
  const { t } = useHydratedTranslation();
  const signaler = useSignaler();
  const disponibles = (["hybride", "regles", "ollama"] as const).filter((m) => resultats[m]);
  const [methode, setMethode] = useState<MethodeLlm | null>(null);
  const choisie = methode && resultats[methode] ? methode : (disponibles[0] ?? null);
  const sortie = choisie ? demandeEditable(resultats[choisie]!.predit) : null;
  const [correction, setCorrection] = useState<DemandeEditable | null>(null);
  const [commentaire, setCommentaire] = useState("");
  const [ouvert, setOuvert] = useState(false);

  // Nouvelle sortie (autre texte ou autre méthode) : le formulaire repart de la sortie.
  const cleSortie = JSON.stringify(sortie);
  useEffect(() => {
    setCorrection(sortie);
    signaler.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cleSortie]);

  if (!sortie || !correction || !choisie) return null;

  if (estTest) {
    return (
      <p className="text-muted-foreground flex items-center gap-2 text-sm" data-testid="signalement-refuse">
        <Flag aria-hidden className="size-4" />
        {t("llmTest.report.testRefused")}
      </p>
    );
  }

  const maj = <K extends keyof DemandeEditable>(cle: K, valeur: DemandeEditable[K]) =>
    setCorrection((c) => (c ? { ...c, [cle]: valeur } : c));

  const envoyer = (e: FormEvent) => {
    e.preventDefault();
    if (signaler.isPending) return;
    signaler.mutate({ texte, methode: choisie, sortie, correction, commentaire: commentaire.trim() || null });
  };

  if (!ouvert) {
    return (
      <button
        type="button"
        onClick={() => setOuvert(true)}
        className="border-border hover:bg-muted inline-flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium"
      >
        <Flag aria-hidden className="size-4" />
        {t("llmTest.report.open")}
      </button>
    );
  }

  const texteChamp = (cle: "destination" | "ville_depart") => (
    <label className="space-y-1 text-xs">
      <span>{t(`llmTest.fields.${cle}`)}</span>
      <input className={champClasse} dir="auto" value={correction[cle] ?? ""}
        onChange={(e) => maj(cle, e.target.value.trim() ? e.target.value : null)} />
    </label>
  );
  const listeChamp = (cle: "autres_villes" | "activites_souhaitees") => (
    <label className="space-y-1 text-xs">
      <span>{t(`llmTest.fields.${cle}`)} ({t("llmTest.report.commaSeparated")})</span>
      <input className={champClasse} dir="auto" defaultValue={correction[cle].join(", ")}
        onChange={(e) => maj(cle, versListe(e.target.value))} />
    </label>
  );
  const nombreChamp = (cle: "duree_jours" | "budget_montant" | "nb_voyageurs" | "nb_adultes" | "nb_enfants") => (
    <label className="space-y-1 text-xs">
      <span>{t(`llmTest.fields.${cle}`)}</span>
      <input className={champClasse} type="number" min={0} value={correction[cle] ?? ""}
        onChange={(e) => maj(cle, versNombre(e.target.value))} />
    </label>
  );
  const besoinChamp = (cle: "vol" | "voiture" | "transfert") => (
    <label className="space-y-1 text-xs">
      <span>{t(`llmTest.fields.${cle}`)}</span>
      <select className={champClasse} value={correction[cle]} onChange={(e) => maj(cle, e.target.value)}>
        {BESOINS.map((b) => <option key={b} value={b}>{t(`llmTest.values.${b}`)}</option>)}
      </select>
    </label>
  );

  return (
    <form onSubmit={envoyer} className="space-y-3" aria-label={t("llmTest.report.title")}>
      <p className="text-muted-foreground text-xs">{t("llmTest.report.help")}</p>
      <label className="flex items-center gap-2 text-sm">
        {t("llmTest.report.method")}
        <select className={`${champClasse} w-auto`} value={choisie} onChange={(e) => setMethode(e.target.value as MethodeLlm)}>
          {disponibles.map((m) => <option key={m} value={m}>{t(`llmTest.methods.${m}`)}</option>)}
        </select>
      </label>
      {/* key : les listes (champs non contrôlés) repartent de la nouvelle sortie. */}
      <div key={cleSortie} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {texteChamp("destination")}
        {listeChamp("autres_villes")}
        {nombreChamp("duree_jours")}
        {nombreChamp("budget_montant")}
        {nombreChamp("nb_voyageurs")}
        {nombreChamp("nb_adultes")}
        {nombreChamp("nb_enfants")}
        <label className="space-y-1 text-xs">
          <span>{t("llmTest.fields.type_voyage")}</span>
          <select className={champClasse} value={correction.type_voyage ?? ""}
            onChange={(e) => maj("type_voyage", e.target.value || null)}>
            <option value="">—</option>
            {TYPES.map((v) => <option key={v} value={v}>{t(`home.aiPlanner.understood.types.${v}`)}</option>)}
          </select>
        </label>
        {listeChamp("activites_souhaitees")}
        {texteChamp("ville_depart")}
        {besoinChamp("vol")}
        {besoinChamp("voiture")}
        {besoinChamp("transfert")}
      </div>
      <fieldset className="space-y-1">
        <legend className="text-xs">{t("llmTest.fields.preferences")}</legend>
        <div className="flex flex-wrap gap-3">
          {THEMES.map((th) => (
            <label key={th} className="flex items-center gap-1 text-sm">
              <input type="checkbox" checked={correction.preferences.includes(th)}
                onChange={(e) => maj("preferences", e.target.checked
                  ? [...correction.preferences, th] : correction.preferences.filter((p) => p !== th))} />
              {t(`home.aiPlanner.understood.themes.${th}`)}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="block space-y-1 text-xs">
        <span>{t("llmTest.report.comment")}</span>
        <textarea className="border-border bg-background w-full rounded-lg border p-2 text-sm" rows={2} maxLength={500}
          dir="auto" value={commentaire} onChange={(e) => setCommentaire(e.target.value)} />
      </label>
      <p className="text-muted-foreground text-xs">{t("llmTest.report.privacy")}</p>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" disabled={signaler.isPending} aria-busy={signaler.isPending}
          className="bg-primary text-primary-foreground inline-flex items-center gap-2 rounded-full px-4 py-2 text-sm font-medium disabled:opacity-60">
          {signaler.isPending ? <Loader2 aria-hidden className="size-4 animate-spin" /> : <Flag aria-hidden className="size-4" />}
          {t("llmTest.report.submit")}
        </button>
        {signaler.isSuccess && (
          <p role="status" className="text-sm text-emerald-800">
            {t("llmTest.report.saved", {
              champs: signaler.data.champs_corriges.map((c) => t(`llmTest.fields.${c}`)).join(", ") || "—",
            })}
          </p>
        )}
        {signaler.isError && (
          <p role="alert" className="text-destructive text-sm">{t(`llmTest.errors.${cleErreurLlm(signaler.error)}`)}</p>
        )}
      </div>
    </form>
  );
}
