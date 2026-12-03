import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import {
  BedDouble,
  FerrisWheel,
  FileUp,
  KeyRound,
  ListChecks,
  Percent,
  Trash2,
} from "lucide-react";

import { cn } from "@voyara/ui/lib/utils";

import { ApiKeysPanel } from "@/components/provider/ApiKeysPanel";
import { ImportPanel } from "@/components/provider/ImportPanel";
import { PromoEditor } from "@/components/provider/PromoEditor";
import {
  Field,
  FIELD_CLASS,
  StatutBadge,
  SubmitButton,
  errorMessage,
} from "@/components/provider/ProviderUi";
import { StayForm } from "@/components/provider/StayForm";
import { PromoPrice } from "@/components/offres/PromoPrice";
import { formatPrice } from "@/features/catalog/format";
import { useCategories } from "@/features/catalog/hooks";
import { categoryName } from "@/features/catalog/i18n-content";
import type { PromoFields } from "@/features/offres/promo";
import {
  useCreateActivity,
  useDeleteActivity,
  useMyActivities,
  useMyOffresEnvoyees,
  type EtatOffreEnvoyee,
  type OfferKind,
  type Statut,
} from "@/features/prestataire/hooks";

type Tab = "activity" | "stay" | "mine" | "import" | "api";

/** Champ fichier traduit : le texte natif (« Aucun fichier choisi »…) suit la
 *  langue du navigateur, pas celle du site — l'input est donc masqué derrière
 *  un bouton et le nom du fichier, libellés via i18n. */
function PhotoInput({ name }: { name: string }) {
  const { t } = useTranslation();
  const [fileName, setFileName] = useState<string | null>(null);
  return (
    <span
      className={cn(
        FIELD_CLASS,
        "focus-within:ring-ring flex items-center gap-3 py-2 focus-within:ring-2",
      )}
    >
      <input
        name={name}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        onChange={(event) => setFileName(event.currentTarget.files?.[0]?.name ?? null)}
      />
      <span className="bg-secondary text-foreground hover:bg-secondary/80 shrink-0 cursor-pointer rounded-lg px-3 py-1.5 font-medium transition-colors">
        {t("provider.fields.chooseFile")}
      </span>
      <span className="text-muted-foreground truncate">
        {fileName ?? t("provider.fields.noFile")}
      </span>
    </span>
  );
}

/** Brouillon du formulaire : enregistré à chaque saisie dans `sessionStorage`
 *  pour survivre au changement d'onglet ou de page (le formulaire est démonté),
 *  effacé après envoi. La photo n'est pas conservée : un fichier ne se sérialise
 *  pas. Accès protégés : le stockage peut être indisponible (navigation privée). */
const DRAFT_KEY = "voyara.provider.activityDraft";
type Draft = Record<string, string>;

function readDraft(): Draft {
  try {
    return JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? "{}") as Draft;
  } catch {
    return {};
  }
}

function saveDraft(form: HTMLFormElement) {
  const draft: Draft = {};
  new FormData(form).forEach((value, key) => {
    if (typeof value === "string") draft[key] = value;
  });
  try {
    sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
  } catch {
    // Stockage plein ou bloqué : le brouillon est simplement perdu.
  }
}

function clearDraft() {
  try {
    sessionStorage.removeItem(DRAFT_KEY);
  } catch {
    // Rien à faire.
  }
}

