/** Fond de carte et langue des libellés, communs aux cartes du site (catalogue, itinéraire). */

/** Fond de carte vectoriel OpenStreetMap (schéma OpenMapTiles), servi
 *  gratuitement par OpenFreeMap — pas de clé API, pas de quota. */
export const STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";

/** Centre de repli : la Tunisie, quand aucun point n'est géolocalisé. */
export const TUNISIA: [number, number] = [9.6, 34.0]; // MapLibre attend [lng, lat]

/** Langues de l'interface → clé de nom dans les tuiles OpenMapTiles.
 *  `name:latin` translittère quand la langue n'existe pas dans les données. */
const NAME_FIELD: Record<string, string> = {
  fr: "name:fr",
  en: "name:en",
  ar: "name:ar",
};

/** Expression MapLibre : nom dans la langue demandée, sinon translittération
 *  latine, sinon le nom local. Évite les libellés vides sur les lieux qui
 *  n'ont pas de traduction (fréquent pour les petites localités tunisiennes). */
export function labelExpression(lang: string) {
  const field = NAME_FIELD[lang] ?? "name:latin";
  return ["coalesce", ["get", field], ["get", "name:latin"], ["get", "name"]];
}

export const ATTRIBUTION =
  '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a> · <a href="https://openfreemap.org">OpenFreeMap</a>';
