"use client";

import dynamic from "next/dynamic";

import type { CarteItineraireProps } from "./CarteItineraire";

/** MapLibre accède à `window` dès l'import : la carte n'est chargée que dans le navigateur. */
const CarteItineraire = dynamic(() => import("./CarteItineraire").then((m) => m.CarteItineraire), {
  ssr: false,
  loading: () => (
    <div
      aria-hidden
      className="from-background to-secondary size-full animate-pulse bg-gradient-to-br"
    />
  ),
});

export function CarteItineraireLoader(props: CarteItineraireProps) {
  return <CarteItineraire {...props} />;
}
