/**
 * Promotions datées (collecte, lot 3). Le catalog-service calcule à chaque
 * lecture `promo_active` et `prix_actuel` d'après la date du jour : une promo
 * apparaît à `promo_debut` et disparaît seule après `promo_fin`. Le site se
 * contente donc d'afficher ce qu'il reçoit, sans refaire le calcul de dates.
 */

export interface PromoFields {
  prix_promo?: number | null;
  promo_debut?: string | null;
  promo_fin?: string | null;
  /** Calculés par le serveur. Absents des anciennes réponses : pas de promo. */
  promo_active?: boolean;
  prix_actuel?: number;
}

export interface PromoDisplay {
  /** Prix à afficher (et à facturer). */
  price: number;
  /** Prix normal barré, seulement pendant une promo réellement moins chère. */
  oldPrice: number | null;
  /** Réduction arrondie, en pourcentage (ex. 17 pour -17 %). */
  discount: number | null;
}

export function promoDisplay(normalPrice: number, offer: PromoFields): PromoDisplay {
  const current = offer.prix_actuel ?? normalPrice;
  if (!offer.promo_active || current >= normalPrice || normalPrice <= 0) {
    return { price: normalPrice, oldPrice: null, discount: null };
  }
  return {
    price: current,
    oldPrice: normalPrice,
    discount: Math.round((1 - current / normalPrice) * 100),
  };
}
