/** Frise et carte de l'itinéraire (étape 9) : calculs purs, sans React, testés à part.
 *
 * Le serveur pose sur chaque étape son nom et sa position quand il les connaît
 * (services/ai/app/itineraire/lieux_etapes.py). Ici, on se contente de :
 * - donner une clé stable à chaque étape (jour, créneau, rang) ;
 * - regrouper les étapes d'un même jour qui ont exactement la même position (aéroport : vol,
 *   transfert, prise de voiture) en un seul repère numéroté ;
 * - fournir le trajet de chaque jour, dans l'ordre des étapes.
 * Aucune position n'est inventée : une étape sans coordonnées reste dans la frise, hors carte. */

import type { EtapeItineraire, HebergementRetenu, JourItineraire } from "./planifier";

/** Couleur de chaque jour (repères et trajets). MapLibre ne lit pas les variables CSS : valeurs fixes,
 *  contrastées sur fond clair et sombre. */
export const COULEURS_JOURS = ["#0f766e", "#c2410c", "#7c3aed", "#0369a1", "#be123c", "#4d7c0f"];

export const couleurJour = (jour: number) => COULEURS_JOURS[jour % COULEURS_JOURS.length]!;

export const cleEtape = (jour: number, creneau: number, rang: number) =>
  `${jour}-${creneau}-${rang}`;

export interface PointCarte {
  id: string;
  jour: number; // index du jour (0 = premier jour)
  numero: number; // numéro du repère dans la journée (1, 2, 3…)
  noms: string[]; // noms connus des étapes regroupées
  latitude: number;
  longitude: number;
  cles: string[]; // étapes de la frise représentées par ce repère
}

export interface DonneesCarte {
  points: PointCarte[];
  /** Repère de l'étape, par clé d'étape (étapes avec position seulement). */
  pointDeLEtape: Record<string, PointCarte>;
  /** Trajet de chaque jour : positions [lng, lat] dans l'ordre des repères. */
  trajets: { jour: number; coordonnees: [number, number][] }[];
  hebergement: { nom: string | null; latitude: number; longitude: number } | null;
}

export const aUnePosition = (e: Pick<EtapeItineraire, "latitude" | "longitude">) =>
  typeof e.latitude === "number" && typeof e.longitude === "number";

export function donneesCarte(
  jours: JourItineraire[],
  hebergement?: HebergementRetenu | null,
): DonneesCarte {
  const points: PointCarte[] = [];
  const pointDeLEtape: Record<string, PointCarte> = {};
  const trajets: DonneesCarte["trajets"] = [];

  jours.forEach((jour, j) => {
    const duJour: PointCarte[] = [];
    jour.creneaux.forEach((creneau, c) => {
      creneau.etapes.forEach((etape, r) => {
        if (!aUnePosition(etape)) return;
        const cle = cleEtape(j, c, r);
        const lat = etape.latitude as number;
        const lng = etape.longitude as number;
        let point = duJour.find((p) => p.latitude === lat && p.longitude === lng);
        if (!point) {
          point = {
            id: `p${j}-${duJour.length + 1}`,
            jour: j,
            numero: duJour.length + 1,
            noms: [],
            latitude: lat,
            longitude: lng,
            cles: [],
          };
          duJour.push(point);
        }
        point.cles.push(cle);
        if (etape.nom && !point.noms.includes(etape.nom)) point.noms.push(etape.nom);
        pointDeLEtape[cle] = point;
      });
    });
    points.push(...duJour);
    if (duJour.length > 1) {
      trajets.push({ jour: j, coordonnees: duJour.map((p) => [p.longitude, p.latitude]) });
    }
  });

  const h =
    hebergement &&
    typeof hebergement.latitude === "number" &&
    typeof hebergement.longitude === "number"
      ? { nom: hebergement.titre, latitude: hebergement.latitude, longitude: hebergement.longitude }
      : null;
  return { points, pointDeLEtape, trajets, hebergement: h };
}

/** Durée lisible : 45 → { h: 0, m: 45 } ; 90 → { h: 1, m: 30 } (le texte est traduit par l'appelant). */
export function decouperDuree(minutes: number): { h: number; m: number } {
  const total = Math.max(0, Math.round(minutes));
  return { h: Math.floor(total / 60), m: total % 60 };
}

/** Date d'un jour (« 2026-12-10 ») à midi heure locale : pas de décalage d'un jour selon le fuseau. */
export const dateDuJour = (iso: string) => new Date(`${iso.slice(0, 10)}T12:00:00`);
