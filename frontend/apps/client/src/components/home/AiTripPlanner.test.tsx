// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@voyara/i18n";
import ar from "@voyara/i18n/locales/ar/common.json";
import en from "@voyara/i18n/locales/en/common.json";
import fr from "@voyara/i18n/locales/fr/common.json";

import type { Question, ReponseTour } from "@/features/ai/planifier";

import { AiTripPlanner } from "./AiTripPlanner";

// Les appels réseau sont simulés au niveau du client axios partagé (@voyara/api).
const post = vi.hoisted(() => vi.fn());
const get = vi.hoisted(() => vi.fn());
vi.mock("@voyara/api/axios", () => ({ api: { post, get } }));

const TEXTE = "Je pars à Djerba en couple";
const URL_TOUR = "/api/ai/planifier/tour";

const ETAT = { poses: [], formats: [], repondus: [], incompris: [], termine: false };
const DEMANDE = {
  destination: "Djerba",
  autres_villes: [],
  duree_jours: null,
  nb_nuits: null,
  budget_montant: null,
  budget_devise: null,
  budget_illimite: false,
  nb_voyageurs: 2,
  nb_adultes: 2,
  nb_enfants: 0,
  type_voyage: "couple",
  preferences: [],
  activites_souhaitees: [],
  ville_depart: null,
  besoins_transport: { vol: "indifferent", voiture: "indifferent", transfert: "indifferent" },
  hors_sujet: false,
} as const;

function question(
  champ: Question["champ"],
  format: Question["format"],
  numero: number,
  extra: Partial<Question> = {},
): Question {
  return {
    champ,
    format,
    variante: 0,
    texte: "",
    choix: [],
    bornes: {},
    numero,
    maximum: 4,
    reposee: false,
    ...extra,
  };
}

function tour(q: Question | null, champs: Partial<ReponseTour> = {}): { data: ReponseTour } {
  return {
    data: {
      demande: { ...DEMANDE },
      etat: { ...ETAT, poses: q ? [q.champ] : [], termine: !q },
      question: q,
      termine: !q,
      recapitulatif: [],
      par_defaut: [],
      methodes: ["regles"],
      ...champs,
    } as ReponseTour,
  };
}

function erreurHttp(status: number) {
  return new AxiosError("échec", "ERR_BAD_RESPONSE", undefined, undefined, {
    status,
    statusText: "",
    data: {},
    headers: {},
    config: { headers: new AxiosHeaders() },
  });
}

function afficher() {
  const client = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <AiTripPlanner />
    </QueryClientProvider>,
  );
  const champ = screen.getByRole("textbox", { name: /Explorez la Tunisie/ });
  const bouton = screen.getByRole("button", { name: /Générer mon voyage/ });
  return { champ, bouton };
}

function envoyer(champ: HTMLElement, bouton: HTMLElement, texte = TEXTE) {
  fireEvent.change(champ, { target: { value: texte } });
  fireEvent.click(bouton);
}

beforeAll(async () => {
  await i18n.changeLanguage("fr");
});

beforeEach(() => {
  post.mockReset();
  get.mockReset();
});
afterEach(() => cleanup());

