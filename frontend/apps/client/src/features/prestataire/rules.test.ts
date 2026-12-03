import { describe, expect, it } from "vitest";

import { importErrorText, sortImportErrors, validatePromo } from "./rules";

const promo = (
  prix_promo: number | null,
  promo_debut: string | null,
  promo_fin: string | null,
) => ({
  prix_promo,
  promo_debut,
  promo_fin,
});

describe("validatePromo", () => {
  it("accepte une promo complète, moins chère et bien datée", () => {
    expect(validatePromo(200, promo(150, "2026-12-01", "2026-12-10"))).toEqual([]);
  });

  it("accepte le retrait de la promo (tout à null)", () => {
    expect(validatePromo(200, promo(null, null, null))).toEqual([]);
  });

  it("refuse une promo incomplète", () => {
    expect(validatePromo(200, promo(150, "2026-12-01", null))).toEqual([
      "provider.promo.errors.incomplete",
    ]);
  });

  it("refuse une promo plus chère que le prix normal", () => {
    expect(validatePromo(200, promo(200, "2026-12-01", "2026-12-10"))).toEqual([
      "provider.promo.errors.belowPrice",
    ]);
  });

  it("refuse une date de fin avant la date de début", () => {
    expect(validatePromo(200, promo(150, "2026-12-10", "2026-12-01"))).toEqual([
      "provider.promo.errors.dates",
    ]);
  });
});

describe("rapport d'import", () => {
  it("regroupe les messages d'une ligne et trie par numéro de ligne", () => {
    const errors = sortImportErrors([
      { ligne: 18, ref_externe: "R17", messages: ["« prix » doit être supérieur à 0"] },
      { ligne: 12, ref_externe: "R11", messages: ["a", "b"] },
    ]);
    expect(errors.map((e) => e.ligne)).toEqual([12, 18]);
    expect(importErrorText(errors[0])).toBe("a ; b");
  });
});
