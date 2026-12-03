"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import type { GeoJSONSource, Map as MapLibreMap, Marker, StyleSpecification } from "maplibre-gl";

import { couleurJour, type DonneesCarte } from "@/features/ai/frise";

import { ATTRIBUTION, STYLE_URL, TUNISIA, labelExpression } from "../map/libelles";

import "maplibre-gl/dist/maplibre-gl.css";
import "../map/map-theme.css";

export interface CarteItineraireProps {
  donnees: DonneesCarte;
  /** Repère mis en évidence (étape choisie dans la frise). */
  selection: string | null;
  /** Clic sur un repère : l'identifiant du point. */
  onSelect: (pointId: string) => void;
  className?: string;
}

const SOURCE_TRAJETS = "voyara-trajets";

function geojsonTrajets(donnees: DonneesCarte) {
  return {
    type: "FeatureCollection" as const,
    features: donnees.trajets.map((t) => ({
      type: "Feature" as const,
      properties: { couleur: couleurJour(t.jour) },
      geometry: { type: "LineString" as const, coordinates: t.coordonnees },
    })),
  };
}

/** Carte de l'itinéraire (MapLibre, tuiles OpenStreetMap) : un repère numéroté par lieu et par jour,
 *  le trajet de chaque jour, l'hébergement. Les repères sont des boutons : clic ou Entrée → étape
 *  correspondante dans la frise. MapLibre touche à `window` dès l'import : monter via le loader. */
export function CarteItineraire({ donnees, selection, onSelect, className }: CarteItineraireProps) {
  const conteneur = useRef<HTMLDivElement | null>(null);
  const carte = useRef<MapLibreMap | null>(null);
  const reperes = useRef<Map<string, Marker>>(new Map());
  const charge = useRef(false);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const { t, i18n } = useTranslation();
  const lang = i18n.language?.split("-")[0] ?? "fr";

  // 1. Création de la carte, une seule fois.
  useEffect(() => {
    let annule = false;
    void import("maplibre-gl").then((mod) => {
      const maplibregl = mod.default ?? mod;
      if (annule || !conteneur.current || carte.current) return;
      const map = new maplibregl.Map({
        container: conteneur.current,
        style: STYLE_URL as unknown as StyleSpecification,
        center: TUNISIA,
        zoom: 5,
        attributionControl: false,
        scrollZoom: false,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-left");
      map.addControl(
        new maplibregl.AttributionControl({ compact: true, customAttribution: ATTRIBUTION }),
        "bottom-right",
      );
      map.on("click", () => map.scrollZoom.enable());
      map.on("mouseout", () => map.scrollZoom.disable());
      map.on("load", () => {
        charge.current = true;
      });
      carte.current = map;
    });
    const liste = reperes.current;
    return () => {
      annule = true;
      for (const r of liste.values()) r.remove();
      liste.clear();
      carte.current?.remove();
      carte.current = null;
      charge.current = false;
    };
  }, []);

  // 2. Langue des libellés du fond de carte.
  useEffect(() => {
    const map = carte.current;
    if (!map) return;
    const appliquer = () => {
      for (const couche of map.getStyle()?.layers ?? []) {
        if (couche.type !== "symbol" || !("layout" in couche) || !couche.layout?.["text-field"])
          continue;
        try {
          map.setLayoutProperty(couche.id, "text-field", labelExpression(lang));
        } catch {
          // couche sans ce champ : laissée dans sa langue d'origine
        }
      }
    };
    if (charge.current && map.isStyleLoaded()) appliquer();
    else map.once("load", appliquer);
  }, [lang]);

  // 3. Repères, trajets et cadrage, à chaque nouvel itinéraire.
  useEffect(() => {
    let annule = false;
    void import("maplibre-gl").then((mod) => {
      const maplibregl = mod.default ?? mod;
      const map = carte.current;
      if (annule || !map) return;

      for (const r of reperes.current.values()) r.remove();
      reperes.current.clear();

      const ajouter = (id: string, el: HTMLElement, lng: number, lat: number) => {
        reperes.current.set(
          id,
          new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat([lng, lat]).addTo(map),
        );
      };

      if (donnees.hebergement) {
        const el = document.createElement("span");
        el.className = "vy-repere vy-repere-hebergement";
        el.textContent = "H";
        el.setAttribute("role", "img");
        el.setAttribute(
          "aria-label",
          t("home.aiPlanner.dialogue.itinerary.map.stay", {
            nom: donnees.hebergement.nom ?? "",
          }),
        );
        ajouter("hebergement", el, donnees.hebergement.longitude, donnees.hebergement.latitude);
      }
      for (const point of donnees.points) {
        const el = document.createElement("button");
        el.type = "button";
        el.className = "vy-repere";
        el.dataset.point = point.id;
        el.style.background = couleurJour(point.jour);
        el.textContent = String(point.numero);
        el.setAttribute(
          "aria-label",
          t("home.aiPlanner.dialogue.itinerary.map.marker", {
            jour: point.jour + 1,
            n: point.numero,
            nom: point.noms.join(" · ") || t("home.aiPlanner.dialogue.itinerary.map.place"),
          }),
        );
        el.addEventListener("click", (event) => {
          event.stopPropagation();
          onSelectRef.current(point.id);
        });
        ajouter(point.id, el, point.longitude, point.latitude);
      }

      const dessiner = () => {
        const donneesGeo = geojsonTrajets(donnees);
        const source = map.getSource(SOURCE_TRAJETS) as GeoJSONSource | undefined;
        if (source) {
          source.setData(donneesGeo);
          return;
        }
        map.addSource(SOURCE_TRAJETS, { type: "geojson", data: donneesGeo });
        map.addLayer({
          id: SOURCE_TRAJETS,
          type: "line",
          source: SOURCE_TRAJETS,
          layout: { "line-join": "round", "line-cap": "round" },
          paint: {
            "line-color": ["get", "couleur"],
            "line-width": 3,
            "line-opacity": 0.75,
            "line-dasharray": [2, 1.5],
          },
        });
      };
      if (charge.current && map.isStyleLoaded()) dessiner();
      else map.once("load", dessiner);

      const positions: [number, number][] = donnees.points.map((p) => [p.longitude, p.latitude]);
      if (donnees.hebergement)
        positions.push([donnees.hebergement.longitude, donnees.hebergement.latitude]);
      if (positions.length === 1) {
        map.jumpTo({ center: positions[0]!, zoom: 12 });
      } else if (positions.length > 1) {
        const cadre = new maplibregl.LngLatBounds();
        for (const p of positions) cadre.extend(p);
        map.fitBounds(cadre, { padding: 48, maxZoom: 13, animate: false });
      }
    });
    return () => {
      annule = true;
    };
  }, [donnees, t]);

  // 4. Repère choisi : mis en avant et centré.
  useEffect(() => {
    for (const [id, repere] of reperes.current) {
      repere.getElement().classList.toggle("vy-repere-choisi", id === selection);
    }
    const choisi = selection ? reperes.current.get(selection) : undefined;
    if (choisi && carte.current) {
      carte.current.easeTo({ center: choisi.getLngLat(), duration: 400 });
    }
  }, [selection, donnees]);

  return (
    <div className={className}>
      <div
        ref={conteneur}
        role="application"
        aria-label={t("home.aiPlanner.dialogue.itinerary.map.title")}
        className="size-full"
      />
    </div>
  );
}

export default CarteItineraire;
