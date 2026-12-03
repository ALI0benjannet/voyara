"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FIELD_CLASS, SubmitButton, errorMessage } from "@/components/provider/ProviderUi";
import { useSetPromo, type OfferKind, type PromoInput } from "@/features/prestataire/hooks";
import { validatePromo } from "@/features/prestataire/rules";
import type { PromoFields } from "@/features/offres/promo";

/**
 * Promotion datée d'une offre (collecte, lot 3). Elle s'affiche sur le site du
 * premier au dernier jour inclus, puis disparaît seule : aucune action à prévoir
 * à la date de fin. Une promo ne change que le prix : pas de nouvelle modération.
 */
export function PromoEditor({
  kind,
  id,
  normalPrice,
  offer,
  onClose,
}: {
  kind: OfferKind;
  id: number;
  normalPrice: number;
  offer: PromoFields;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const setPromo = useSetPromo();
  const [errors, setErrors] = useState<string[]>([]);
  const hasPromo = offer.prix_promo != null;

  const send = (payload: PromoInput, successKey: string) => {
    const problems = validatePromo(normalPrice, payload);
    setErrors(problems);
    if (problems.length > 0) return;
    setPromo.mutate(
      { kind, id, payload },
      {
        onSuccess: () => {
          toast.success(t(successKey));
          onClose();
        },
        onError: (error) => toast.error(errorMessage(t, error)),
      },
    );
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "") || null;
    const price = text("prix_promo");
    send(
      {
        prix_promo: price === null ? null : Number(price),
        promo_debut: text("promo_debut"),
        promo_fin: text("promo_fin"),
      },
      "provider.promo.saved",
    );
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-secondary/40 border-border mt-3 space-y-4 rounded-xl border p-4"
    >
      <p className="text-muted-foreground text-sm">{t("provider.promo.help")}</p>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label={t("provider.promo.price")}>
          <input
            name="prix_promo"
            type="number"
            min={0.5}
            step="0.5"
            required
            defaultValue={offer.prix_promo ?? ""}
            className={FIELD_CLASS}
          />
        </Field>
        <Field label={t("provider.promo.start")}>
          <input
            name="promo_debut"
            type="date"
            required
            defaultValue={offer.promo_debut ?? ""}
            className={FIELD_CLASS}
          />
        </Field>
        <Field label={t("provider.promo.end")}>
          <input
            name="promo_fin"
            type="date"
            required
            defaultValue={offer.promo_fin ?? ""}
            className={FIELD_CLASS}
          />
        </Field>
      </div>
      {errors.length > 0 && (
        <ul role="alert" className="space-y-1 text-sm text-red-700">
          {errors.map((key) => (
            <li key={key}>{t(key)}</li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        {hasPromo && (
          <button
            type="button"
            disabled={setPromo.isPending}
            onClick={() =>
              send(
                { prix_promo: null, promo_debut: null, promo_fin: null },
                "provider.promo.removed",
              )
            }
            className="rounded-lg border px-4 py-2.5 text-sm font-semibold text-red-600 hover:bg-red-50"
          >
            {t("provider.promo.remove")}
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          className="hover:bg-muted rounded-lg border px-4 py-2.5 text-sm font-semibold"
        >
          {t("provider.cancel")}
        </button>
        <SubmitButton pending={setPromo.isPending} className="px-4 py-2.5">
          {t("provider.promo.save")}
        </SubmitButton>
      </div>
    </form>
  );
}
