// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@voyara/i18n";
import ar from "@voyara/i18n/locales/ar/common.json";
import en from "@voyara/i18n/locales/en/common.json";
import fr from "@voyara/i18n/locales/fr/common.json";

import { estVide, type LigneComparaison, type VueTache } from "@/features/llm-test/api";

import { LlmTest } from "./LlmTest";

// Appels réseau simulés au niveau du client axios partagé (@voyara/api).
const get = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
vi.mock("@voyara/api/axios", () => ({ api: { get, post } }));

const PHRASE = "je besoin de vaccance a tunis;hammemet 4jrs avec ma femme et deux petites enfants";
const ATTENDU = {
  destination: "Djerba", autres_villes: [], duree_jours: 3, nb_voyageurs: 2, type_voyage: "couple",
  preferences: ["plage"], contraintes: {}, besoins_transport: { vol: "indifferent", voiture: "indifferent", transfert: "indifferent" },
  preferences_transport: {}, champs_manquants: [], langue: "fr",
};
const DEV = { id: "H-001", jeu: "dev", langue: "fr", texte: "Djerba 3 jours en couple, plage", date_reference: "2026-11-07", attendu: ATTENDU };
const TEST = { id: "G-101", jeu: "test", langue: "fr", texte: "Une famille de 5 à Djerba", date_reference: "2026-11-07", attendu: ATTENDU };

const RESULTATS = {
  lignes: [
    { methode: "hybride", jeu: "test", fichier: "nlu_hybride_test.csv", mesure: true, n: 115, f1_macro: 0.841,
      ic_macro: [0.81, 0.867], f1_transport: 0.831, ic_transport: [0.753, 0.89], latence_s: 20.8,
      conditions_api: { delai_s: 25, depassements: 20, total: 115, f1_macro: 0.841 } },
    { methode: "ollama", jeu: "test", fichier: "nlu_ollama_test.csv", mesure: false },
  ],
  par_champ_ech30: {},
};

/** Réponse simulée de POST /api/ai/recommander (module 3). */
const RAISONS = { fr: ["15 DT par personne, dans votre budget.", "Adapté aux familles."], en: ["15 DT per person, within your budget.", "Suitable for families."], ar: ["15 دينار للشخص، ضمن ميزانيتك.", "مناسب للعائلات."] };
const COMPOSANTES = { pertinence: { valeur: 1, poids: 0.4, contribution: 0.4, faits: {} }, note: { valeur: null, poids: 0, contribution: 0, faits: {} } };
const RECO = {
  requetes: { activites: "plage", hebergements: "hébergement" },
  activites: [{ rang: 1, source: "activite", source_id: 31, titre: "Stand-up paddle à la plage de la Seguia", ville: "Djerba", type: "Mer",
    prix: 15, devise: "DT", lien: "/activities/31", score: 0.81, composantes: COMPOSANTES, raisons: RAISONS, rang_recherche: 1, redondance_mmr: 0, attributs: {} }],
  hebergements: [],
  transport: [{ cle: "vol_aller", type: "vol", statut: "ok", priorite: "prix", avertissement: null, nb_offres: 1, options: [{ rang: 1, score: 1,
    score_confort: 1, composantes: {}, raisons: { fr: ["Le moins cher : 192 DT par personne."], en: ["Cheapest."], ar: ["الأرخص."] },
    offre: { aeroport_depart: "TUN", aeroport_arrivee: "DJE", depart_le: "2026-12-10T07:00:00+01:00", arrivee_le: "2026-12-10T08:05:00+01:00", escales: 0, prix_total: 384 } }] }],
  budget: { total_dt: 1200, transport_dt: 384, transport_deduit: true, restant_dt: 816, cible_activite_dt: 34, cible_nuit_dt: 122.4, nb_personnes: 2, illimite: false },
  meteo: null, exclus: { capacite: 0 }, nb_candidats: { activites: 37, hebergements: 6 }, mode_recherche: "hybride",
  avertissements: ["météo de Djerba pas encore en cache : critère ignoré (chargement lancé)"], parametres_version: "2026-11-30", latence_ms: 240,
};

function comparaison(juste: boolean | null): LigneComparaison[] {
  return [
    { champ: "destination", predit: "Djerba", attendu: juste === null ? null : "Djerba", juste: juste === null ? null : true },
    { champ: "nb_voyageurs", predit: 4, attendu: juste === null ? null : 2, juste: juste === null ? null : false },
  ];
}

