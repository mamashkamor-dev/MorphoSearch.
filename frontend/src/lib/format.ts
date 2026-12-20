const dateTime = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "short" });
const integer = new Intl.NumberFormat("ru-RU");

export const MODE_LABEL = { lemma: "С морфологией", surface: "По словоформам" } as const;
export const RANKING_LABEL = { bm25: "BM25", tfidf: "TF-IDF" } as const;
export const OPERATOR_LABEL = { or: "Любое слово", and: "Все слова" } as const;
export const STATUS_LABEL = { pending: "Ожидает", indexing: "Индексируется", ready: "Готов", error: "Ошибка" } as const;
export const FACET_LABEL = { category: "Категория", file_type: "Тип документа", year: "Год", author: "Автор" } as const;
export const NOT_SET = "Не указан";

export function formatDate(value: string | null | undefined): string {
  return value ? dateTime.format(new Date(value)) : "—";
}

export function formatInt(value: number): string {
  return integer.format(value);
}

export function formatNumber(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return value.toFixed(digits);
}

export function formatMs(value: number): string {
  return value >= 100 ? `${Math.round(value)} мс` : `${value.toFixed(1)} мс`;
}

export function facetValueLabel(field: string, value: string): string {
  if (!value) return NOT_SET;
  return field === "file_type" ? value.toUpperCase() : value;
}

export function plural(n: number, one: string, few: string, many: string): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}
