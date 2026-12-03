// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@voyara/i18n";

import type { ImportReport, OffreEnvoyee } from "@/features/prestataire/hooks";

import ProviderSpacePage from "./ProviderSpacePage";

// Les appels réseau sont simulés au niveau du client axios partagé (@voyara/api).
const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
vi.mock("@voyara/api/axios", () => ({ api: http }));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
vi.mock("sonner", () => ({ toast }));

const URL = "/api/v1/prestataire";

const ENVOYEES: OffreEnvoyee[] = [
  {
    id: 1,
    type_offre: "sejour",
    ref_externe: "HOT-001",
    etat: "en_attente",
    motif_rejet: null,
    offre_id: null,
    titre: "Dar Jerba — chambre double",
    prix_dt: 180,
    prix_promo_dt: 150,
    promo_debut: "2026-12-01",
    promo_fin: "2026-12-20",
    maj_le: "2026-12-03T10:00:00Z",
  },
  {
    id: 2,
    type_offre: "sejour",
    ref_externe: "HOT-002",
    etat: "doublon",
    motif_rejet: "hébergement déjà présent dans le catalogue (n° 12 : Dar Jerba)",
    offre_id: null,
    titre: "Dar Jerba",
    prix_dt: 120,
    prix_promo_dt: null,
    promo_debut: null,
    promo_fin: null,
    maj_le: "2026-12-03T09:00:00Z",
  },
];

function rapport(extra: Partial<ImportReport>): ImportReport {
  return {
    lues: 1,
    creees: 0,
    mises_a_jour: 0,
    en_attente: 0,
    rejetees: 0,
    doublons: 0,
    erreurs: [],
    ...extra,
  };
}

function rendre() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ProviderSpacePage />
    </QueryClientProvider>,
  );
}

const onglet = (nom: RegExp) => screen.getByRole("button", { name: nom });

beforeAll(async () => {
  await i18n.changeLanguage("fr");
});

beforeEach(() => {
  http.get.mockReset().mockImplementation((url: string) => {
    if (url === `${URL}/offres-importees`) return Promise.resolve({ data: ENVOYEES });
    return Promise.resolve({ data: [] });
  });
  http.post.mockReset();
  toast.success.mockReset();
  toast.error.mockReset();
});
afterEach(cleanup);

describe("Espace prestataire : flux des partenaires", () => {
  it("le formulaire de séjour envoie UNE ligne au format de l'import", async () => {
    http.post.mockResolvedValue({ data: rapport({ en_attente: 1 }) });
    rendre();
    fireEvent.click(onglet(/Publier un séjour/));
    fireEvent.change(screen.getByLabelText("Nom de l'hébergement"), {
      target: { value: "Dar Test" },
    });
    fireEvent.change(screen.getByLabelText(/Description/), {
      target: { value: "Maison d'hôtes au calme, à deux pas de la plage." },
    });
    fireEvent.change(screen.getByLabelText("Voyageurs max"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText(/Prix par nuit/), { target: { value: "140" } });
    fireEvent.change(screen.getByLabelText("Lieu"), { target: { value: "Djerba" } });
    fireEvent.change(screen.getByLabelText(/Votre référence/), { target: { value: "DAR-1" } });
    fireEvent.submit(screen.getByLabelText("Nom de l'hébergement").closest("form")!);

    await waitFor(() => expect(http.post).toHaveBeenCalled());
    const [url, corps] = http.post.mock.calls[0]!;
    expect(url).toBe(`${URL}/offres`);
    expect(corps).toEqual({
      offres: [
        expect.objectContaining({
          type_offre: "sejour",
          ref_externe: "DAR-1",
          titre: "Dar Test",
          type_hebergement: "hotel",
          prix: 140,
          capacite: 4,
          localisation: "Djerba",
        }),
      ],
    });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
  });

  it("une offre refusée par le serveur affiche son motif, pas un succès", async () => {
    http.post.mockResolvedValue({
      data: rapport({
        doublons: 1,
        erreurs: [
          { ligne: 1, ref_externe: "DAR-1", messages: ["doublon : hébergement déjà présent"] },
        ],
      }),
    });
    rendre();
    fireEvent.click(onglet(/Publier un séjour/));
    for (const [label, valeur] of [
      ["Nom de l'hébergement", "Dar Test"],
      ["Voyageurs max", "2"],
    ] as const) {
      fireEvent.change(screen.getByLabelText(label), { target: { value: valeur } });
    }
    fireEvent.change(screen.getByLabelText(/Description/), {
      target: { value: "Une description assez longue." },
    });
    fireEvent.change(screen.getByLabelText(/Prix par nuit/), { target: { value: "90" } });
    fireEvent.change(screen.getByLabelText("Lieu"), { target: { value: "Djerba" } });
    fireEvent.submit(screen.getByLabelText("Nom de l'hébergement").closest("form")!);
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("doublon : hébergement déjà présent"),
    );
    expect(toast.success).not.toHaveBeenCalled();
    // Sans référence saisie, une référence unique est créée.
    expect(http.post.mock.calls[0]![1].offres[0].ref_externe).toMatch(/^form-/);
  });

  it("« Mes offres » montre les offres envoyées, leur état et le motif d'un refus", async () => {
    rendre();
    fireEvent.click(onglet(/Mes publications|Mes offres/));
    const section = (await screen.findByRole("heading", { name: "Offres envoyées" })).closest(
      "section",
    )!;
    const lignes = within(section).getAllByRole("listitem");
    expect(within(lignes[0]!).getByText("En attente")).toBeTruthy();
    expect(within(lignes[0]!).getByText(/150 DT/)).toBeTruthy();
    expect(within(lignes[1]!).getByText("Déjà au catalogue")).toBeTruthy();
    expect(within(lignes[1]!).getByText(/hébergement déjà présent dans le catalogue/)).toBeTruthy();
  });

  it("l'import affiche le rapport : en attente, mises à jour, lignes refusées", async () => {
    http.post.mockResolvedValue({
      data: rapport({
        lues: 3,
        en_attente: 1,
        mises_a_jour: 1,
        rejetees: 1,
        erreurs: [{ ligne: 4, ref_externe: "X", messages: ["champ « prix » obligatoire"] }],
      }),
    });
    rendre();
    fireEvent.click(onglet(/Importer/));
    const fichier = new File(["type_offre,ref_externe\n"], "offres.csv", { type: "text/csv" });
    const champ = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    fireEvent.change(champ, { target: { files: [fichier] } });
    fireEvent.click(screen.getByRole("button", { name: "Importer les offres" }));

    expect(await screen.findByText("2 offre(s) enregistrée(s) sur 3 ligne(s).")).toBeTruthy();
    expect(
      screen.getByText(/1 en attente de validation, 1 mise\(s\) à jour, 0 publiée\(s\)/),
    ).toBeTruthy();
    expect(screen.getByText("Ligne 4")).toBeTruthy();
    expect(screen.getByText("champ « prix » obligatoire")).toBeTruthy();
    expect(http.post.mock.calls[0]![0]).toBe(`${URL}/import`);
  });
});
