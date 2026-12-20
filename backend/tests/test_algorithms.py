# формулы ранжирования, фасеты, сниппеты, метрики — без БД

import math

import pytest

from app.services import facets
from app.services.evaluation import ndcg_at_k, precision_at_k, recall_at_k, reciprocal_rank
from app.services.morphology import Morphology
from app.services.ranking import CorpusStats, bm25, bm25_idf, tfidf_cosine, tfidf_idf
from app.services.snippets import highlight_ranges, make_snippet


def test_bm25_matches_hand_calculation():
    stats = CorpusStats(documents=4, avgdl=10.0)
    df = {"поиск": 1, "индекс": 3}
    result = bm25(["поиск", "индекс", "поиск"], {"поиск": 2, "индекс": 1}, 12, stats, df)
    idf_search = math.log(1 + (4 - 1 + 0.5) / (1 + 0.5))
    idf_index = math.log(1 + (4 - 3 + 0.5) / (3 + 0.5))
    norm = 1.2 * (1 - 0.75 + 0.75 * 12 / 10)
    expected = idf_search * 2 * 2.2 / (2 + norm) + idf_index * 1 * 2.2 / (1 + norm)
    assert result.score == pytest.approx(expected, rel=1e-12)
    assert [p.term for p in result.terms] == ["поиск", "индекс"]
    assert sum(p.contribution for p in result.terms) == pytest.approx(result.score)


def test_bm25_empty_corpus_has_no_division_by_zero():
    result = bm25(["слово"], {}, 0, CorpusStats(0, 0.0), {})
    assert result.score == 0.0
    assert bm25_idf(0, 0) == pytest.approx(math.log(2))


def test_tfidf_cosine_uses_full_document_norm():
    stats = CorpusStats(documents=3, avgdl=5.0)
    df = {"a": 1, "b": 2, "c": 3}
    doc_tf = {"a": 3, "b": 1, "c": 2}
    weights = {t: (1 + math.log(tf)) * (math.log(4 / (df[t] + 1)) + 1) for t, tf in doc_tf.items()}
    doc_norm = math.sqrt(sum(w * w for w in weights.values()))
    q_weights = {"a": math.log(4 / 2) + 1, "b": math.log(4 / 3) + 1}
    q_norm = math.sqrt(sum(w * w for w in q_weights.values()))
    expected = (weights["a"] * q_weights["a"] + weights["b"] * q_weights["b"]) / (doc_norm * q_norm)
    result = tfidf_cosine(["a", "b"], {"a": 3, "b": 1}, 6, doc_norm, stats, df)
    assert result.score == pytest.approx(expected, rel=1e-12)
    assert result.query_norm == pytest.approx(q_norm)
    assert tfidf_idf(3, 3) == pytest.approx(math.log(4 / 4) + 1)


def test_tfidf_zero_norm_returns_zero():
    assert tfidf_cosine(["a"], {"a": 1}, 1, 0.0, CorpusStats(1, 1.0), {"a": 1}).score == 0.0


def _meta(i, category, file_type, year, author=None):
    return facets.DocMeta(i, f"doc{i}", category, file_type, year, author, None)


def test_disjunctive_facet_counts():
    docs = [
        _meta(1, "Информатика", "pdf", 2024), _meta(2, "Информатика", "docx", 2025),
        _meta(3, "Безопасность", "pdf", 2025), _meta(4, "Экономика", "pdf", 2023),
        _meta(5, "Безопасность", "txt", None),
    ]
    filters = facets.normalize_filters({"category": ["Информатика", "Безопасность"], "file_type": ["pdf"]})
    selected = [d.id for d in docs if facets.matches(d, filters)]
    assert selected == [1, 3]
    result = facets.compute_facets(docs, filters)
    category = {v["value"]: v["count"] for v in result["category"]}
    assert category == {"Информатика": 1, "Безопасность": 1, "Экономика": 1}
    file_type = {v["value"]: v["count"] for v in result["file_type"]}
    assert file_type == {"pdf": 2, "docx": 1, "txt": 1}
    year = {v["value"]: v["count"] for v in result["year"]}
    assert year == {"2024": 1, "2025": 1}
    assert [v["value"] for v in result["year"]] == ["2025", "2024"]


def test_selected_value_with_zero_count_stays_visible():
    docs = [_meta(1, "A", "pdf", 2024)]
    result = facets.compute_facets(docs, facets.normalize_filters({"file_type": ["docx"], "category": ["B"]}))
    assert {"value": "B", "count": 0, "selected": True} in result["category"]


def test_missing_value_is_empty_string_bucket():
    docs = [_meta(1, "A", "pdf", None), _meta(2, "A", "pdf", 2020)]
    assert facets.matches(docs[0], facets.normalize_filters({"year": [""]}))
    assert not facets.matches(docs[1], facets.normalize_filters({"year": [None]}))


@pytest.fixture(scope="module")
def morph():
    return Morphology()


def test_highlights_mark_real_word_forms(morph):
    text = "Работа с документами: каждый документ хранится отдельно."
    ranges = highlight_ranges(text, {"документ"}, "lemma", morph)
    assert [text[s:e] for s, e in ranges] == ["документами", "документ"]
    assert highlight_ranges(text, {"документ"}, "surface", morph) == [(text.index("документ "), text.index("документ ") + 8)]


def test_snippet_offsets_are_code_points_and_text_is_not_html(morph):
    text = "<b>Тег</b> 😀 " + "слово " * 60 + "искомый документ 🚀 и ещё " + "текст " * 60
    ranges = highlight_ranges(text, {"документ"}, "lemma", morph)
    snippet = make_snippet(text, ranges)
    assert 140 <= len(snippet.text) <= 260
    assert [snippet.text[s:e] for s, e in snippet.highlights] == ["документ"]
    assert snippet.cut_start and snippet.cut_end
    head = make_snippet(text, highlight_ranges(text, {"тег"}, "lemma", morph))
    assert head.text.startswith("<b>Тег</b> 😀")
    assert [head.text[s:e] for s, e in head.highlights] == ["Тег"]


def test_snippet_without_matches_shows_document_start():
    text = "Первое предложение. " * 30
    snippet = make_snippet(text, [])
    assert snippet.text.startswith("Первое") and snippet.highlights == []
    assert not snippet.text.endswith("предло")


def test_metrics_on_known_example():
    grades = {"d1": 3, "d2": 2, "d3": 1, "d4": 2}
    ranked = ["d3", "d1", "x", "d2"]
    assert precision_at_k(ranked, grades) == pytest.approx(2 / 10)
    assert recall_at_k(ranked, grades) == pytest.approx(2 / 3)
    assert reciprocal_rank(ranked, grades) == pytest.approx(1 / 2)
    dcg = (2 ** 1 - 1) / math.log2(2) + (2 ** 3 - 1) / math.log2(3) + (2 ** 2 - 1) / math.log2(5)
    idcg = (2 ** 3 - 1) / math.log2(2) + (2 ** 2 - 1) / math.log2(3) + (2 ** 2 - 1) / math.log2(4) + 1 / math.log2(5)
    assert ndcg_at_k(ranked, grades) == pytest.approx(dcg / idcg)


def test_metrics_with_empty_results_and_no_relevant():
    assert precision_at_k([], {"d1": 3}) == 0
    assert recall_at_k([], {"d1": 3}) == 0
    assert reciprocal_rank([], {"d1": 3}) == 0
    assert ndcg_at_k(["d1"], {}) == 0
    assert recall_at_k(["d1"], {"d1": 1}) == 0
