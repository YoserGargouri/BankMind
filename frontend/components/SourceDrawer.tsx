"use client";

import { useEffect, useState } from "react";

import { Highlighted } from "@/components/Highlighted";
import { ApiError, getChunk } from "@/lib/api";
import { formatDate, pdfLink, reference } from "@/lib/text";
import type { Chunk, Hit } from "@/lib/types";

interface Props {
  hit: Hit | null;
  terms: string[];
  onClose: () => void;
}

export function SourceDrawer({ hit, terms, onClose }: Props) {
  const [chunk, setChunk] = useState<Chunk | null>(null);
  const [chunkId, setChunkId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // un nouveau résultat ouvert : on repart de son chunk
  const [prevHit, setPrevHit] = useState<Hit | null>(null);
  if (hit !== prevHit) {
    setPrevHit(hit);
    setChunkId(hit?.chunk_id ?? null);
    setChunk(null);
    setError(null);
  }

  useEffect(() => {
    if (!chunkId) return;
    let alive = true;
    getChunk(chunkId)
      .then((c) => alive && setChunk(c))
      .catch((e: unknown) => alive && setError(e instanceof ApiError ? e.message : "Chargement impossible."));
    return () => {
      alive = false;
    };
  }, [chunkId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  if (!hit) return null;
  const view = chunk ?? null;
  const ar = hit.lang === "ar";
  const link = pdfLink(view?.url ?? hit.url, view?.page ?? hit.page);
  const parts = view ? [view.chunk_id, ...view.siblings] : [];

  async function copy() {
    try {
      await navigator.clipboard.writeText(reference(view ?? hit!));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40" role="dialog" aria-modal="true" aria-label="Texte complet du passage">
      <button type="button" aria-label="Fermer" onClick={onClose} className="absolute inset-0 bg-ink/30" />
      <aside className="absolute inset-y-0 right-0 flex w-full max-w-2xl flex-col bg-card shadow-2xl">
        <header className="border-b border-line px-6 py-4">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <h2 dir="auto" className={`font-serif text-xl font-semibold text-ink ${ar ? "font-arabic" : ""}`}>
                {hit.source}
              </h2>
              <p dir="auto" className={`mt-0.5 text-ink-soft ${ar ? "font-arabic" : ""}`}>
                {view?.article_label ?? hit.article_label}
                {view && view.n_parts > 1 && ` · partie ${view.part + 1}/${view.n_parts}`}
              </p>
            </div>
            <button type="button" onClick={onClose} className="rounded-md px-2 py-1 text-2xl leading-none text-muted hover:bg-paper" aria-label="Fermer">
              ×
            </button>
          </div>
          <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-muted">Date</dt>
              <dd>{formatDate(hit.date) || "—"}</dd>
            </div>
            <div>
              <dt className="text-muted">Page</dt>
              <dd>{view ? (view.page === view.page_end ? view.page : `${view.page}–${view.page_end}`) : hit.page}</dd>
            </div>
            <div>
              <dt className="text-muted">Statut</dt>
              <dd>{hit.status === "abroge" ? "Abrogé" : "En vigueur"}</dd>
            </div>
            <div>
              <dt className="text-muted">Reranker</dt>
              <dd className="tabular-nums">{hit.score_rerank !== null ? `${(hit.score_rerank * 100).toFixed(1)} %` : "—"}</dd>
            </div>
            <div>
              <dt className="text-muted">RRF</dt>
              <dd className="tabular-nums">{hit.score_rrf?.toFixed(4) ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-muted">Dense · BM25</dt>
              <dd className="tabular-nums">
                {hit.score_dense?.toFixed(3) ?? "—"} · {hit.score_bm25?.toFixed(1) ?? "—"}
              </dd>
            </div>
          </dl>
          <div className="mt-3 flex flex-wrap gap-2 text-sm">
            <button type="button" onClick={copy} className="rounded-md border border-line px-3 py-1 hover:border-seal hover:text-seal">
              {copied ? "Référence copiée ✓" : "Copier la référence"}
            </button>
            {link && (
              <a href={link} target="_blank" rel="noreferrer" className="rounded-md border border-line px-3 py-1 hover:border-seal hover:text-seal">
                Ouvrir le PDF, page {view?.page ?? hit.page} ↗
              </a>
            )}
          </div>
        </header>
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {error && <p className="text-danger">{error}</p>}
          {!view && !error && <p className="text-muted">Chargement…</p>}
          {view && (
            <p dir={ar ? "rtl" : "ltr"} lang={view.lang} className={`whitespace-pre-line text-[16px] leading-relaxed text-ink ${ar ? "text-right" : ""}`}>
              <Highlighted text={view.content} terms={terms} />
            </p>
          )}
        </div>
        {parts.length > 1 && (
          <footer className="flex flex-wrap items-center gap-2 border-t border-line px-6 py-3 text-sm">
            <span className="text-muted">Autres parties de l’article :</span>
            {[...parts]
              .sort()
              .map((id) => (
                <button
                  key={id}
                  type="button"
                  disabled={id === view?.chunk_id}
                  onClick={() => {
                    setChunk(null);
                    setChunkId(id);
                  }}
                  className="rounded border border-line px-2 py-0.5 hover:border-seal disabled:border-seal disabled:bg-seal-tint"
                >
                  {id.slice(0, 8)}
                </button>
              ))}
          </footer>
        )}
      </aside>
    </div>
  );
}