describe("AiTripPlanner — dialogue guidé (POST /api/ai/planifier/tour)", () => {
  it("pose une question à la fois et attend la réponse avant la suivante", async () => {
    let repondre!: (valeur: unknown) => void;
    post.mockReturnValueOnce(
      Promise.resolve(
        tour(
          question("deplacement", "choix_unique", 1, {
            choix: ["a_pied", "voiture", "taxi", "peu_marcher"],
          }),
        ),
      ),
    );
    post.mockReturnValueOnce(new Promise((r) => (repondre = r)));
    const { champ, bouton } = afficher();

    envoyer(champ, bouton);
    await screen.findByText("Question 1 sur 4");
    expect(post).toHaveBeenCalledWith(
      URL_TOUR,
      { texte: TEXTE, destination_choisie: undefined },
      { timeout: 35_000 },
    );
    expect(
      screen.getByText("Petit quiz : comment préférez-vous vous déplacer sur place ?"),
    ).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "Voiture de location" }));
    await screen.findByText("Je note votre réponse…");
    // pendant le tour : les choix sont bloqués, aucune deuxième réponse ne part
    expect((screen.getByRole("radio", { name: "À pied" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
    fireEvent.click(screen.getByRole("radio", { name: "À pied" }));
    expect(post).toHaveBeenCalledTimes(2);
    expect(post.mock.calls[1][1].reponse).toEqual({ champ: "deplacement", choix: ["voiture"] });

    await act(async () => repondre(tour(question("cuisine", "texte_libre", 2))));
    await screen.findByText("Question 2 sur 4");
    expect(screen.getByText("Voiture de location")).toBeTruthy(); // la réponse reste dans le fil
    const libre = screen.getByRole("textbox", { name: /Une envie côté cuisine/ });
    fireEvent.change(libre, { target: { value: "du poisson grillé" } });
    post.mockResolvedValueOnce(
      tour(null, {
        recapitulatif: [
          { champ: "destination", valeur: "Djerba", par_defaut: false },
          { champ: "budget", valeur: "sans_limite", par_defaut: true },
          { champ: "cuisine", valeur: ["poisson et fruits de mer"], par_defaut: false },
        ],
        par_defaut: ["budget"],
      }),
    );
    fireEvent.click(screen.getByRole("button", { name: /Envoyer/ }));
    await screen.findByText("Récapitulatif de votre voyage");
    expect(post.mock.calls[2][1].reponse).toEqual({ champ: "cuisine", texte: "du poisson grillé" });
    expect(screen.getByText("par défaut")).toBeTruthy(); // valeur supposée, annoncée
    expect(screen.getByText("Poisson et fruits de mer")).toBeTruthy(); // traduite depuis l'identifiant
  });

  it("formats variés : suggestions à cocher, curseur avec « sans limite »", async () => {
    post.mockResolvedValueOnce(
      tour(question("activites", "choix_multiple", 1, { choix: ["plage", "culture", "nature"] })),
    );
    const { champ, bouton } = afficher();
    envoyer(champ, bouton);
    const valider = await screen.findByRole("button", { name: /Valider/ });
    expect((valider as HTMLButtonElement).disabled).toBe(true); // rien de coché
    fireEvent.click(screen.getByRole("button", { name: "Plage" }));
    fireEvent.click(screen.getByRole("button", { name: "Culture" }));
    expect(screen.getByRole("button", { name: "Plage", pressed: true })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Nature", pressed: false })).toBeTruthy();
    post.mockResolvedValueOnce(
      tour(
        question("budget", "curseur", 2, {
          bornes: { min: 100, max: 10000, pas: 50, defaut: 800, unite: "TND" },
        }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /Valider/ }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    expect(post.mock.calls[1][1].reponse).toEqual({
      champ: "activites",
      choix: ["plage", "culture"],
    });

    await screen.findByText("Question 2 sur 4");
    expect(screen.getByRole("slider")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Sans limite" }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
    expect(post.mock.calls[2][1].reponse).toEqual({ champ: "budget", sans_limite: true });
  });

  it("le sélecteur de destination envoie la ville couverte choisie", async () => {
    get.mockResolvedValue({
      data: {
        suggestions: [
          {
            libelle: "Midoun, Djerba",
            ville: "Djerba",
            latitude: 33.8,
            longitude: 10.99,
            source: "photon",
            distance_km: 10.4,
          },
        ],
        avertissements: [],
      },
    });
    post.mockResolvedValueOnce(
      tour(question("duree", "curseur", 1, { bornes: { min: 1, max: 14, pas: 1, defaut: 3 } })),
    );
    const { bouton } = afficher();
    const lieu = screen.getByRole("combobox", { name: "Destination (facultatif)" });
    fireEvent.change(lieu, { target: { value: "Midoun" } });
    const option = await screen.findByRole("option", { name: /Midoun, Djerba/ });
    expect(option.textContent).toContain("près de Djerba · 10 km");
    fireEvent.click(option);
    fireEvent.click(bouton);
    await screen.findByText("Question 1 sur 4");
    expect(post.mock.calls[0][1]).toEqual({ texte: undefined, destination_choisie: "Djerba" });
  });

  it.each([
    [429, "Trop de demandes"],
    [503, "momentanément indisponible"],
    [0, "momentanément indisponible"],
  ])("erreur %i : message clair, la saisie reste utilisable", async (status, message) => {
    post.mockRejectedValue(
      status === 0 ? new AxiosError("timeout", "ECONNABORTED") : erreurHttp(status),
    );
    const { champ, bouton } = afficher();
    envoyer(champ, bouton);
    const alerte = await screen.findByRole("alert");
    expect(alerte.textContent).toContain(message);
    await waitFor(() => expect((bouton as HTMLButtonElement).disabled).toBe(false));
  });

  it("n'envoie rien sans texte ni destination", () => {
    const { champ, bouton } = afficher();
    envoyer(champ, bouton, "   ");
    expect(post).not.toHaveBeenCalled();
  });
});

describe("traductions de home.aiPlanner", () => {
  const SUFFIXES_PLURIEL = /_(zero|one|two|few|many|other)$/;
  const cles = (objet: object, prefixe = ""): string[] =>
    Object.entries(objet).flatMap(([cle, valeur]) =>
      typeof valeur === "object" && valeur !== null
        ? cles(valeur, `${prefixe}${cle}.`)
        : [`${prefixe}${cle}`.replace(SUFFIXES_PLURIEL, "")],
    );
  const unique = (liste: string[]) => [...new Set(liste)].sort();

  it("fr, en et ar ont les mêmes clés (pluriels mis à part)", () => {
    const reference = unique(cles(fr.home.aiPlanner));
    expect(unique(cles(en.home.aiPlanner))).toEqual(reference);
    expect(unique(cles(ar.home.aiPlanner))).toEqual(reference);
  });
});
