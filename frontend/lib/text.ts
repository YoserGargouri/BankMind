// Fonctions pures d'affichage (testées dans tests/text.test.ts).

const ARABIC = /[\u0600-\u06FF]/g;
const DIACRITICS = /[\u064B-\u065F\u0670\u0640]/g;

/** Même idée que search_normalize côté serveur, pour surligner les mots de la question. */
export function normalizeForMatch(text: string): string {
  return text
    .normalize("NFKC")
    .replace(DIACRITICS, "")
    .replace(/[آأإٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه")
    .replace(/[’‘`]/g, "'")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, ""); // accents latins
}

export function detectLang(text: string): "fr" | "ar" {
  const arabic = (text.match(ARABIC) ?? []).length;
  const latin = (text.match(/[A-Za-zÀ-ÿ]/g) ?? []).length;
  return arabic + latin > 0 && arabic / (arabic + latin) > 0.5 ? "ar" : "fr";
}

const STOP = new Set(
  "les des une est que qui dans pour par sur aux du de la le et en au ou ce cette quel quelle quels quelles comment ما هي هو في من على إلى عن مع التي الذي هل".split(
    " ",
  ),
);

export function queryTerms(query: string): string[] {
  const words = normalizeForMatch(query).match(/[\p{L}\p{N}]+/gu) ?? [];
  const terms = words.filter((w) => w.length >= 3 && !STOP.has(w));
  return [...new Set(terms)].sort((a, b) => b.length - a.length);
}

export interface Segment {
  text: string;
  mark: boolean;
}

/** Découpe ``text`` en segments, ``mark`` = contient un mot de la question (préfixe, insensible aux accents). */
export function highlight(text: string, terms: string[]): Segment[] {
  if (!terms.length) return [{ text, mark: false }];
  const segments: Segment[] = [];
  for (const token of text.split(/([\p{L}\p{N}]+)/u)) {
    if (!token) continue;
    const norm = normalizeForMatch(token);
    // racine commune : « liquidité » surligne « liquidités », « القروض » surligne « قروض »
    const mark = /[\p{L}\p{N}]/u.test(token) && terms.some((t) => norm.includes(t) || (norm.length >= 4 && t.includes(norm)));
    const last = segments[segments.length - 1];
    if (last && last.mark === mark) last.text += token;
    else segments.push({ text: token, mark });
  }
  return segments;
}

export function excerpt(text: string, max = 420): string {
  const flat = text.replace(/\s+/g, " ").trim();
  return flat.length <= max ? flat : `${flat.slice(0, max).replace(/\s\S*$/, "")}…`;
}

export function formatDate(iso: string | null, lang: "fr" | "ar" = "fr"): string {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00Z`);
  return d.toLocaleDateString(lang === "ar" ? "ar-TN" : "fr-FR", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

export function reference(hit: { source: string; article_label: string; page: number; date: string | null }): string {
  const date = hit.date ? `, ${hit.date}` : "";
  return `${hit.source}, ${hit.article_label} (p. ${hit.page}${date})`;
}

export function pdfLink(url: string | null, page: number): string | null {
  return url ? `${url}#page=${page}` : null;
}
