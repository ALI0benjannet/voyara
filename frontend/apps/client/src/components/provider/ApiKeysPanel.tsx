"use client";

import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Copy, KeyRound } from "lucide-react";

import { env } from "@voyara/api/env";
import { endpoints } from "@voyara/api/endpoints";

import { FIELD_CLASS, SubmitButton, errorMessage } from "@/components/provider/ProviderUi";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/features/prestataire/hooks";

/**
 * Clés d'API du prestataire (collecte, lot 3) : son propre système pousse ses
 * offres vers Voyara sans intervention (`POST …/prestataire/api/offres`, en-tête
 * `X-Api-Key`). Voyara ne stocke que l'empreinte : la clé n'est affichée qu'une
 * fois, à sa création. Une clé révoquée est refusée immédiatement.
 */
export function ApiKeysPanel() {
  const { t, i18n } = useTranslation();
  const { data: keys, isLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();
  const [newKey, setNewKey] = useState<string | null>(null);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formElement = event.currentTarget;
    const nom = String(new FormData(formElement).get("nom") ?? "").trim();
    createKey.mutate(nom, {
      onSuccess: (created) => {
        setNewKey(created.cle);
        formElement.reset();
      },
      onError: (error) => toast.error(errorMessage(t, error)),
    });
  };

  const copy = (text: string) =>
    navigator.clipboard
      .writeText(text)
      .then(() => toast.success(t("provider.api.copied")))
      .catch(() => undefined);

  const date = (iso: string) => new Date(iso).toLocaleDateString(i18n.language);
  // URL absolue, telle qu'un système externe doit l'appeler (le site relaie /api vers
  // le gateway). Composant rendu côté navigateur uniquement (derrière RequireAuth).
  const pushUrl = new URL(
    `${env.VITE_API_URL}${endpoints.prestataire.pushOffers}`,
    window.location.origin,
  ).href;

  return (
    <div className="space-y-6">
      <p className="text-muted-foreground text-sm">{t("provider.api.help")}</p>

      <form onSubmit={handleSubmit} className="flex flex-wrap items-end gap-3">
        <label className="min-w-56 flex-1 space-y-2">
          <span className="text-foreground/85 block text-sm font-medium">
            {t("provider.api.name")}
          </span>
          <input
            name="nom"
            required
            maxLength={100}
            placeholder={t("provider.api.namePlaceholder")}
            className={FIELD_CLASS}
          />
        </label>
        <SubmitButton pending={createKey.isPending}>{t("provider.api.create")}</SubmitButton>
      </form>

      {newKey && (
        <div role="alert" className="space-y-2 rounded-2xl border border-amber-300 bg-amber-50 p-4">
          <p className="text-sm font-semibold text-amber-900">{t("provider.api.showOnce")}</p>
          <div className="flex items-center gap-2">
            <code
              dir="ltr"
              className="bg-card flex-1 rounded-lg border px-3 py-2 text-xs break-all"
            >
              {newKey}
            </code>
            <button
              type="button"
              onClick={() => copy(newKey)}
              title={t("provider.api.copy")}
              className="hover:bg-card rounded-lg border p-2"
            >
              <Copy className="size-4" />
            </button>
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="bg-muted h-24 animate-pulse rounded-2xl" />
      ) : (keys ?? []).length === 0 ? (
        <p className="border-input text-muted-foreground rounded-2xl border border-dashed px-5 py-8 text-center text-sm">
          {t("provider.api.empty")}
        </p>
      ) : (
        <ul className="divide-border border-border bg-card divide-y rounded-2xl border">
          {(keys ?? []).map((key) => (
            <li key={key.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
              <KeyRound className="text-muted-foreground size-4" />
              <div className="min-w-0 flex-1">
                <div className="font-semibold">{key.nom}</div>
                <div className="text-muted-foreground text-xs">
                  <code dir="ltr">{key.prefixe}…</code> · {t("provider.api.createdOn")}{" "}
                  {date(key.cree_le)}
                  {key.derniere_utilisation &&
                    ` · ${t("provider.api.lastUsed")} ${date(key.derniere_utilisation)}`}
                </div>
              </div>
              {key.revoquee_le ? (
                <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-semibold text-red-700">
                  {t("provider.api.revoked")}
                </span>
              ) : (
                <button
                  type="button"
                  disabled={revokeKey.isPending}
                  onClick={() =>
                    revokeKey.mutate(key.id, {
                      onSuccess: () => toast.success(t("provider.api.revokedToast")),
                      onError: (error) => toast.error(errorMessage(t, error)),
                    })
                  }
                  className="rounded-lg border px-3 py-1.5 text-xs font-semibold text-red-600 hover:bg-red-50"
                >
                  {t("provider.api.revoke")}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      <section className="border-border space-y-2 rounded-2xl border p-4">
        <h3 className="text-sm font-semibold">{t("provider.api.usageTitle")}</h3>
        {/* Exemple de commande : toujours de gauche à droite, même en arabe. */}
        <pre dir="ltr" className="bg-muted overflow-x-auto rounded-lg p-3 text-start text-xs">
          {`curl -X POST ${pushUrl} \\
  -H "X-Api-Key: vya_…" -H "Content-Type: application/json" \\
  -d '{"offres": [{"type_offre": "sejour", "ref_externe": "HOT-001", …}]}'`}
        </pre>
        <p className="text-muted-foreground text-xs">{t("provider.api.usageHelp")}</p>
      </section>
    </div>
  );
}
