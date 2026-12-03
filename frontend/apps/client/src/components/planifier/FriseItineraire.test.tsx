// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@voyara/i18n";

import type { CarteItineraireProps } from "./CarteItineraire";
import type { ReponseItineraire } from "@/features/ai/planifier";

import { FriseItineraire } from "./FriseItineraire";

// MapLibre ne tourne pas dans jsdom : la carte est remplacée par une doublure qui expose ce qu'elle reçoit
// (repères, repère choisi) et permet de « cliquer » un repère.
const recu = vi.hoisted(() => ({ props: null as CarteItineraireProps | null }));
vi.mock("./CarteItineraireLoader", () => ({
  CarteItineraireLoader: (props: CarteItineraireProps) => {
    recu.props = props;
    return (
      <div data-testid="carte" data-selection={props.selection ?? ""}>
        {props.donnees.points.map((p) => (
          <button key={p.id} type="button" onClick={() => props.onSelect(p.id)}>
            {`repère ${p.id}`}
          </button>
        ))}
      </div>
    );
  },
}));

const DJE = { latitude: 33.875, longitude: 10.7755 };

const DATA: ReponseItineraire = {
  itineraire: {
    jours: [
      {
        date: "2026-12-10",
        creneaux: [
          {
            moment: "matin",
            etapes: [
              {
                type: "vol",
                source: "catalog.vol",
                source_id: 101,
                heure_debut: "06:40:00",
                duree_min: 60,
                cout_estime_dt: 360,
                nom: "Tunisair TU660 (TUN → DJE)",
                ...DJE,
              },
              {
                type: "location_voiture",
                source: "catalog.voiture",
                source_id: 201,
                heure_debut: "08:10:00",
                duree_min: 30,
                cout_estime_dt: 0,
                nom: "Djerba Cars",
                ...DJE,
              },
            ],
          },
          {
            moment: "midi",
            etapes: [
              {
                type: "repas",
                source: "forfait",
                source_id: null,
                heure_debut: "12:30:00",
                duree_min: 75,
                cout_estime_dt: 50,
              },
            ],
          },
          {
            moment: "apres_midi",
            etapes: [
              {
                type: "activite",
                source: "catalog.activite",
                source_id: 12,
                heure_debut: "15:00:00",
                duree_min: 120,
                cout_estime_dt: 40,
                nom: "Musée de Guellala",
                latitude: 33.73,
                longitude: 10.86,
              },
            ],
          },
          { moment: "soir", etapes: [] },
        ],
      },
      {
        date: "2026-12-11",
        creneaux: [
          {
            moment: "matin",
            etapes: [
              {
                type: "activite",
                source: "poi",
                source_id: 7,
                heure_debut: "09:30:00",
                duree_min: 90,
                cout_estime_dt: 0,
                nom: "Plage de Sidi Mahrez",
              },
            ],
          },
        ],
      },
    ],
    budget: {
      vols: 360,
      transferts: 0,
      location_voiture: 320,
      hebergement: 240,
      restaurants: 50,
      activites: 40,
      deplacements: 0,
      total: 1010,
      transport_inclus: true,
    },
    avertissements: ["budget insuffisant même assoupli : 10 DT au-dessus du budget de 1 000 DT"],
  },
  hebergement: {
    source_id: 900,
    titre: "Dar Djerba",
    prix_nuit: 120,
    lien: "/stays/900",
    latitude: 33.81,
    longitude: 10.85,
  },
  assoupli: true,
};

const etape = (nom: RegExp) => screen.getByRole("button", { name: nom });

beforeEach(async () => {
  recu.props = null;
  await act(() => i18n.changeLanguage("fr"));
});
afterEach(cleanup);

