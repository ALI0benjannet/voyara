import type { Metadata } from "next";

import { LlmTest } from "@/components/llm-test/LlmTest";

/** Page TEMPORAIRE de démonstration de la validation LLM (module 1 : règles, Ollama seul,
 *  hybride). À retirer avec le bouton « LLM test » de l'en-tête, comme « DL test ». */
export const metadata: Metadata = {
  title: "LLM test",
  robots: { index: false, follow: false },
};

export default function LlmTestPage() {
  return <LlmTest />;
}