function ActivityForm({ onDone }: { onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const { data: categories } = useCategories();
  const createActivity = useCreateActivity();
  // Lu une seule fois au montage : le formulaire n'est rendu que côté client
  // (derrière RequireAuth), donc pas d'écart avec le rendu serveur.
  const [draft] = useState(readDraft);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const photo = form.get("photo");
    createActivity.mutate(
      {
        payload: {
          titre: String(form.get("titre")),
          description: String(form.get("description")),
          prix: Number(form.get("prix")),
          duree: Number(form.get("duree")),
          localisation: String(form.get("localisation")),
          category_id: Number(form.get("category_id")),
        },
        photo: photo instanceof File && photo.size > 0 ? photo : null,
      },
      {
        onSuccess: () => {
          clearDraft();
          toast.success(t("provider.submitted"));
          onDone();
        },
        onError: (error) => toast.error(errorMessage(t, error)),
      },
    );
  };

  return (
    <form
      onSubmit={handleSubmit}
      onChange={(event) => saveDraft(event.currentTarget)}
      className="space-y-5"
    >
      <Field label={t("provider.fields.title")}>
        <input
          name="titre"
          required
          minLength={3}
          maxLength={200}
          defaultValue={draft.titre}
          className={FIELD_CLASS}
        />
      </Field>
      <Field label={t("provider.fields.description")}>
        <textarea
          name="description"
          required
          minLength={10}
          rows={5}
          defaultValue={draft.description}
          className={FIELD_CLASS}
        />
      </Field>
      <div className="grid gap-5 sm:grid-cols-3">
        <Field label={t("provider.fields.price")}>
          <input
            name="prix"
            type="number"
            required
            min={1}
            step="0.5"
            defaultValue={draft.prix}
            className={FIELD_CLASS}
          />
        </Field>
        <Field label={t("provider.fields.duration")}>
          <input
            name="duree"
            type="number"
            required
            min={1}
            defaultValue={draft.duree}
            className={FIELD_CLASS}
          />
        </Field>
        <Field label={t("provider.fields.category")}>
          {/* `key` : les catégories arrivent après le montage ; on remonte le
              select à leur arrivée pour que la valeur du brouillon s'applique. */}
          <select
            key={categories?.length ?? 0}
            name="category_id"
            required
            defaultValue={draft.category_id}
            className={FIELD_CLASS}
          >
            {(categories ?? []).map((category) => (
              <option key={category.id} value={category.id}>
                {categoryName(category, i18n.language)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field label={t("provider.fields.location")}>
        <input
          name="localisation"
          required
          minLength={2}
          maxLength={255}
          placeholder={t("provider.fields.locationPlaceholder")}
          defaultValue={draft.localisation}
          className={FIELD_CLASS}
        />
      </Field>
      <Field label={t("provider.fields.photo")}>
        <PhotoInput name="photo" />
      </Field>
      <div className="flex justify-end">
        <SubmitButton pending={createActivity.isPending}>{t("provider.submit")}</SubmitButton>
      </div>
    </form>
  );
}

interface Row {
  key: string;
  kind: OfferKind;
  id: number;
  title: string;
  ref: string | null | undefined;
  normalPrice: number;
  unitKey: string;
  offer: PromoFields;
  statut: Statut;
  onDelete: (() => void) | null;
}

/** Mes activités (statut de modération, prix du jour, promotion datée) puis toutes les offres
 *  envoyées par import, formulaire ou API, avec leur état dans la file d'attente et le motif d'un refus. */
function MyPublications() {
  const { t } = useTranslation();
  const { data: activities, isLoading } = useMyActivities();
  const deleteActivity = useDeleteActivity();
  const [promoFor, setPromoFor] = useState<string | null>(null);

  const onDeleteError = (error: unknown) => toast.error(errorMessage(t, error));

  if (isLoading) {
    return <div className="bg-muted h-40 animate-pulse rounded-2xl" />;
  }

  // Une offre publiée peut avoir des réservations : sa suppression passe par l'admin.
  const rows: Row[] = (activities ?? []).map((a) => ({
    key: `a-${a.id}`,
    kind: "activity" as const,
    id: a.id,
    title: a.titre,
    ref: a.ref_externe,
    normalPrice: a.prix,
    unitKey: "catalog.perPerson",
    offer: a,
    statut: a.statut,
    onDelete:
      a.statut === "publiee" ? null : () => deleteActivity.mutate(a.id, { onError: onDeleteError }),
  }));

  return (
    <div className="space-y-8">
      {rows.length === 0 ? (
        <p className="border-input text-muted-foreground rounded-2xl border border-dashed px-5 py-12 text-center">
          {t("provider.empty")}
        </p>
      ) : (
        <ul className="divide-border border-border bg-card divide-y rounded-2xl border">
          {rows.map((row) => (
            <li key={row.key} className="px-5 py-4">
              <div className="flex flex-wrap items-center gap-4">
                <div className="min-w-0 flex-1">
                  <div className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs font-medium uppercase">
                    <span>{t(`provider.kind.${row.kind}`)}</span>
                    {row.ref && (
                      <code dir="ltr" className="bg-muted rounded px-1.5 normal-case">
                        {row.ref}
                      </code>
                    )}
                  </div>
                  <div className="truncate font-semibold">{row.title}</div>
                  <PromoPrice
                    normalPrice={row.normalPrice}
                    offer={row.offer}
                    unitKey={row.unitKey}
                  />
                  {row.offer.prix_promo != null && row.offer.promo_debut && row.offer.promo_fin && (
                    <div className="text-muted-foreground text-xs">
                      {t("provider.promo.period", {
                        price: row.offer.prix_promo,
                        start: row.offer.promo_debut,
                        end: row.offer.promo_fin,
                      })}
                    </div>
                  )}
                </div>
                <StatutBadge statut={row.statut} />
                <button
                  type="button"
                  onClick={() => setPromoFor(promoFor === row.key ? null : row.key)}
                  aria-expanded={promoFor === row.key}
                  className="hover:bg-muted inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold"
                >
                  <Percent className="size-3.5" />
                  {t("provider.promo.button")}
                </button>
                {row.onDelete && (
                  <button
                    type="button"
                    onClick={row.onDelete}
                    title={t("provider.delete")}
                    className="text-muted-foreground rounded-lg p-2 transition-colors hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="size-4" />
                  </button>
                )}
              </div>
              {promoFor === row.key && (
                <PromoEditor
                  kind={row.kind}
                  id={row.id}
                  normalPrice={row.normalPrice}
                  offer={row.offer}
                  onClose={() => setPromoFor(null)}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      <OffresEnvoyees />
    </div>
  );
}

const TON_ETAT: Record<EtatOffreEnvoyee, string> = {
  en_attente: "bg-amber-100 text-amber-800",
  publiee: "bg-emerald-100 text-emerald-800",
  rejetee: "bg-red-100 text-red-700",
  doublon: "bg-muted text-muted-foreground",
};

/** Offres envoyées par import, formulaire ou API : état dans la file d'attente de Voyara. */
function OffresEnvoyees() {
  const { t } = useTranslation();
  const { data: offres, isLoading } = useMyOffresEnvoyees();
  if (isLoading) return <div className="bg-muted h-24 animate-pulse rounded-2xl" />;
  if (!offres || offres.length === 0) return null;
  return (
    <section className="space-y-3" aria-labelledby="offres-envoyees">
      <div>
        <h2 id="offres-envoyees" className="text-lg font-semibold">
          {t("provider.sent.title")}
        </h2>
        <p className="text-muted-foreground text-sm">{t("provider.sent.subtitle")}</p>
      </div>
      <ul className="divide-border border-border bg-card divide-y rounded-2xl border">
        {offres.map((o) => (
          <li key={o.id} className="flex flex-wrap items-start gap-3 px-5 py-3">
            <div className="min-w-0 flex-1">
              <div className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs font-medium uppercase">
                <span>{t(`provider.sent.types.${o.type_offre}`)}</span>
                <code dir="ltr" className="bg-muted rounded px-1.5 normal-case">
                  {o.ref_externe}
                </code>
              </div>
              <div className="truncate font-semibold">{o.titre}</div>
              {o.prix_dt != null && (
                <div className="text-muted-foreground text-sm tabular-nums">
                  {formatPrice(o.prix_dt)}
                  {o.prix_promo_dt != null && o.promo_debut && o.promo_fin && (
                    <>
                      {" · "}
                      {t("provider.promo.period", {
                        price: o.prix_promo_dt,
                        start: o.promo_debut,
                        end: o.promo_fin,
                      })}
                    </>
                  )}
                </div>
              )}
              {o.motif_rejet && (
                <p className="text-sm text-red-700" dir="auto">
                  {t("provider.sent.reason")} {o.motif_rejet}
                </p>
              )}
            </div>
            <span
              className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", TON_ETAT[o.etat])}
            >
              {t(`provider.sent.etat.${o.etat}`)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function ProviderSpacePage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("activity");

  const tabs = [
    { id: "activity" as const, label: t("provider.tabs.activity"), Icon: FerrisWheel },
    { id: "stay" as const, label: t("provider.tabs.stay"), Icon: BedDouble },
    { id: "mine" as const, label: t("provider.tabs.mine"), Icon: ListChecks },
    { id: "import" as const, label: t("provider.tabs.import"), Icon: FileUp },
    { id: "api" as const, label: t("provider.tabs.api"), Icon: KeyRound },
  ];

  return (
    <main className="mx-auto w-full max-w-4xl px-4 py-10 sm:px-8">
      <h1 className="font-display mb-2 text-4xl">{t("provider.title")}</h1>
      <p className="text-muted-foreground mb-8">{t("provider.subtitle")}</p>

      <div className="border-border mb-6 flex gap-1 overflow-x-auto border-b">
        {tabs.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={cn(
              "flex shrink-0 items-center gap-2 border-b-2 px-3 pt-1 pb-2.5 text-[15px] font-semibold transition-colors",
              tab === id
                ? "border-primary text-primary"
                : "text-foreground/70 hover:text-foreground border-transparent",
            )}
          >
            <Icon className="size-[18px]" strokeWidth={1.7} />
            {label}
          </button>
        ))}
      </div>

      {tab === "activity" && <ActivityForm onDone={() => setTab("mine")} />}
      {tab === "stay" && <StayForm onDone={() => setTab("mine")} />}
      {tab === "mine" && <MyPublications />}
      {tab === "import" && <ImportPanel />}
      {tab === "api" && <ApiKeysPanel />}

      {(tab === "activity" || tab === "stay") && (
        <p className="text-muted-foreground mt-6 text-sm">{t("provider.moderationNote")}</p>
      )}
    </main>
  );
}
