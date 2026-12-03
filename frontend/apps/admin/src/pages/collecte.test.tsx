// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@voyara/i18n";

import type { OffreImportee, Source } from "@/features/collecte/api";

import FileAttentePage from "./FileAttentePage";
import SourcesPage from "./SourcesPage";

// Les appels réseau sont simulés au niveau du client axios partagé (@voyara/api).
const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn() }));
vi.mock("@voyara/api/axios", () => ({ api: http }));

const BASE = "/api/v1/collecte";

function source(extra: Partial<Source>): Source {
  return {
    id: 1,
    nom: "Source",
    canal: "api",
    url: null,
    prestataire_id: null,
    configuration: {},
    frequence_min: 1440,
    preuve_autorisation: null,
    autorisation_le: null,
    actif: true,
    confiance: "manuelle",
    dernier_passage: null,
    prochain_passage: null,
    cree_le: "2026-12-02T10:00:00Z",
    ...extra,
  };
}

const SOURCES: Source[] = [
  source({ id: 1, nom: "Duffel (mode test)", canal: "api" }),
  source({
    id: 2,
    nom: "Traveltodo",
    canal: "scraping",
    preuve_autorisation: "EN ATTENTE — demande d'accord écrit portée par l'établissement",
  }),
  source({
    id: 3,
    nom: "Agence Exemple",
    canal: "scraping",
    actif: false,
    preuve_autorisation: "Courriel du 05/12/2026, archivé",
    autorisation_le: "2026-12-05",
  }),
  source({ id: 4, nom: "Carthage Land", canal: "scraping", actif: false }),
  source({ id: 5, nom: "Dar Yasmine (prestataire)", canal: "partenaire", prestataire_id: 42 }),
];

