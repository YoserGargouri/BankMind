// Contrats D → C : miroir des DTO Pydantic de l'API (app/schemas/).

export type Lang = "fr" | "ar";
export type Status = "en_vigueur" | "abroge";
export type AccessLevel = "public" | "interne";
export type SearchMode = "bm25" | "dense" | "hybrid" | "hybrid_rerank";

export interface SearchFilters {
  lang: Lang | null;
  status: Status | null;
  category: string | null;
  doc_id?: string | null;
  access_levels: AccessLevel[];
}

export interface SearchRequest {
  query: string;
  top_k: number;
  filters: SearchFilters;
  session_id?: string;
  mode: SearchMode;
}

export interface Hit {
  rank: number;
  chunk_id: string;
  doc_id: string;
  source: string;
  title: string;
  category: string;
  article: string;
  article_label: string;
  page: number;
  page_end: number;
  lang: Lang;
  date: string | null;
  status: Status;
  url: string | null;
  parent_id: string;
  content: string;
  score_rrf: number | null;
  score_rerank: number | null;
  score_dense: number | null;
  score_bm25: number | null;
}

export interface Chunk {
  chunk_id: string;
  doc_id: string;
  source: string;
  title: string;
  category: string;
  lang: Lang;
  article: string;
  article_label: string;
  page: number;
  page_end: number;
  part: number;
  n_parts: number;
  parent_id: string;
  date: string | null;
  status: Status;
  access_level: AccessLevel;
  url: string | null;
  header: string;
  content: string;
  siblings: string[];
}

export type StreamEvent =
  | { type: "status"; step: "retrieval" | "rerank"; message: string }
  | { type: "sources"; hits: Hit[]; query_lang: Lang }
  | { type: "done"; total_latency_ms: number; timings_ms: Record<string, number>; search_id: string | null }
  | { type: "error"; code: string; message: string };

export interface HistoryItem {
  search_id: string;
  query: string;
  query_lang: Lang;
  mode: SearchMode;
  latency_ms: number;
  created_at: string;
  results: { rank: number; chunk_id: string; doc_id: string }[];
}