function vue(methode: VueTache["methode"], etat: VueTache["etat"], juste: boolean | null = true, extra = {}): VueTache {
  const termine = etat === "termine";
  return {
    id: `id-${methode}`, methode, etat, ecoule_ms: 1200, attente_ms: 0, erreur: null,
    resultat: termine
      ? {
          reponse: { methode: methode === "ollama" ? "llm" : methode, provider: "ollama", latence_ms: 1200,
            question_clarification: "À quelle date partez-vous ?", champs_manquants: ["date_debut"], avertissements: [],
            demande: { destination: "Djerba", nb_voyageurs: 4, preferences: ["plage"], langue: "fr" } },
          predit: { destination: "Djerba", nb_voyageurs: 4, autres_villes: [], preferences: ["plage"], besoins_transport: {} },
          repli: false, au_dela_delai_api: false, delai_api_s: 25, comparaison: comparaison(juste),
          exemple: juste === null ? null : { id: "H-001", jeu: "dev" },
        }
      : null,
    ...extra,
  };
}

function erreurHttp(status: number) {
  return new AxiosError("échec", "ERR_BAD_RESPONSE", undefined, undefined, {
    status, statusText: "", data: {}, headers: {}, config: { headers: new AxiosHeaders() },
  });
}

/** Réponses par défaut ; `surcharges[methode]` remplace la réponse du POST comprendre. */
function brancher({ juste = true as boolean | null, postComprendre = {} as Record<string, unknown>, resultatsKo = false } = {}) {
  get.mockImplementation((url: string) => {
    if (url.endsWith("/exemples")) return Promise.resolve({ data: { dev: [DEV], test: [TEST] } });
    if (url.endsWith("/resultats")) return resultatsKo ? Promise.reject(erreurHttp(503)) : Promise.resolve({ data: RESULTATS });
    const methode = url.split("id-")[1] as VueTache["methode"];
    return Promise.resolve({ data: vue(methode, "termine", juste) });
  });
  post.mockImplementation((url: string, corps?: { methode?: VueTache["methode"] }) => {
    if (url.endsWith("/prechauffer")) return Promise.resolve({ data: { ollama: "pret", modele: "qwen2.5:3b" } });
    if (url.endsWith("/recommander")) return Promise.resolve({ data: RECO });
    if (url.endsWith("/recommander/reformuler")) return Promise.resolve({ data: { langue: "fr", phrases: ["Reformulée sans changer 15 DT."], repli: false, motif: null, provider: "ollama", latence_ms: 9000 } });
    if (url.endsWith("/signaler")) return Promise.resolve({ data: { enregistre: true, champs_corriges: ["nb_voyageurs"] } });
    const m = corps!.methode!;
    if (m in postComprendre) {
      const r = postComprendre[m];
      return r instanceof Error ? Promise.reject(r) : Promise.resolve({ data: r });
    }
    return Promise.resolve({ data: m === "regles" ? vue("regles", "termine", juste) : vue(m, "en_cours", juste) });
  });
}

function afficher() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false }, queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LlmTest />
    </QueryClientProvider>,
  );
}

async function analyser(texte: string) {
  fireEvent.change(screen.getByRole("textbox", { name: "Demande de voyage" }), { target: { value: texte } });
  fireEvent.click(screen.getByRole("button", { name: /Comprendre avec les 3 méthodes/ }));
}

beforeAll(async () => {
  await i18n.changeLanguage("fr");
});
beforeEach(() => {
  get.mockReset();
  post.mockReset();
});
afterEach(() => cleanup());

