import { describe, expect, it } from "vitest";

import { initialState, meanScore, reduce, type SearchState } from "@/lib/searchState";
import { detectLang, excerpt, highlight, normalizeForMatch, pdfLink, queryTerms, reference } from "@/lib/text";
import type { Hit } from "@/lib/types";

const hit = (over: Partial<Hit> = {}): Hit => ({
  rank: 1,
  chunk_id: "c1",
  doc_id: "bct-circ-2014-14-fr",
  source: "Circulaire BCT n° 2014-14",
  title: "Ratio de liquidité",
  category: "circulaire",
  article: "1",
  article_label: "Article 1",
  page: 2,
  page_end: 2,
  lang: "fr",
  date: "2014-11-10",
  status: "en_vigueur",
  url: "https://www.bct.gov.tn/x.pdf",
  parent_id: "p",
  content: "Les banques doivent respecter un ratio de liquidité.",
  score_rrf: 0.03,
  score_rerank: 0.9,
  score_dense: 0.7,
  score_bm25: 12,
  ...over,
});

describe("texte", () => {
  it("normalise comme le serveur", () => {
    expect(normalizeForMatch("الْقُرُوضِ")).toBe("القروض");
    expect(normalizeForMatch("إدارة")).toBe("اداره");
    expect(normalizeForMatch("Liquidité")).toBe("liquidite");
  });

  it("détecte la langue", () => {
    expect(detectLang("ما هي نسبة السيولة؟")).toBe("ar");
    expect(detectLang("ratio de liquidité")).toBe("fr");
  });

  it("extrait les termes utiles de la question", () => {
    expect(queryTerms("Quel est le ratio de liquidité ?")).toEqual(["liquidite", "ratio"]);
    expect(queryTerms("ما هي القروض")).toEqual(["القروض"]);
  });

  it("surligne sans tenir compte des accents ni des diacritiques", () => {
    const segs = highlight("Le ratio de liquidités minimal", ["liquidite", "ratio"]);
    expect(segs.filter((s) => s.mark).map((s) => s.text)).toEqual(["ratio", "liquidités"]);
    expect(highlight("texte", [])).toEqual([{ text: "texte", mark: false }]);
    const ar = highlight("تأجيل سداد القروض", queryTerms("قروض"));
    expect(ar.some((s) => s.mark && s.text === "القروض")).toBe(true);
  });

  it("coupe les extraits et construit les références", () => {
    expect(excerpt("a ".repeat(400), 20).endsWith("…")).toBe(true);
    expect(excerpt("court")).toBe("court");
    expect(reference(hit())).toBe("Circulaire BCT n° 2014-14, Article 1 (p. 2, 2014-11-10)");
    expect(pdfLink("https://x/a.pdf", 3)).toBe("https://x/a.pdf#page=3");
    expect(pdfLink(null, 3)).toBeNull();
  });
});

describe("réducteur du flux SSE", () => {
  const start = reduce(initialState, { kind: "start" });

  it("suit l'ordre status → sources → done", () => {
    let s: SearchState = start;
    s = reduce(s, { kind: "event", event: { type: "status", step: "rerank", message: "Reranking…" } });
    expect(s.step).toBe("rerank");
    s = reduce(s, { kind: "event", event: { type: "sources", hits: [hit()], query_lang: "fr" } });
    expect(s.hits).toHaveLength(1);
    s = reduce(s, { kind: "event", event: { type: "done", total_latency_ms: 840, timings_ms: { embed: 10 }, search_id: null } });
    expect(s.phase).toBe("done");
    expect(s.totalLatency).toBe(840);
  });

  it("ignore les événements après Stop et gère les erreurs", () => {
    const aborted = reduce(start, { kind: "abort" });
    expect(aborted.phase).toBe("aborted");
    expect(reduce(aborted, { kind: "event", event: { type: "sources", hits: [hit()], query_lang: "fr" } }).hits).toHaveLength(0);
    const err = reduce(start, { kind: "event", event: { type: "error", code: "qdrant_unavailable", message: "x" } });
    expect(err.error?.code).toBe("qdrant_unavailable");
    expect(reduce(start, { kind: "closed" }).error?.code).toBe("stream_closed");
    expect(reduce({ ...start, phase: "done" }, { kind: "closed" }).phase).toBe("done");
    expect(reduce(start, { kind: "fail", message: "réseau" }).phase).toBe("error");
    expect(reduce(initialState, { kind: "abort" })).toBe(initialState);
  });

  it("calcule le score moyen", () => {
    expect(meanScore([hit({ score_rerank: 0.8 }), hit({ score_rerank: 0.6 })])).toBeCloseTo(0.7);
    expect(meanScore([hit({ score_rerank: null, score_rrf: 0.02 })])).toBeCloseTo(0.02);
    expect(meanScore([])).toBeNull();
  });
});
