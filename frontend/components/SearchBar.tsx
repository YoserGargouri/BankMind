"use client";

import { type FormEvent, useState } from "react";

const EXAMPLES = [
  "Quel est le ratio de liquidité minimum ?",
  "تأجيل أقساط القروض للأفراد",
  "article 2 de la loi 2016-48",
  "ما هو تعريف المرابحة؟",
];

interface Props {
  busy: boolean;
  onSearch: (query: string) => void;
  onStop: () => void;
}

export function SearchBar({ busy, onSearch, onStop }: Props) {
  const [query, setQuery] = useState("");
  const valid = query.trim().length >= 3;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (valid && !busy) onSearch(query.trim());
  }

  return (
    <div>
      <form onSubmit={submit} className="flex gap-2" role="search">
        <label htmlFor="q" className="sr-only">
          Question
        </label>
        <input
          id="q"
          dir="auto"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={500}
          placeholder="Posez une question en français ou en arabe…  اطرح سؤالك بالعربية أو بالفرنسية"
          className="min-w-0 flex-1 rounded-lg border border-line bg-card px-4 py-3 text-[17px] shadow-sm placeholder:text-muted focus:border-seal focus:outline-none"
          autoFocus
        />
        {busy ? (
          // clés distinctes : sans elles React réutilise le même <button>, qui devient « submit »
          // pendant le clic sur Stop et relance la recherche
          <button
            key="stop"
            type="button"
            onClick={onStop}
            className="rounded-lg border border-danger px-5 py-3 font-medium text-danger hover:bg-danger hover:text-white"
          >
            Stop
          </button>
        ) : (
          <button
            key="search"
            type="submit"
            disabled={!valid}
            className="rounded-lg bg-seal px-6 py-3 font-medium text-white hover:bg-seal-dark disabled:cursor-not-allowed disabled:opacity-40"
          >
            Rechercher
          </button>
        )}
      </form>
      <div className="mt-3 flex flex-wrap gap-2 text-sm">
        <span className="text-muted">Exemples :</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex}
            type="button"
            dir="auto"
            disabled={busy}
            onClick={() => {
              setQuery(ex);
              onSearch(ex);
            }}
            className="rounded-full border border-line bg-card px-3 py-0.5 text-ink-soft hover:border-seal hover:text-seal disabled:opacity-50"
          >
            {ex}
          </button>
        ))}
      </div>
    </div>
  );
}
