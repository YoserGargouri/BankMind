import type { Hit, Lang, StreamEvent } from "./types";

export type Phase = "idle" | "searching" | "done" | "error" | "aborted";

export interface SearchState {
  phase: Phase;
  step: "retrieval" | "rerank" | null;
  message: string;
  hits: Hit[];
  queryLang: Lang | null;
  timings: Record<string, number>;
  totalLatency: number | null;
  error: { code: string; message: string } | null;
}

export const initialState: SearchState = {
  phase: "idle",
  step: null,
  message: "",
  hits: [],
  queryLang: null,
  timings: {},
  totalLatency: null,
  error: null,
};

export type Action =
  | { kind: "start" }
  | { kind: "event"; event: StreamEvent }
  | { kind: "abort" }
  | { kind: "closed" }
  | { kind: "fail"; message: string };

/** Réducteur pur : l'ordre attendu des événements est status → sources → done. */
export function reduce(state: SearchState, action: Action): SearchState {
  switch (action.kind) {
    case "start":
      return { ...initialState, phase: "searching", step: "retrieval" };
    case "abort":
      return state.phase === "searching" ? { ...state, phase: "aborted", step: null } : state;
    case "closed": // flux fermé avant « done »
      return state.phase === "searching"
        ? { ...state, phase: "error", step: null, error: { code: "stream_closed", message: "La connexion a été interrompue." } }
        : state;
    case "fail":
      return { ...state, phase: "error", step: null, error: { code: "network_error", message: action.message } };
    case "event": {
      const ev = action.event;
      if (state.phase !== "searching") return state; // événement arrivé après Stop
      switch (ev.type) {
        case "status":
          return { ...state, step: ev.step, message: ev.message };
        case "sources":
          return { ...state, hits: ev.hits, queryLang: ev.query_lang };
        case "done":
          return { ...state, phase: "done", step: null, timings: ev.timings_ms, totalLatency: ev.total_latency_ms };
        case "error":
          return { ...state, phase: "error", step: null, error: { code: ev.code, message: ev.message } };
      }
    }
  }
}

export function meanScore(hits: Hit[]): number | null {
  const scores = hits.map((h) => h.score_rerank ?? h.score_rrf).filter((s): s is number => s !== null);
  return scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null;
}
