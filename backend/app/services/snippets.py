# Сниппет — кусок текста с найденными словами для выдачи, и позиции слов для подсветки.

from dataclasses import dataclass

from app.services.morphology import Morphology, tokenize

SNIPPET_TARGET = 220
SNIPPET_MIN = 160
LEAD_CONTEXT = 60


@dataclass(frozen=True, slots=True)
class Snippet:
    text: str
    highlights: list[tuple[int, int]]
    cut_start: bool
    cut_end: bool


def highlight_ranges(text: str, terms: set[str], mode: str, morph: Morphology) -> list[tuple[int, int]]:
    if not terms:
        return []
    return [(t.start, t.end) for t in tokenize(text) if morph.term(t, mode) in terms]


def _word_start(text: str, index: int) -> int:
    if index <= 0:
        return 0
    while index < len(text) and not text[index - 1].isspace():
        index += 1
    return index if index < len(text) else 0


def _word_end(text: str, index: int) -> int:
    if index >= len(text):
        return len(text)
    while index > 0 and not text[index].isspace():
        index -= 1
    return index


def _window(text: str, anchor: int, ranges: list[tuple[int, int]]) -> tuple[int, int]:
    # оставляем немного текста перед найденным словом и не режем слова пополам
    start = _word_start(text, max(0, anchor - LEAD_CONTEXT))
    if start > anchor:
        start = _word_start(text, max(0, anchor - LEAD_CONTEXT - 40))
        if start > anchor:
            start = anchor
    end = _word_end(text, min(len(text), start + SNIPPET_TARGET))
    if end - start < SNIPPET_MIN:
        end = min(len(text), start + SNIPPET_TARGET)
    for r_start, r_end in ranges:
        if r_start < end < r_end:
            end = r_start if r_start - start >= SNIPPET_MIN // 2 else r_end
    return start, end


def make_snippet(text: str, ranges: list[tuple[int, int]]) -> Snippet:
    if not text:
        return Snippet("", [], False, False)
    if not ranges:
        start, end = 0, _word_end(text, min(len(text), SNIPPET_TARGET))
        if end < SNIPPET_MIN:
            end = min(len(text), SNIPPET_TARGET)
        return Snippet(text[start:end].strip(), [], False, end < len(text))
    # выбираем кусок, в который попало больше всего найденных слов
    best: tuple[int, int, int] | None = None
    for anchor, _ in ranges:
        start, end = _window(text, anchor, ranges)
        inside = sum(1 for s, e in ranges if s >= start and e <= end)
        if best is None or inside > best[0]:
            best = (inside, start, end)
    _, start, end = best
    chunk = text[start:end]
    lead = len(chunk) - len(chunk.lstrip())
    chunk = chunk.strip()
    shifted = [(s - start - lead, e - start - lead) for s, e in ranges if s >= start and e <= end]
    return Snippet(chunk, shifted, start > 0, end < len(text))