describe("LlmTest — page de validation LLM", () => {
  it("affiche trois colonnes, lance les 3 méthodes et suit les calculs en arrière-plan", async () => {
    brancher();
    afficher();
    expect(screen.getByTestId("colonne-regles")).toBeTruthy();
    expect(screen.getByTestId("colonne-ollama")).toBeTruthy();
    expect(screen.getByTestId("colonne-hybride")).toBeTruthy();
    await analyser(PHRASE);

    await waitFor(() => expect(post.mock.calls.filter(([u]) => u.endsWith("/comprendre")).length).toBe(3));
    expect(post.mock.calls.filter(([u]) => u.endsWith("/comprendre")).map(([, c]) => c.methode)).toEqual([
      "regles", "hybride", "ollama",
    ]);
    // Règles : déjà terminé ; hybride et Ollama : en cours, puis terminés après interrogation (GET).
    const hybride = screen.getByTestId("colonne-hybride");
    await waitFor(() => expect(within(hybride).getByTestId("methode-effective").textContent).toBe("Méthode : hybride"), {
      timeout: 4000,
    });
    expect(get.mock.calls.some(([u]) => u.endsWith("/comprendre/id-hybride"))).toBe(true);
    expect(within(hybride).getByText(/À quelle date partez-vous/)).toBeTruthy();
    // Recommandation (module 3) lancée avec la DemandeVoyage complète comprise par l'hybride.
    await screen.findByText("Stand-up paddle à la plage de la Seguia");
    const appel = post.mock.calls.find(([u]) => u.endsWith("/recommander"))!;
    expect(appel[1]).toEqual({ demande: { destination: "Djerba", nb_voyageurs: 4, preferences: ["plage"], langue: "fr" }, transport: true });
    expect(screen.getByText("15 DT par personne, dans votre budget.")).toBeTruthy();
    expect(screen.getByTestId("transport-vol_aller").textContent).toContain("TUN → DJE");
    expect(screen.getByTestId("reco-avertissements").textContent).toContain("météo");
    expect(screen.getByTestId("composante-note").textContent).toContain("non applicable");
  });

  it("colore chaque champ : vert si juste, rouge si faux, avec la valeur attendue", async () => {
    brancher({ juste: true });
    afficher();
    await analyser(PHRASE);
    const regles = screen.getByTestId("colonne-regles");
    await waitFor(() => expect(regles.querySelector('[data-champ="destination"]')).toBeTruthy());
    const juste = regles.querySelector('[data-champ="destination"]')!;
    const faux = regles.querySelector('[data-champ="nb_voyageurs"]')!;
    expect(juste.getAttribute("data-juste")).toBe("true");
    expect(juste.className).toContain("bg-emerald-50");
    expect(faux.getAttribute("data-juste")).toBe("false");
    expect(faux.className).toContain("bg-red-50");
    expect(faux.textContent).toContain("Attendu : 2");
    expect(within(regles).getByTestId("score-colonne").textContent).toContain("1 champ(s) juste(s) sur 2");
  });

  it("phrase libre : aucune couleur", async () => {
    brancher({ juste: null });
    afficher();
    await analyser(PHRASE);
    const regles = screen.getByTestId("colonne-regles");
    await waitFor(() => expect(regles.querySelector('[data-champ="destination"]')).toBeTruthy());
    expect(regles.querySelector('[data-champ="nb_voyageurs"]')!.getAttribute("data-juste")).toBe("inconnu");
    expect(regles.querySelector(".bg-red-50")).toBeNull();
  });

  it("exemple du test : bandeau d'avertissement, annotation attendue et signalement refusé", async () => {
    brancher();
    afficher();
    const menu = await screen.findByRole("combobox", { name: "Exemples annotés…" });
    await waitFor(() => expect(within(menu).getAllByRole("option").length).toBe(3));
    expect(menu.querySelectorAll("optgroup")[1].getAttribute("label")).toBe("Test : démonstration uniquement");

    fireEvent.change(menu, { target: { value: "H-001" } });
    expect(screen.queryByTestId("bandeau-test")).toBeNull();
    expect(screen.getByTestId("attendu").textContent).toContain("H-001");

    fireEvent.change(menu, { target: { value: "G-101" } });
    expect(screen.getByTestId("bandeau-test")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Comprendre avec les 3 méthodes/ }));
    await screen.findByTestId("signalement-refuse");
    expect(screen.queryByRole("button", { name: "Signaler une erreur" })).toBeNull();
  });

  it("signale une erreur sur une phrase libre avec la correction saisie", async () => {
    brancher({ juste: null });
    afficher();
    await analyser(PHRASE);
    fireEvent.click(await screen.findByRole("button", { name: "Signaler une erreur" }));
    const formulaire = screen.getByRole("form", { name: "4. Signaler une erreur" });
    fireEvent.change(within(formulaire).getByRole("spinbutton", { name: "Voyageurs" }), { target: { value: "4" } });
    fireEvent.click(within(formulaire).getByRole("button", { name: "Enregistrer le signalement" }));
    await screen.findByText(/signalement enregistré/);
    const [, corps] = post.mock.calls.find(([u]) => u.endsWith("/signaler"))!;
    expect(corps.texte).toBe(PHRASE);
    expect(corps.correction.nb_voyageurs).toBe(4);
    expect(corps.sortie.destination).toBe("Djerba");
  });

  it("refus 409 du serveur affiché sans planter", async () => {
    brancher({ juste: null });
    afficher();
    post.mockImplementationOnce(() => Promise.resolve({ data: { ollama: "pret", modele: "qwen2.5:3b" } }));
    await analyser(PHRASE);
    const base = post.getMockImplementation()!;
    post.mockImplementation((url: string, c?: unknown) =>
      url.endsWith("/signaler") ? Promise.reject(erreurHttp(409)) : base(url, c));
    fireEvent.click(await screen.findByRole("button", { name: "Signaler une erreur" }));
    fireEvent.change(screen.getByRole("spinbutton", { name: "Voyageurs" }), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le signalement" }));
    expect((await screen.findByText("Refusé : texte du jeu test.")).getAttribute("role")).toBe("alert");
  });

  it("erreurs : 429 au lancement, service indisponible pour les résultats", async () => {
    brancher({ postComprendre: { ollama: erreurHttp(429) }, resultatsKo: true });
    afficher();
    await analyser(PHRASE);
    const ollama = screen.getByTestId("colonne-ollama");
    expect((await within(ollama).findByText("Trop de demandes : patientez une minute.")).getAttribute("role")).toBe("alert");
    await screen.findAllByText(/Le service IA ne répond pas/);
    // Les autres colonnes continuent.
    await waitFor(() => expect(screen.getByTestId("colonne-regles").querySelector("[data-champ]")).toBeTruthy());
  });

  it("résultats mesurés : chiffres lus et ligne non mesurée", async () => {
    brancher();
    afficher();
    const tableau = await screen.findByTestId("tableau-resultats");
    expect(tableau.textContent).toContain("0.841");
    expect(tableau.textContent).toContain("[0.810 ; 0.867]");
    expect(tableau.textContent).toContain("20/115 au-delà de 25 s");
    expect(tableau.textContent).toContain("Non mesuré");
  });

  it("recommandation : reformulation facultative par le LLM", async () => {
    brancher();
    afficher();
    await analyser(PHRASE);
    await screen.findByText("Stand-up paddle à la plage de la Seguia");
    fireEvent.click(screen.getAllByRole("button", { name: /Reformuler/ })[0]);
    await screen.findByText("Reformulée sans changer 15 DT.");
    expect(screen.getByText("Reformulé par ollama")).toBeTruthy();
    expect(post.mock.calls.find(([u]) => u.endsWith("/reformuler"))![1]).toEqual({
      langue: "fr", phrases: RAISONS.fr,
    });
  });

  it("recommandation : raisons affichées dans la langue de l'interface (arabe)", async () => {
    brancher();
    afficher();
    await analyser(PHRASE);
    await screen.findByText("Stand-up paddle à la plage de la Seguia");
    try {
      await act(() => i18n.changeLanguage("ar"));
      await screen.findByText("15 دينار للشخص، ضمن ميزانيتك.");
      expect(screen.getByText("مناسب للعائلات.")).toBeTruthy();
      expect(screen.getByText(ar.llmTest.reco.activities)).toBeTruthy();
    } finally {
      await i18n.changeLanguage("fr");
    }
  });

  it("valeurs vides comme scripts/evaluer_nlu.py (0 == False en Python)", () => {
    expect([null, false, 0, "indifferent", []].every(estVide)).toBe(true);
    expect([1, "non", ["plage"], "Djerba"].some(estVide)).toBe(false);
  });

  it("clés llmTest identiques en fr, en et ar", () => {
    const cles = (o: object, p = ""): string[] =>
      Object.entries(o).flatMap(([k, v]) => (v && typeof v === "object" ? cles(v, `${p}${k}.`) : [`${p}${k}`]));
    const attendu = cles(fr.llmTest).sort();
    expect(cles(en.llmTest).sort()).toEqual(attendu);
    expect(cles(ar.llmTest).sort()).toEqual(attendu);
    expect([fr.nav.llmTest, en.nav.llmTest, ar.nav.llmTest].every(Boolean)).toBe(true);
  });
});
