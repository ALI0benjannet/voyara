import { describe, expect, it } from "vitest";

import {
  autorisation,
  decomposerFrequence,
  dureeSecondes,
  estPlanifiable,
  frequencesProposees,
  FREQUENCES,
  lireConfiguration,
  peutActiver,
} from "./api";

const scraping = (preuve_autorisation: string | null, autorisation_le: string | null) => ({
  canal: "scraping" as const,
  preuve_autorisation,
  autorisation_le,
});

describe("autorisation d'une source", () => {
  it("partenaire et API : non requise, activables", () => {
    for (const canal of ["partenaire", "api"] as const) {
      const s = { canal, preuve_autorisation: null, autorisation_le: null };
      expect(autorisation(s)).toBe("non_requise");
      expect(peutActiver(s)).toBe(true);
    }
  });

  it("scraping avec preuve ET date d'accord : activable", () => {
    const s = scraping("Courriel de Traveltodo du 05/12/2026, archivé", "2026-12-05");
    expect(autorisation(s)).toBe("accord");
    expect(peutActiver(s)).toBe(true);
  });

  it("une mention « EN ATTENTE » sans date n'est pas un accord (sources réelles de la PR n° 14)", () => {
    const s = scraping("EN ATTENTE — demande d'accord écrit portée par l'établissement…", null);
    expect(autorisation(s)).toBe("en_attente");
    expect(peutActiver(s)).toBe(false);
  });

  it("scraping sans rien, ou une date sans preuve : pas activable", () => {
    expect(autorisation(scraping(null, null))).toBe("absente");
    expect(autorisation(scraping("   ", "2026-12-05"))).toBe("absente");
    expect(peutActiver(scraping(null, "2026-12-05"))).toBe(false);
  });

  it("seules les sources partenaires ne sont pas planifiées (elles reçoivent leurs offres)", () => {
    expect(estPlanifiable({ canal: "partenaire" })).toBe(false);
    expect(estPlanifiable({ canal: "api" })).toBe(true);
    expect(estPlanifiable({ canal: "scraping" })).toBe(true);
  });
});

describe("fréquences", () => {
  it("plus grande unité exacte", () => {
    expect(decomposerFrequence(1440)).toEqual({ valeur: 1, unite: "jours" });
    expect(decomposerFrequence(10080)).toEqual({ valeur: 7, unite: "jours" });
    expect(decomposerFrequence(360)).toEqual({ valeur: 6, unite: "heures" });
    expect(decomposerFrequence(90)).toEqual({ valeur: 90, unite: "minutes" });
  });

  it("propose la valeur actuelle si elle n'est pas dans la liste (saisie par script)", () => {
    expect(frequencesProposees(1440)).toEqual(FREQUENCES);
    expect(frequencesProposees(90)).toEqual([60, 90, 360, 720, 1440, 10080]);
    expect(frequencesProposees()).toEqual(FREQUENCES);
  });

  it("restent dans les bornes du serveur (15 min à 7 jours)", () => {
    expect(FREQUENCES.every((f) => f >= 15 && f <= 7 * 1440)).toBe(true);
  });
});

describe("configuration JSON", () => {
  it("objet accepté, vide = {}", () => {
    expect(lireConfiguration('{"connecteur": "duffel", "cle_env": "DUFFEL_TOKEN"}')).toEqual({
      connecteur: "duffel",
      cle_env: "DUFFEL_TOKEN",
    });
    expect(lireConfiguration("  ")).toEqual({});
  });

  it("refuse ce qui n'est pas un objet JSON", () => {
    expect(lireConfiguration("{pas du json")).toBeNull();
    expect(lireConfiguration("[1, 2]")).toBeNull();
    expect(lireConfiguration('"texte"')).toBeNull();
    expect(lireConfiguration("null")).toBeNull();
  });
});

describe("durée d'une collecte", () => {
  it("en secondes, une décimale ; null si elle tourne encore", () => {
    expect(dureeSecondes({ debut: "2026-12-03T10:00:00Z", fin: "2026-12-03T10:00:12.340Z" })).toBe(
      12.3,
    );
    expect(dureeSecondes({ debut: "2026-12-03T10:00:00Z", fin: null })).toBeNull();
  });
});
