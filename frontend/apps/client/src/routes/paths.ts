export const paths = {
  home: "/",
  activities: "/activities",
  stays: "/stays",
  flights: "/flights",
  carRentals: "/car-rentals",
  transfers: "/transfers",
  provider: "/provider",
  favorites: "/favorites",
  bookings: "/bookings",
  login: "/login",
  register: "/register",
  verifyEmail: "/verify-email",
  forgotPassword: "/forgot-password",
  resetPassword: "/reset-password",
  checkEmail: "/check-email",
  profile: "/profile",
  forbidden: "/403",
  /** TEMPORAIRE : démonstration de la validation Deep Learning. */
  dlTest: "/dl-test",
  /** TEMPORAIRE : démonstration de la validation LLM (module 1 : règles, Ollama seul, hybride). */
  llmTest: "/llm-test",
  admin: {
    root: "/admin",
    dashboard: "/admin/dashboard",
  },
} as const;