import { describe, expect, it } from "vitest";

import { promoDisplay } from "./promo";

describe("promoDisplay", () => {
  it("affiche le prix promo et le prix normal barré pendant la promo", () => {
    expect(promoDisplay(200, { promo_active: true, prix_actuel: 150 })).toEqual({
      price: 150,
      oldPrice: 200,
      discount: 25,
    });
  });

  it("revient au prix normal quand le serveur signale la promo terminée", () => {
    expect(
      promoDisplay(200, {
        prix_promo: 150,
        promo_debut: "2026-12-01",
        promo_fin: "2026-12-10",
        promo_active: false,
        prix_actuel: 200,
      }),
    ).toEqual({ price: 200, oldPrice: null, discount: null });
  });

  it("ignore une réponse sans champs de promo (offre ancienne)", () => {
    expect(promoDisplay(80, {})).toEqual({ price: 80, oldPrice: null, discount: null });
  });

  it("n'affiche jamais de « promo » plus chère que le prix normal", () => {
    expect(promoDisplay(80, { promo_active: true, prix_actuel: 90 }).oldPrice).toBeNull();
  });
});
