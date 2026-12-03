import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Check, ExternalLink, Inbox, X } from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import type { EtatOffre, OffreImportee } from "@/features/collecte/api";
import { useFileAttente, useQueueDecision, useSources } from "@/features/collecte/hooks";
import {
  BUTTON_PRIMARY,
  BUTTON_SECONDARY,
  EtatBadge,
  INPUT_CLASS,
  useDateHeure,
} from "@/features/collecte/ui";

const ONGLETS: EtatOffre[] = ["en_attente", "publiee", "rejetee", "doublon"];

/** File d'attente de la collecte (lot 5) : offres venues d'une source « manuelle »,
 *  à valider (publiées aussitôt sur le site) ou à rejeter avec un motif. */
export default function FileAttentePage() {
  const { t } = useTranslation();
  const [etat, setEtat] = useState<EtatOffre>("en_attente");
  const { data: offres, isLoading } = useFileAttente(etat);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display flex items-center gap-2 text-2xl font-semibold">
          <Inbox className="text-primary size-5" />
          {t("admin.collecte.queue.title")}
        </h1>
        <p className="text-muted-foreground mt-1 max-w-3xl text-sm">
          {t("admin.collecte.queue.subtitle")}
        </p>
      </div>

      <div className="border-border flex gap-1 border-b">
        {ONGLETS.map((o) => (
          <button
            key={o}
            type="button"
            onClick={() => setEtat(o)}
            className={cn(
              "border-b-2 px-3 pt-1 pb-2 text-sm font-semibold transition-colors",
              etat === o
                ? "border-primary text-primary"
                : "text-muted-foreground hover:text-foreground border-transparent",
            )}
          >
            {t(`admin.collecte.etat.${o}`)}
          </button>
        ))}
      </div>

      <div className="bg-card rounded-lg border">
        {isLoading ? (
          <div className="bg-muted m-4 h-24 animate-pulse rounded" />
        ) : (offres ?? []).length === 0 ? (
          <p className="text-muted-foreground p-6 text-center text-sm">
            {t("admin.collecte.queue.empty")}
          </p>
        ) : (
          <ul className="divide-border divide-y">
            {(offres ?? []).map((offre) => (
              <OffreLigne key={offre.id} offre={offre} />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function OffreLigne({ offre }: { offre: OffreImportee }) {
  const { t } = useTranslation();
  const dateHeure = useDateHeure();
  const { approve, reject } = useQueueDecision();
  const { data: sources } = useSources();
  const nomSource = sources?.find((s) => s.id === offre.source_id)?.nom ?? `#${offre.source_id}`;
  const [rejet, setRejet] = useState(false);
  const [motif, setMotif] = useState("");
  const d = offre.donnees;
  const enPromo = d.prix_promo_dt !== null && d.promo_debut && d.promo_fin;

  return (
    <li className="space-y-2 px-4 py-3">
      <div className="flex flex-wrap items-start gap-4">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground text-xs font-semibold uppercase">
              {t(`admin.collecte.type.${offre.type_offre}`)}
            </span>
            <code className="bg-muted rounded px-1.5 text-xs" dir="ltr">
              {offre.ref_externe}
            </code>
            <EtatBadge etat={offre.etat} />
          </div>
          <div className="font-semibold">{d.titre}</div>
          <div className="text-muted-foreground text-sm">
            {[d.ville, `${d.prix_dt} DT`].filter(Boolean).join(" · ")}
            {enPromo &&
              ` · ${t("admin.collecte.queue.promo", {
                price: d.prix_promo_dt,
                start: d.promo_debut,
                end: d.promo_fin,
              })}`}
          </div>
          <div className="text-muted-foreground flex flex-wrap gap-x-3 text-xs">
            <span>
              {t("admin.collecte.queue.source")} <b>{nomSource}</b>
            </span>
            <span>
              {t("admin.collecte.queue.collectedOn")} {dateHeure(d.collecte_le)}
            </span>
            {/* Lien issu de données collectées : http(s) uniquement. */}
            {d.source_url && /^https?:\/\//i.test(d.source_url) && (
              <a
                href={d.source_url}
                target="_blank"
                rel="noreferrer noopener"
                className="text-primary inline-flex items-center gap-1 hover:underline"
              >
                <ExternalLink className="size-3" />
                {t("admin.collecte.queue.originalPage")}
              </a>
            )}
          </div>
          {offre.motif_rejet && (
            <p className="text-sm text-red-700" dir="auto">
              {t("admin.collecte.queue.reason")} {offre.motif_rejet}
            </p>
          )}
        </div>
        {offre.etat === "en_attente" && !rejet && (
          <div className="flex shrink-0 gap-2">
            <button
              type="button"
              disabled={approve.isPending}
              onClick={() => approve.mutate(offre.id)}
              className={BUTTON_PRIMARY}
            >
              <Check className="size-4" />
              {t("admin.collecte.queue.approve")}
            </button>
            <button
              type="button"
              onClick={() => setRejet(true)}
              className={cn(BUTTON_SECONDARY, "text-red-600 hover:bg-red-50")}
            >
              <X className="size-4" />
              {t("admin.collecte.queue.reject")}
            </button>
          </div>
        )}
      </div>
      {rejet && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            reject.mutate(
              { id: offre.id, motif: motif.trim() },
              { onSuccess: () => setRejet(false) },
            );
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <input
            value={motif}
            onChange={(e) => setMotif(e.target.value)}
            required
            minLength={3}
            maxLength={500}
            autoFocus
            placeholder={t("admin.collecte.queue.reasonPlaceholder")}
            className={cn(INPUT_CLASS, "min-w-64 flex-1")}
          />
          <button
            type="submit"
            disabled={reject.isPending || motif.trim().length < 3}
            className={cn(BUTTON_PRIMARY, "bg-red-600")}
          >
            {t("admin.collecte.queue.confirmReject")}
          </button>
          <button type="button" onClick={() => setRejet(false)} className={BUTTON_SECONDARY}>
            {t("admin.common.cancel")}
          </button>
        </form>
      )}
    </li>
  );
}
