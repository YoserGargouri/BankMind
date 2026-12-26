"use client";

import { Highlighted } from "@/components/Highlighted";
import { excerpt, formatDate } from "@/lib/text";
import type { Hit } from "@/lib/types";

const CATEGORY_LABEL: Record<string, string> = {
  circulaire: "Circulaire",
  loi: "Loi",
  decret: "Décret",
  note: "Note",
  arrete: "Arrêté",
  decision: "Décision",
  politique_interne: "Interne",
};

function Badge({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "neutral" | "seal" | "amber" }) {
  const tones = {
    neutral: "bg-paper text-ink-soft border-line",
    seal: "bg-seal-tint text-seal-dark border-seal-tint",
    amber: "bg-amber-tint text-amber border-amber-tint",
  };
  return <span className={`rounded border px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${tones[tone]}`}>{children}</span>;
}

function Score({ hit }: { hit: Hit }) {
  if (hit.score_rerank !== null) {
    const pct = Math.round(hit.score_rerank * 100);
    return (
      <div className="w-24 shrink-0 text-right" title="Score du reranker (pertinence estimée)">
        <div className="text-sm font-semibold tabular-nums text-seal-dark">{pct} %</div>
        <div className="mt-1 h-1.5 overflow-hidden rounded bg-line">
          <div className="h-full bg-seal" style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  }
  return (
    <div className="w-24 shrink-0 text-right text-xs tabular-nums text-muted" title="Score de fusion RRF">
      RRF {hit.score_rrf?.toFixed(4)}
    </div>
  );
}

interface Props {
  hits: Hit[];
  terms: string[];
  onOpen: (hit: Hit) => void;
}

export function ResultList({ hits, terms, onOpen }: Props) {
  return (
    <ol className="space-y-3">
      {hits.map((hit) => {
        const ar = hit.lang === "ar";
        return (
          <li key={hit.chunk_id}>
            <button
              type="button"
              onClick={() => onOpen(hit)}
              className="group w-full rounded-xl border border-line bg-card p-4 text-left shadow-sm transition hover:border-seal hover:shadow"
            >
              <div className="flex items-start gap-4">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink text-sm font-semibold text-white">
                  {hit.rank}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span dir="auto" className={`font-semibold text-ink group-hover:text-seal-dark ${ar ? "font-arabic" : ""}`}>
                      {hit.source}
                    </span>
                    <span dir="auto" className={`text-ink-soft ${ar ? "font-arabic" : ""}`}>
                      · {hit.article_label}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    <Badge tone={ar ? "amber" : "seal"}>{ar ? "AR" : "FR"}</Badge>
                    <Badge>{CATEGORY_LABEL[hit.category] ?? hit.category}</Badge>
                    {hit.status === "abroge" && <Badge tone="amber">Abrogé</Badge>}
                    {hit.date && <span>{formatDate(hit.date)}</span>}
                    <span>· p. {hit.page === hit.page_end ? hit.page : `${hit.page}–${hit.page_end}`}</span>
                  </div>
                  <p dir={ar ? "rtl" : "ltr"} lang={hit.lang} className={`mt-2 text-[15px] leading-relaxed text-ink-soft ${ar ? "text-right" : ""}`}>
                    <Highlighted text={excerpt(hit.content)} terms={terms} />
                  </p>
                </div>
                <Score hit={hit} />
              </div>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
