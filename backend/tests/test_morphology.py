# нормализация и диагностика словаря

import pymorphy3
import pytest

from app.services.morphology import Morphology, fold, is_single_term, tokenize


@pytest.fixture(scope="module")
def morph():
    return Morphology()


@pytest.mark.parametrize("word, lemma", [
    ("документ", "документ"), ("документы", "документ"), ("документов", "документ"), ("документами", "документ"),
    ("системами", "система"), ("обучения", "обучение"),
])
def test_wordforms_share_lemma(morph, word, lemma):
    assert morph.query_terms(word, "lemma") == [lemma]


def test_surface_mode_keeps_word_form(morph):
    assert morph.query_terms("Документами", "surface") == ["документами"]


def test_yo_folding_is_symmetric(morph):
    assert morph.query_terms("ёлка", "surface") == morph.query_terms("елка", "surface") == ["елка"]
    assert morph.query_terms("Ёлка", "lemma") == morph.query_terms("елки", "lemma") == ["елка"]


def test_latin_numbers_and_hyphens(morph):
    tokens = tokenize("Python и SQL-инъекция, версия 3.12, x86_64 — интернет-магазина")
    assert [t.norm for t in tokens] == ["python", "и", "sql-инъекция", "версия", "3", "12", "x86", "64",
                                        "интернет-магазина"]
    assert morph.query_terms("SQL", "lemma") == ["sql"]
    assert morph.query_terms("интернет-магазина", "lemma") == ["интернет-магазин"]


def test_offsets_and_positions():
    text = "Он сказал: «Поиск»!"
    tokens = tokenize(text, first_position=5)
    assert [(t.text, t.position) for t in tokens] == [("Он", 5), ("сказал", 6), ("Поиск", 7)]
    assert all(text[t.start:t.end] == t.text for t in tokens)


def test_empty_and_punctuation_only(morph):
    assert tokenize("") == []
    assert morph.query_terms(" ,.!? — ", "lemma") == []


def test_homonym_diagnostics_follow_library(morph):
    library = pymorphy3.MorphAnalyzer()
    for word in ("стали", "замок"):
        analysis = morph.analyze(word)[0]
        expected = library.parse(word)
        assert analysis["lemma"] == fold(expected[0].normal_form)
        assert [p["normal_form"] for p in analysis["parses"]] == [p.normal_form for p in expected]
        assert len(analysis["parses"]) > 1


def test_unknown_word_is_predicted_not_dropped(morph):
    analysis = morph.analyze("кубернетесом")[0]
    assert analysis["known"] is False
    assert analysis["lemma"]
    assert analysis["parses"][0]["method"] == "predicted"
    assert morph.query_terms("кубернетесом", "lemma") == [analysis["lemma"]]


def test_override_replaces_lemma_and_clears_cache(morph):
    assert morph.lemma("стали") == "стать"
    morph.set_overrides({"стали": "сталь"})
    assert morph.lemma("стали") == "сталь"
    morph.set_overrides({})
    assert morph.lemma("стали") == "стать"


def test_single_term_validation():
    assert is_single_term("сталь")
    assert is_single_term("интернет-магазин")
    assert not is_single_term("две формы")
    assert not is_single_term("слово!")
