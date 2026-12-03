"use client";

import { cn } from "@voyara/ui/lib/utils";

import { formatPrice } from "@/features/catalog/format";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";
import { promoDisplay, type PromoFields } from "@/features/offres/promo";

/**
 * Prix d'une offre, promotion datée comprise (collecte, lot 3) : pendant la
 * promo, le prix réduit est affiché avec le prix normal barré et le pourcentage ;
 * après `promo_fin`, le serveur renvoie `promo_active = false` et seul le prix
 * normal reste, sans aucune action manuelle.
 */
export function PromoPrice({
  normalPrice,
  offer,
  unitKey,
  size = "md",
  className,
}: {
  normalPrice: number;
  offer: PromoFields;
  unitKey: string;
  size?: "md" | "lg";
  className?: string;
}) {
  const { t } = useHydratedTranslation();
  const { price, oldPrice, discount } = promoDisplay(normalPrice, offer);

  return (
    <div className={cn("flex flex-wrap items-baseline gap-x-1.5", className)}>
      {oldPrice !== null && (
        <>
          <span className="rounded-full bg-red-600 px-2 py-0.5 text-[11px] font-bold text-white">
            {t("offres.promo.badge", { discount })}
          </span>
          <s className="text-muted-foreground text-sm" aria-label={t("offres.promo.oldPrice")}>
            {formatPrice(oldPrice)}
          </s>
        </>
      )}
      <span
        className={cn(
          "font-bold",
          size === "lg" ? "text-primary-hover text-3xl" : "text-lg",
          oldPrice !== null && "text-red-700",
        )}
      >
        {formatPrice(price)}
      </span>
      <span className="text-muted-foreground text-xs"> {t(unitKey)}</span>
    </div>
  );
}
