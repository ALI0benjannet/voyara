import { describe, expect, it } from "vitest";

import {
  cleEtape,
  couleurJour,
  COULEURS_JOURS,
  dateDuJour,
  decouperDuree,
  donneesCarte,
} from "./frise";
import type { EtapeItineraire, JourItineraire } from "./planifier";

const etape = (extra: Partial<EtapeItineraire>): EtapeItineraire => ({
  type: "activite",
  source: "catalog.activite",
  source_id: 1,
  heure_debut: "09:00:00",
  duree_min: 60,
  cout_estime_dt: 0,
  ...extra,
});

const DJE = { latitude: 33.875, longitude: 10.7755 };

const JOURS: JourItineraire[] = [
  {
    date: "2026-12-10",
    creneaux: [
      {
        moment: "matin",
        etapes: [
          etape({ type: "vol", source: "catalog.vol", nom: "Tunisair TU660 (TUN → DJE)", ...DJE }),
          etape({
            type: "location_voiture",
            source: "catalog.voiture",
            nom: "Djerba Cars",
            ...DJE,
          }),
        ],
      },
      { moment: "midi", etapes: [etape({ type: "repas", source: "forfait", source_id: null })] },
      {
        moment: "apres_midi",
        etapes: [etape({ nom: "Musée Guellala", latitude: 33.73, longitude: 10.86 })],
      },
    ],
  },
  {
    date: "2026-12-11",
    creneaux: [
      {
        moment: "matin",
        etapes: [etape({ nom: "Houmt Souk", latitude: 33.87, longitude: 10.85 })],
      },
      { moment: "soir", etapes: [etape({ nom: "Sans position" })] },
    ],
  },
];

describe("donneesCarte", () => {
  const carte = donneesCarte(JOURS, {
    titre: "Dar Djerba",
    prix_nuit: 120,
    lien: null,
    latitude: 33.81,
    longitude: 10.85,
  });

  it("regroupe les étapes d'un jour au même endroit en un seul repère (aéroport)", () => {
    const aeroport = carte.pointDeLEtape[cleEtape(0, 0, 0)];
    expect(aeroport).toBe(carte.pointDeLEtape[cleEtape(0, 0, 1)]);
    expect(aeroport?.noms).toEqual(["Tunisair TU660 (TUN → DJE)", "Djerba Cars"]);
    expect(aeroport?.cles).toEqual([cleEtape(0, 0, 0), cleEtape(0, 0, 1)]);
  });

  it("numérote les repères dans l'ordre de chaque journée", () => {
    expect(carte.points.map((p) => [p.jour, p.numero, p.noms[0]])).toEqual([
      [0, 1, "Tunisair TU660 (TUN → DJE)"],
      [0, 2, "Musée Guellala"],
      [1, 1, "Houmt Souk"],
    ]);
  });

  it("n'invente aucune position : repas et étape sans coordonnées restent hors carte", () => {
    expect(carte.pointDeLEtape[cleEtape(0, 1, 0)]).toBeUndefined();
    expect(carte.pointDeLEtape[cleEtape(1, 1, 0)]).toBeUndefined();
  });

  it("trace un trajet par jour seulement s'il relie au moins deux repères ([lng, lat])", () => {
    expect(carte.trajets).toEqual([
      {
        jour: 0,
        coordonnees: [
          [10.7755, 33.875],
          [10.86, 33.73],
        ],
      },
    ]);
  });

  it("place l'hébergement s'il a une position, sinon rien", () => {
    expect(carte.hebergement).toEqual({ nom: "Dar Djerba", latitude: 33.81, longitude: 10.85 });
    expect(donneesCarte(JOURS, { titre: "X", prix_nuit: null, lien: null }).hebergement).toBeNull();
    expect(donneesCarte(JOURS, null).hebergement).toBeNull();
  });

  it("le même lieu deux jours différents donne deux repères (un par jour)", () => {
    const jours: JourItineraire[] = ["2026-12-10", "2026-12-11"].map((date) => ({
      date,
      creneaux: [
        { moment: "matin", etapes: [etape({ nom: "Plage", latitude: 33.8, longitude: 10.9 })] },
      ],
    }));
    expect(donneesCarte(jours).points.map((p) => p.id)).toEqual(["p0-1", "p1-1"]);
  });
});

describe("utilitaires", () => {
  it("découpe une durée en heures et minutes", () => {
    expect(decouperDuree(45)).toEqual({ h: 0, m: 45 });
    expect(decouperDuree(90)).toEqual({ h: 1, m: 30 });
    expect(decouperDuree(120)).toEqual({ h: 2, m: 0 });
    expect(decouperDuree(-5)).toEqual({ h: 0, m: 0 });
  });

  it("lit la date d'un jour sans décalage de fuseau", () => {
    const d = dateDuJour("2026-12-10");
    expect([d.getFullYear(), d.getMonth(), d.getDate()]).toEqual([2026, 11, 10]);
  });

  it("une couleur par jour, qui reboucle", () => {
    expect(couleurJour(0)).toBe(COULEURS_JOURS[0]);
    expect(couleurJour(COULEURS_JOURS.length)).toBe(COULEURS_JOURS[0]);
  });
});
