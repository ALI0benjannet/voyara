"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Field, FIELD_CLASS, SubmitButton, errorMessage } from "@/components/provider/ProviderUi";
import { acceptees, useSendOffers } from "@/features/prestataire/hooks";

const TYPES = ["hotel", "riad", "maison_hotes", "appartement"] as const;

/** Proposer un hébergement (collecte, lot 3). Le formulaire envoie UNE ligne au format de l'import :
 *  même chemin (file d'attente du lot 1, validation par l'équipe Voyara), mêmes contrôles. Renvoyer
 *  la même référence plus tard met l'offre à jour (prix, promotion) au lieu d'en créer une autre. */
export function StayForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const envoi = useSendOffers();

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const texte = (name: string) => String(form.get(name) ?? "").trim() || null;
    const etoiles = texte("etoiles");
    envoi.mutate(
      [
        {
          type_offre: "sejour",
          // Sans référence saisie, une référence unique est créée (l'offre restera modifiable par import).
          ref_externe: texte("ref_externe") ?? `form-${Date.now().toString(36)}`,
          titre: String(form.get("nom")),
          type_hebergement: String(form.get("type")),
          description: String(form.get("description")),
          localisation: String(form.get("localisation")),
          etoiles: etoiles ? Number(etoiles) : null,
          prix: Number(form.get("prix_nuit")),
          capacite: Number(form.get("capacite")),
          equipements: texte("equipements"),
        },
      ],
      {
        onSuccess: (rapport) => {
          if (acceptees(rapport) > 0) {
            toast.success(t("provider.submitted"));
            onDone();
          } else {
            // Refusée par les contrôles ou doublon d'une offre déjà au catalogue : motif du serveur.
            toast.error(rapport.erreurs.flatMap((e) => e.messages).join(" ; "));
          }
        },
        onError: (error) => toast.error(errorMessage(t, error)),
      },
    );
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <Field label={t("provider.stay.name")}>
        <input name="nom" required minLength={2} maxLength={200} className={FIELD_CLASS} />
      </Field>
      <Field label={t("provider.fields.description")}>
        <textarea name="description" required minLength={10} rows={5} className={FIELD_CLASS} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-3">
        <Field label={t("provider.stay.type")}>
          <select name="type" required className={FIELD_CLASS}>
            {TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`admin.travel.options.${type}`)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("provider.stay.stars")}>
          <select name="etoiles" className={FIELD_CLASS} defaultValue="">
            <option value="">{t("provider.stay.noStars")}</option>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {"★".repeat(n)}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("provider.stay.capacity")}>
          <input name="capacite" type="number" required min={1} max={50} className={FIELD_CLASS} />
        </Field>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label={t("provider.stay.pricePerNight")}>
          <input
            name="prix_nuit"
            type="number"
            required
            min={1}
            step="0.5"
            className={FIELD_CLASS}
          />
        </Field>
        <Field label={t("provider.fields.location")}>
          <input
            name="localisation"
            required
            minLength={2}
            maxLength={255}
            placeholder={t("provider.fields.locationPlaceholder")}
            className={FIELD_CLASS}
          />
        </Field>
      </div>
      <Field label={t("provider.stay.reference")}>
        <input name="ref_externe" maxLength={100} dir="ltr" className={FIELD_CLASS} />
      </Field>
      <Field label={t("provider.stay.amenities")}>
        <input
          name="equipements"
          placeholder={t("provider.stay.amenitiesPlaceholder")}
          className={FIELD_CLASS}
        />
      </Field>
      <div className="flex justify-end">
        <SubmitButton pending={envoi.isPending}>{t("provider.submit")}</SubmitButton>
      </div>
    </form>
  );
}
