# Фильтры (фасеты) по категории, типу файла, году и автору.
# Внутри одного фасета значения объединяются через ИЛИ, разные фасеты — через И.
# Счётчики считаем без учёта фильтра по самому фасету, иначе после выбора одной категории
# остальные показывали бы 0. Пустая строка — значение «Не указан».

from collections import Counter
from dataclasses import dataclass

FACET_FIELDS = ("category", "file_type", "year", "author")
AUTHOR_LIMIT = 12


@dataclass(frozen=True, slots=True)
class DocMeta:
    id: int
    title: str
    category: str
    file_type: str
    year: int | None
    author: str | None
    updated_at: object

    def facet_value(self, field: str) -> str:
        value = getattr(self, field)
        return "" if value is None else str(value)


Filters = dict[str, set[str]]


def normalize_filters(raw: dict[str, list] | None) -> Filters:
    result: Filters = {}
    for field, values in (raw or {}).items():
        if field in FACET_FIELDS and values:
            result[field] = {"" if v is None else str(v) for v in values}
    return result


def matches(meta: DocMeta, filters: Filters, skip: str | None = None) -> bool:
    return all(meta.facet_value(field) in values for field, values in filters.items() if field != skip)


def _sort_key(field: str):
    # «Не указан» всегда в конце; годы — по убыванию
    if field == "year":
        return lambda item: (item[0] == "", -int(item[0]) if item[0] else 0)
    return lambda item: (item[0] == "", -item[1], item[0])


def compute_facets(candidates: list[DocMeta], filters: Filters) -> dict[str, list[dict]]:
    facets = {}
    for field in FACET_FIELDS:
        counts = Counter(m.facet_value(field) for m in candidates if matches(m, filters, skip=field))
        selected = filters.get(field, set())
        for value in selected:
            counts.setdefault(value, 0)
        items = sorted(counts.items(), key=_sort_key(field))
        if field == "author" and len(items) > AUTHOR_LIMIT:
            head = items[:AUTHOR_LIMIT]
            head += [i for i in items[AUTHOR_LIMIT:] if i[0] in selected]  # выбранных не обрезаем
            items = head
        facets[field] = [{"value": v, "count": c, "selected": v in selected} for v, c in items]
    return facets
