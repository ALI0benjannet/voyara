export const endpoints = {
  auth: {
    register: "/api/v1/auth/register",
    login: "/api/v1/auth/login",
    logout: "/api/v1/auth/logout",
    refresh: "/api/v1/auth/refresh",
    me: "/api/v1/auth/me",
    avatar: "/api/v1/auth/me/avatar",
    verifyEmail: "/api/v1/auth/verify-email",
    resendVerification: "/api/v1/auth/resend-verification",
    forgotPassword: "/api/v1/auth/forgot-password",
    validateResetToken: "/api/v1/auth/validate-reset-token",
    resetPassword: "/api/v1/auth/reset-password",
    changePassword: "/api/v1/auth/change-password",
  },
  admin: {
    stats: "/api/v1/admin/stats",
    users: "/api/v1/admin/users",
    bookings: "/api/v1/admin/bookings",
    activities: "/api/v1/admin/activities",
    payments: "/api/v1/admin/payments",
  },
  activities: {
    list: "/api/v1/activities",
    detail: (id: string | number) => `/api/v1/activities/${id}`,
    availabilities: (id: string | number) => `/api/v1/activities/${id}/availabilities`,
  },
  categories: { list: "/api/v1/categories" },
  bookings: {
    list: "/api/v1/bookings",
    create: "/api/v1/bookings",
    detail: (id: string | number) => `/api/v1/bookings/${id}`,
    cancel: (id: string | number) => `/api/v1/bookings/${id}`,
    qrcode: (id: string | number) => `/api/v1/bookings/${id}/qrcode`,
    validatePromo: "/api/v1/bookings/validate-promo",
  },
  payments: {
    createIntent: "/api/v1/payments/create-intent",
    mockConfirm: "/api/v1/payments/mock-confirm",
  },
  favorites: {
    list: "/api/v1/favorites",
    add: "/api/v1/favorites",
    remove: (activityId: string | number) => `/api/v1/favorites/${activityId}`,
  },
  prestataire: {
    activities: "/api/v1/prestataire/activities",
    activity: (id: string | number) => `/api/v1/prestataire/activities/${id}`,
    activityPhoto: (id: string | number) => `/api/v1/prestataire/activities/${id}/photo`,
    activityPromo: (id: string | number) => `/api/v1/prestataire/activities/${id}/promo`,
    /** Flux des partenaires (collecte, lot 3) : tout passe par la file du lot 1. */
    offres: "/api/v1/prestataire/offres",
    offresImportees: "/api/v1/prestataire/offres-importees",
    import: "/api/v1/prestataire/import",
    importTemplate: "/api/v1/prestataire/import/modele",
    apiKeys: "/api/v1/prestataire/cles",
    apiKey: (id: string | number) => `/api/v1/prestataire/cles/${id}`,
    /** Poussée par le système du partenaire (en-tête X-Api-Key, sans JWT). */
    pushOffers: "/api/v1/prestataire/api/offres",
  },
  moderation: {
    activities: "/api/v1/moderation/activities",
    activity: (id: string | number) => `/api/v1/moderation/activities/${id}`,
  },
  reviews: { list: "/api/v1/reviews", create: "/api/v1/reviews", stats: "/api/v1/reviews/stats" },
  /** Moteur IA (service ai, ADR-007) : préfixe /api/ai, hors /api/v1. */
  ai: {
    comprendre: "/api/ai/comprendre",
    /** Étape 9 : dialogue guidé (une question à la fois, au plus 4), puis itinéraire. */
    planifierTour: "/api/ai/planifier/tour",
    itineraire: "/api/ai/itineraire",
    /** Étape 9 : suggestions de destination (29 villes + Photon/OpenStreetMap) et ville la plus proche. */
    lieux: { suggestions: "/api/ai/lieux/suggestions", proche: "/api/ai/lieux/proche" },
    /** Module 3 (étape 6) : recommandation explicable et reformulation facultative des raisons. */
    recommander: "/api/ai/recommander",
    reformuler: "/api/ai/recommander/reformuler",
    /** Démonstration temporaire de la validation Deep Learning (page « DL test »), sans LLM. */
    dl: {
      resultats: "/api/ai/dl/resultats",
      etat: "/api/ai/dl/etat",
      exemples: "/api/ai/dl/exemples",
      prechauffer: "/api/ai/dl/prechauffer",
      rechercher: "/api/ai/dl/rechercher",
      classifier: "/api/ai/dl/classifier",
    },
    /** Démonstration temporaire de la validation LLM (page « LLM test »), calculs en arrière-plan. */
    llm: {
      exemples: "/api/ai/llm/exemples",
      resultats: "/api/ai/llm/resultats",
      prechauffer: "/api/ai/llm/prechauffer",
      comprendre: "/api/ai/llm/comprendre",
      tache: (id: string) => `/api/ai/llm/comprendre/${encodeURIComponent(id)}`,
      signaler: "/api/ai/llm/signaler",
    },
  },
} as const;