function rendre(page: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const ligne = (nom: string) => screen.getByText(nom).closest("tr") as HTMLElement;
const caseActive = (nom: string) => within(ligne(nom)).getByRole("checkbox") as HTMLInputElement;

beforeAll(async () => {
  await i18n.changeLanguage("fr");
});

beforeEach(() => {
  http.get.mockReset().mockImplementation((url: string) => {
    if (url === `${BASE}/sources`) return Promise.resolve({ data: SOURCES });
    return Promise.resolve({ data: [] });
  });
  http.post.mockReset();
  http.patch
    .mockReset()
    .mockImplementation((_url: string, payload: Partial<Source>) =>
      Promise.resolve({ data: { ...SOURCES[2], ...payload } }),
    );
});
afterEach(cleanup);

describe("SourcesPage", () => {
  it("signale les sources de scraping actives sans accord daté", async () => {
    rendre(<SourcesPage />);
    const alerte = await screen.findByRole("alert");
    expect(alerte.textContent).toContain("Traveltodo");
    expect(alerte.textContent).not.toContain("Agence Exemple");
    expect(within(ligne("Traveltodo")).getByText("Accord en attente")).toBeTruthy();
    expect(within(ligne("Agence Exemple")).getByText("Accord daté")).toBeTruthy();
    expect(within(ligne("Carthage Land")).getByText("Aucune preuve")).toBeTruthy();
    expect(within(ligne("Duffel (mode test)")).getByText("Non requise")).toBeTruthy();
  });

  it("activer exige un accord daté ; désactiver reste possible", async () => {
    rendre(<SourcesPage />);
    await screen.findByText("Traveltodo");
    expect(caseActive("Carthage Land").disabled).toBe(true); // inactive, aucune preuve
    expect(caseActive("Agence Exemple").disabled).toBe(false); // inactive, accord daté
    expect(caseActive("Traveltodo").disabled).toBe(false); // active sans accord : on peut la couper

    fireEvent.click(caseActive("Traveltodo"));
    await waitFor(() =>
      expect(http.patch).toHaveBeenCalledWith(`${BASE}/sources/2`, { actif: false }),
    );
  });

  it("une source partenaire n'a pas de fréquence : elle reçoit ses offres", async () => {
    rendre(<SourcesPage />);
    await screen.findByText("Dar Yasmine (prestataire)");
    const partenaire = ligne("Dar Yasmine (prestataire)");
    expect(within(partenaire).getByText("Reçues des prestataires")).toBeTruthy();
    expect(within(partenaire).queryByLabelText("Fréquence")).toBeNull();
    expect(within(partenaire).getByText("Prestataire n° 42")).toBeTruthy();
  });

  it("enregistre la preuve d'autorisation avec sa date", async () => {
    rendre(<SourcesPage />);
    await screen.findByText("Carthage Land");
    fireEvent.click(
      within(ligne("Carthage Land")).getByRole("button", { name: /Preuve d'autorisation/ }),
    );
    const zone = ligne("Carthage Land");
    fireEvent.change(within(zone).getByLabelText(/Référence de l'accord écrit/), {
      target: { value: "Courriel de Carthage Land du 06/12/2026" },
    });
    fireEvent.change(within(zone).getByLabelText("Date de l'accord"), {
      target: { value: "2026-12-06" },
    });
    fireEvent.click(within(zone).getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(http.patch).toHaveBeenCalledWith(`${BASE}/sources/4`, {
        preuve_autorisation: "Courriel de Carthage Land du 06/12/2026",
        autorisation_le: "2026-12-06",
      }),
    );
  });

  it("création : une source de scraping sans accord daté naît désactivée", async () => {
    http.post.mockResolvedValue({ data: source({ id: 9 }) });
    rendre(<SourcesPage />);
    await screen.findByText("Traveltodo");
    fireEvent.click(screen.getByRole("button", { name: /Ajouter une source/ }));
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Nouvelle agence" } });
    fireEvent.change(screen.getByLabelText("Canal"), { target: { value: "scraping" } });
    expect(screen.getByText(/créée désactivée/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la source" }));
    await waitFor(() => expect(http.post).toHaveBeenCalled());
    const [url, corps] = http.post.mock.calls[0]!;
    expect(url).toBe(`${BASE}/sources`);
    expect(corps).toMatchObject({ nom: "Nouvelle agence", canal: "scraping", actif: false });
  });

  it("création : une configuration JSON invalide bloque l'envoi", async () => {
    rendre(<SourcesPage />);
    await screen.findByText("Traveltodo");
    fireEvent.click(screen.getByRole("button", { name: /Ajouter une source/ }));
    fireEvent.change(screen.getByLabelText(/Configuration du connecteur/), {
      target: { value: "{pas du json" },
    });
    expect(screen.getByText(/JSON invalide/)).toBeTruthy();
    const bouton = screen.getByRole("button", {
      name: "Enregistrer la source",
    }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });
});

describe("FileAttentePage", () => {
  const OFFRE: OffreImportee = {
    id: 77,
    source_id: 2,
    collecte_id: 5,
    type_offre: "sejour",
    ref_externe: "TT-1234",
    etat: "en_attente",
    motif_rejet: null,
    offre_id: null,
    titre: "Hôtel Djerba Plaza",
    prix_dt: 180,
    source_url: "https://www.traveltodo.com/hotel/1234",
    collecte_le: "2026-12-03T08:00:00Z",
    donnees: {
      type_offre: "sejour",
      source_id: 2,
      ref_externe: "TT-1234",
      source_url: "https://www.traveltodo.com/hotel/1234",
      titre: "Hôtel Djerba Plaza",
      ville: "Djerba",
      prix_dt: 180,
      prix_promo_dt: 150,
      promo_debut: "2026-12-01",
      promo_fin: "2026-12-20",
      valide_jusqu_au: null,
      details: {},
      collecte_le: "2026-12-03T08:00:00Z",
    },
    maj_le: "2026-12-03T08:00:00Z",
  };

  beforeEach(() => {
    http.get.mockImplementation((url: string, config?: { params?: { etat?: string } }) => {
      if (url === `${BASE}/sources`) return Promise.resolve({ data: SOURCES });
      if (url === `${BASE}/offres-importees`) {
        return Promise.resolve({ data: config?.params?.etat === "en_attente" ? [OFFRE] : [] });
      }
      return Promise.resolve({ data: [] });
    });
  });

  it("liste les offres en attente avec leur source, leur promo et la page d'origine", async () => {
    rendre(<FileAttentePage />);
    expect(await screen.findByText("Hôtel Djerba Plaza")).toBeTruthy();
    expect(http.get).toHaveBeenCalledWith(`${BASE}/offres-importees`, {
      params: { etat: "en_attente" },
    });
    expect(await screen.findByText("Traveltodo")).toBeTruthy(); // nom tiré du registre des sources
    expect(screen.getByText(/promo 150 DT/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Page d'origine/ }).getAttribute("href")).toBe(
      "https://www.traveltodo.com/hotel/1234",
    );
    expect(screen.getByRole("button", { name: "Doublons" })).toBeTruthy();
  });

  it("valider publie l'offre", async () => {
    http.post.mockResolvedValue({ data: { ...OFFRE, etat: "publiee" } });
    rendre(<FileAttentePage />);
    fireEvent.click(await screen.findByRole("button", { name: /Valider/ }));
    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith(`${BASE}/offres-importees/77/valider`),
    );
  });

  it("rejeter exige un motif", async () => {
    http.post.mockResolvedValue({ data: { ...OFFRE, etat: "rejetee" } });
    rendre(<FileAttentePage />);
    fireEvent.click(await screen.findByRole("button", { name: /^Rejeter$/ }));
    const confirmer = screen.getByRole("button", {
      name: "Confirmer le rejet",
    }) as HTMLButtonElement;
    expect(confirmer.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText(/Motif du rejet/), {
      target: { value: "prix incohérent" },
    });
    await act(async () => {
      fireEvent.click(confirmer);
    });
    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith(`${BASE}/offres-importees/77/rejeter`, {
        motif: "prix incohérent",
      }),
    );
  });
});
