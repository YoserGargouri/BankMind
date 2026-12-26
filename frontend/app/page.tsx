"use client";

import { useCallback, useMemo, useState } from "react";

import { type Options, FilterBar } from "@/components/FilterBar";
import { MetricsBar } from "@/components/MetricsBar";
import { ResultList } from "@/components/ResultList";
import { SearchBar } from "@/components/SearchBar";
import { SourceDrawer } from "@/components/SourceDrawer";
import { useSearchStream } from "@/hooks/useSearchStream";
import { sessionId } from "@/lib/api";
import { queryTerms } from "@/lib/text";
import type { Hit, SearchMode } from "@/lib/types";

const DEFAULT_OPTIONS: Options = {
  filters: { lang: null, status: "en_vigueur", category: null, access_levels: ["public"] },
  // sans GPU le reranker prend ~48 s : .env.local peut choisir "hybrid" pour une démo
  mode: (process.env.NEXT_PUBLIC_DEFAULT_MODE as SearchMode | undefined) ?? "hybrid_rerank",
  topK: 5,
};

export default function Home() {
  const { state, search, stop } = useSearchStream();
  const [options, setOptions] = useState<Options>(DEFAULT_OPTIONS);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<Hit | null>(null);
  const terms = useMemo(() => queryTerms(query), [query]);
  const busy = state.phase === "searching";
  const close = useCallback(() => setOpen(null), []);

  function run(q: string) {
    setQuery(q);
    setOpen(null);
    void search({ query: q, top_k: options.topK, filters: options.filters, mode: options.mode, session_id: sessionId() });
  }

  return (
    <main className="mx-auto max-w-4xl px-5 pb-20 pt-10">
      <header className="mb-8">
        <div className="flex items-baseline gap-3">
          <h1 className="font-serif text-3xl font-semibold tracking-tight text-ink">BankMind</h1>
          <span className="font-arabic text-xl text-seal">بنك مايند</span>
        </div>
        <p className="mt-1 text-ink-soft">
          Retrouvez l’article exact de la réglementation bancaire tunisienne, que le texte soit en français ou en arabe.
        </p>
      </header>

      <section className="space-y-4">
        <SearchBar busy={busy} onSearch={run} onStop={stop} />
        <FilterBar value={options} onChange={setOptions} disabled={busy} />
      </section>

      <section className="mt-8 space-y-4" aria-live="polite">
        {busy && (
          <div>
            <div className="progress-bar relative h-1 overflow-hidden rounded bg-seal-tint" />
            <p dir="auto" className="mt-2 text-sm text-ink-soft">
              {state.message || "Recherche…"}
              {state.hits.length > 0 && " — sources reçues"}
            </p>
          </div>
        )}
        {state.phase === "aborted" && <p className="text-sm text-muted">Recherche arrêtée.</p>}
        {state.phase === "error" && state.error && (
          <div className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3 text-sm text-danger">
            <strong>Erreur</strong> ({state.error.code}) : {state.error.message}
          </div>
        )}
        <MetricsBar state={state} />
        {state.hits.length > 0 && <ResultList hits={state.hits} terms={terms} onOpen={setOpen} />}
        {state.phase === "done" && state.hits.length === 0 && (
          <p className="text-ink-soft">Aucun passage trouvé. Essayez d’élargir les filtres ou de reformuler la question.</p>
        )}
        {state.phase === "idle" && (
          <div className="rounded-xl border border-dashed border-line px-6 py-8 text-sm text-ink-soft">
            <p className="font-medium text-ink">Ce que contient la base</p>
            <p className="mt-1">
              Circulaires de la Banque Centrale de Tunisie, lois et décrets du recueil « Réglementation bancaire ». Chaque résultat indique le texte, l’article, la page et la date.
            </p>
          </div>
        )}
      </section>

      <SourceDrawer hit={open} terms={terms} onClose={close} />
    </main>
  );
}
