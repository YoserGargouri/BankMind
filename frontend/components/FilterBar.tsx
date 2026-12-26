"use client";

import type { SearchFilters, SearchMode } from "@/lib/types";

export interface Options {
  filters: SearchFilters;
  mode: SearchMode;
  topK: number;
}

interface Props {
  value: Options;
  onChange: (value: Options) => void;
  disabled: boolean;
}

const CATEGORIES: [string, string][] = [
  ["", "Tous les textes"],
  ["circulaire", "Circulaires"],
  ["loi", "Lois"],
  ["decret", "Décrets"],
  ["note", "Notes"],
  ["arrete", "Arrêtés"],
  ["decision", "Décisions"],
];

function Select({
  label,
  value,
  onChange,
  options,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: [string, string][];
  disabled: boolean;
}) {
  return (
    <label className="flex items-center gap-2">
      <span className="text-muted">{label}</span>
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        className="rounded-md border border-line bg-card px-2 py-1 text-ink focus:border-seal focus:outline-none"
      >
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}

export function FilterBar({ value, onChange, disabled }: Props) {
  const f = value.filters;
  const set = (patch: Partial<SearchFilters>) => onChange({ ...value, filters: { ...f, ...patch } });

  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
      <Select
        label="Langue des textes"
        value={f.lang ?? ""}
        disabled={disabled}
        onChange={(v) => set({ lang: v === "fr" || v === "ar" ? v : null })}
        options={[
          ["", "FR + AR"],
          ["fr", "Français"],
          ["ar", "العربية"],
        ]}
      />
      <Select
        label="Statut"
        value={f.status ?? ""}
        disabled={disabled}
        onChange={(v) => set({ status: v === "en_vigueur" || v === "abroge" ? v : null })}
        options={[
          ["en_vigueur", "En vigueur"],
          ["abroge", "Abrogés"],
          ["", "Tous"],
        ]}
      />
      <Select label="Type" value={f.category ?? ""} disabled={disabled} onChange={(v) => set({ category: v || null })} options={CATEGORIES} />
      <Select
        label="Moteur"
        value={value.mode}
        disabled={disabled}
        onChange={(v) => onChange({ ...value, mode: v as SearchMode })}
        options={[
          ["hybrid_rerank", "Hybride + reranker"],
          ["hybrid", "Hybride (RRF)"],
          ["dense", "Dense (bge-m3)"],
          ["bm25", "BM25"],
        ]}
      />
    </div>
  );
}
