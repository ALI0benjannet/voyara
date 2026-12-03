"use client";

import { useId, useState, type KeyboardEvent } from "react";
import { Loader2, LocateFixed, MapPin, X } from "lucide-react";

import { procheApi, useSuggestionsLieux, type SuggestionLieu } from "@/features/ai/planifier";
import { useHydratedTranslation } from "@/features/i18n/use-hydrated-language";

interface Props {
  /** Ville couverte choisie (nom du référentiel), ou null. */
  valeur: string | null;
  onChange: (ville: string | null, libelle?: string) => void;
  /** Affiche le bouton « Ma position » (ville de départ). */
  avecPosition?: boolean;
  /** Libellé accessible du champ. */
  etiquette: string;
  autoFocus?: boolean;
}

/** Sélecteur de destination avec suggestions (motif ARIA « combobox ») : les 29 villes couvertes d'abord,
 *  puis les lieux d'OpenStreetMap (Photon) rattachés à la ville couverte la plus proche.
 *  Clavier : ↓ ↑ pour parcourir, Entrée pour choisir, Échap pour fermer — sans animation. */
export function DestinationPicker({
  valeur,
  onChange,
  avecPosition = false,
  etiquette,
  autoFocus,
}: Props) {
  const { t } = useHydratedTranslation();
  const idListe = useId();
  const [saisie, setSaisie] = useState("");
  const [ouvert, setOuvert] = useState(false);
  const [actif, setActif] = useState(0);
  const [position, setPosition] = useState<"inactif" | "recherche" | "refus">("inactif");
  const suggestions = useSuggestionsLieux(ouvert ? saisie : "");
  const liste = suggestions.data?.suggestions ?? [];

  const choisir = (s: SuggestionLieu) => {
    onChange(s.ville, s.libelle);
    setSaisie(s.libelle);
    setOuvert(false);
  };

  const clavier = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" && liste.length) {
      e.preventDefault();
      setOuvert(true);
      setActif((i) => (i + 1) % liste.length);
    } else if (e.key === "ArrowUp" && liste.length) {
      e.preventDefault();
      setActif((i) => (i - 1 + liste.length) % liste.length);
    } else if (e.key === "Enter" && ouvert && liste[actif]) {
      e.preventDefault();
      choisir(liste[actif]);
    } else if (e.key === "Escape") {
      setOuvert(false);
    }
  };

  const localiser = () => {
    if (!("geolocation" in navigator)) return setPosition("refus");
    setPosition("recherche");
    navigator.geolocation.getCurrentPosition(
      async ({ coords }) => {
        const ville = await procheApi(coords.latitude, coords.longitude).catch(() => null);
        setPosition(ville ? "inactif" : "refus");
        if (ville) choisir(ville);
      },
      () => setPosition("refus"),
      { timeout: 10_000, maximumAge: 600_000 },
    );
  };

  const montrerListe = ouvert && saisie.trim().length > 0;

  return (
    <div className="relative">
      <div className="border-border bg-background focus-within:border-primary focus-within:ring-primary/20 flex items-center gap-2 rounded-xl border px-3 py-2 transition-[border-color,box-shadow] duration-150 focus-within:ring-2">
        <MapPin aria-hidden className="text-primary size-4 shrink-0" />
        <input
          type="text"
          role="combobox"
          aria-label={etiquette}
          aria-expanded={montrerListe}
          aria-controls={idListe}
          aria-autocomplete="list"
          aria-activedescendant={montrerListe && liste[actif] ? `${idListe}-${actif}` : undefined}
          autoFocus={autoFocus}
          autoComplete="off"
          value={saisie}
          placeholder={t("home.aiPlanner.dialogue.place.placeholder")}
          onChange={(e) => {
            setSaisie(e.target.value);
            setActif(0);
            setOuvert(true);
            if (valeur) onChange(null);
          }}
          onFocus={() => setOuvert(true)}
          onBlur={() => setTimeout(() => setOuvert(false), 120)}
          onKeyDown={clavier}
          className="text-foreground placeholder:text-foreground/40 min-w-0 flex-1 bg-transparent text-sm focus:outline-none"
        />
        {suggestions.isFetching && (
          <Loader2 aria-hidden className="text-muted-foreground size-4 animate-spin" />
        )}
        {saisie && (
          <button
            type="button"
            aria-label={t("home.aiPlanner.dialogue.place.clear")}
            onClick={() => {
              setSaisie("");
              onChange(null);
            }}
            className="text-muted-foreground hover:text-foreground rounded-full p-0.5 transition-colors duration-150"
          >
            <X aria-hidden className="size-3.5" />
          </button>
        )}
        {avecPosition && (
          <button
            type="button"
            onClick={localiser}
            disabled={position === "recherche"}
            className="text-primary hover:bg-primary/10 inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-1 text-xs font-semibold transition-[background-color,transform] duration-150 active:scale-[.97] disabled:opacity-60"
          >
            <LocateFixed aria-hidden className="size-3.5" />
            {t("home.aiPlanner.dialogue.place.locate")}
          </button>
        )}
      </div>

      {montrerListe && (
        <ul
          id={idListe}
          role="listbox"
          aria-label={etiquette}
          className="border-border bg-card absolute inset-x-0 top-full z-20 mt-1 max-h-64 overflow-auto rounded-xl border p-1 shadow-lg"
        >
          {liste.length === 0 && !suggestions.isFetching && (
            <li className="text-muted-foreground px-3 py-2 text-xs">
              {t("home.aiPlanner.dialogue.place.none")}
            </li>
          )}
          {liste.map((s, i) => (
            <li
              key={`${s.ville}-${s.libelle}`}
              id={`${idListe}-${i}`}
              role="option"
              aria-selected={i === actif}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => choisir(s)}
              onMouseEnter={() => setActif(i)}
              className={`flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm ${
                i === actif ? "bg-primary/10 text-primary" : "text-foreground"
              }`}
            >
              <span className="truncate">{s.libelle}</span>
              {s.source === "photon" && s.ville !== s.libelle && (
                <span className="text-muted-foreground shrink-0 text-xs">
                  {t("home.aiPlanner.dialogue.place.near", {
                    ville: s.ville,
                    km: Math.round(s.distance_km),
                  })}
                </span>
              )}
            </li>
          ))}
          {suggestions.data?.avertissements.includes("photon_indisponible") && (
            <li className="text-muted-foreground px-3 py-1.5 text-[11px]">
              {t("home.aiPlanner.dialogue.place.offline")}
            </li>
          )}
        </ul>
      )}
      {position === "refus" && (
        <p role="status" className="text-muted-foreground mt-1 text-xs">
          {t("home.aiPlanner.dialogue.place.locateDenied")}
        </p>
      )}
    </div>
  );
}