describe("FriseItineraire", () => {
  it("affiche les étapes par leur nom, les moments, les repas et l'hébergement", () => {
    render(<FriseItineraire data={DATA} />);
    expect(etape(/Tunisair TU660 \(TUN → DJE\)/)).toBeTruthy();
    expect(etape(/Djerba Cars/)).toBeTruthy();
    expect(etape(/Musée de Guellala/)).toBeTruthy();
    expect(screen.getByText(/Déjeuner/)).toBeTruthy();
    expect(screen.getAllByText("Matin")).toHaveLength(2);
    expect(screen.queryByText("Soir")).toBeNull(); // créneau vide : pas d'intertitre
    expect(screen.getByRole("link", { name: "Dar Djerba" }).getAttribute("href")).toBe(
      "/stays/900",
    );
    expect(screen.getByText("120 DT / nuit")).toBeTruthy();
    expect(screen.getByText(/2 h/)).toBeTruthy(); // 120 min
    expect(screen.getByText(/1 h 15/)).toBeTruthy(); // 75 min
  });

  it("budget : seulement les postes non nuls, puis le total", () => {
    render(<FriseItineraire data={DATA} />);
    const budget = screen.getByRole("region", { name: "Budget par poste" });
    expect(within(budget).getByText("Vols")).toBeTruthy();
    expect(within(budget).getByText("Location de voiture")).toBeTruthy();
    expect(within(budget).queryByText("Transferts")).toBeNull();
    expect(within(budget).queryByText("Déplacements sur place")).toBeNull();
    expect(within(budget).getByText("Budget estimé : 1010 DT")).toBeTruthy();
    expect(screen.getByText(/budget insuffisant/)).toBeTruthy();
  });

  it("vol et voiture au même aéroport partagent un repère ; une étape sans position reste hors carte", () => {
    render(<FriseItineraire data={DATA} />);
    expect(recu.props?.donnees.points.map((p) => p.id)).toEqual(["p0-1", "p0-2"]);
    expect(recu.props?.donnees.hebergement?.nom).toBe("Dar Djerba");
    const sansPosition = etape(/Plage de Sidi Mahrez/) as HTMLButtonElement;
    expect(sansPosition.disabled).toBe(true);
  });

  it("choisir une étape met son repère en avant sur la carte, et la rechoisir l'efface", () => {
    render(<FriseItineraire data={DATA} />);
    fireEvent.click(etape(/Musée de Guellala/));
    expect(screen.getByTestId("carte").dataset.selection).toBe("p0-2");
    expect(etape(/Musée de Guellala/).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(etape(/Musée de Guellala/));
    expect(screen.getByTestId("carte").dataset.selection).toBe("");
  });

  it("cliquer un repère choisit la première étape de ce lieu dans la frise", () => {
    render(<FriseItineraire data={DATA} />);
    fireEvent.click(screen.getByRole("button", { name: "repère p0-1" }));
    expect(etape(/Tunisair/).getAttribute("aria-pressed")).toBe("true");
    expect(etape(/Djerba Cars/).getAttribute("aria-pressed")).toBe("false");
  });

  it("sans aucune position ni hébergement placé : pas de carte", () => {
    const jours = DATA.itineraire.jours.map((j) => ({
      ...j,
      creneaux: j.creneaux.map((c) => ({
        ...c,
        etapes: c.etapes.map((e) => ({ ...e, latitude: null, longitude: null })),
      })),
    }));
    render(
      <FriseItineraire
        data={{ ...DATA, itineraire: { ...DATA.itineraire, jours }, hebergement: null }}
      />,
    );
    expect(screen.queryByTestId("carte")).toBeNull();
  });

  it.each(["en", "ar"])("aucune clé de traduction manquante en %s", async (langue) => {
    await act(() => i18n.changeLanguage(langue));
    const { container } = render(<FriseItineraire data={DATA} />);
    expect(container.textContent).not.toMatch(/home\.aiPlanner/);
    for (const el of container.querySelectorAll("[aria-label]")) {
      expect(el.getAttribute("aria-label")).not.toMatch(/home\.aiPlanner/);
    }
  });
});
