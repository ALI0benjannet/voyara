import type { ImportError, PromoInput } from "./hooks";

/**
 * Contrôles côté navigateur d'une promotion — les mêmes règles que le
 * catalog-service (`app/promotions.py`), pour répondre avant l'envoi. Le serveur
 * reste l'arbitre : il refait ces contrôles. Renvoie des clés i18n.
 */
export function validatePromo(normalPrice: number, promo: PromoInput): string[] {
  const { prix_promo, promo_debut, promo_fin } = promo;
  const filled = [prix_promo, promo_debut, promo_fin].filter((v) => v !== null && v !== "");
  if (filled.length === 0) return [];
  if (filled.length < 3) return ["provider.promo.errors.incomplete"];
  const errors: string[] = [];
  if ((prix_promo as number) <= 0) errors.push("provider.promo.errors.positive");
  else if ((prix_promo as number) >= normalPrice) errors.push("provider.promo.errors.belowPrice");
  // Dates ISO AAAA-MM-JJ : l'ordre alphabétique est l'ordre chronologique.
  if ((promo_fin as string) < (promo_debut as string)) errors.push("provider.promo.errors.dates");
  return errors;
}

/** « 12 : msg ; msg » — le libellé « ligne » est ajouté par l'interface (i18n). */
export function importErrorText(error: ImportError): string {
  return error.messages.join(" ; ");
}

/** Erreurs triées par ligne, une entrée par ligne du fichier. */
export function sortImportErrors(errors: ImportError[]): ImportError[] {
  return [...errors].sort((a, b) => a.ligne - b.ligne);
}
