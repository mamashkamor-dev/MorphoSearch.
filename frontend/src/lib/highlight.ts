export interface Segment {
  text: string;
  marked: boolean;
}

// Делит текст на обычные и подсвеченные куски по позициям, которые прислал сервер.
// Array.from нужен, чтобы позиции совпадали с питоновскими (иначе ломается на эмодзи)
export function splitByRanges(text: string, ranges: [number, number][]): Segment[] {
  const chars = Array.from(text);
  const sorted = [...ranges]
    .filter(([start, end]) => start < end && start >= 0 && end <= chars.length)
    .sort((a, b) => a[0] - b[0]);
  const segments: Segment[] = [];
  let cursor = 0;
  for (const [start, end] of sorted) {
    if (start < cursor) continue; // пересекающиеся диапазоны пропускаем
    if (start > cursor) segments.push({ text: chars.slice(cursor, start).join(""), marked: false });
    segments.push({ text: chars.slice(start, end).join(""), marked: true });
    cursor = end;
  }
  if (cursor < chars.length) segments.push({ text: chars.slice(cursor).join(""), marked: false });
  return segments;
}
