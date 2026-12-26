import { meanScore, type SearchState } from "@/lib/searchState";

const STEP_LABEL: Record<string, string> = {
  embed: "encodage",
  dense: "Qdrant",
  bm25: "BM25",
  fusion: "fusion",
  rerank: "reranker",
};

export function MetricsBar({ state }: { state: SearchState }) {
  if (state.totalLatency === null) return null;
  const mean = meanScore(state.hits);
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-line bg-card px-4 py-2 text-sm text-ink-soft">
      <span>
        <strong className="tabular-nums text-ink">{Math.round(state.totalLatency)} ms</strong> au total
      </span>
      {Object.entries(state.timings).map(([step, ms]) => (
        <span key={step} className="tabular-nums">
          {STEP_LABEL[step] ?? step} {Math.round(ms)} ms
        </span>
      ))}
      {mean !== null && <span className="tabular-nums">score moyen {mean < 1 && mean > 0.05 ? `${(mean * 100).toFixed(0)} %` : mean.toFixed(4)}</span>}
      {state.queryLang && <span>question en {state.queryLang === "ar" ? "arabe" : "français"}</span>}
    </div>
  );
}
