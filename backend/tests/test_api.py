# интеграционные тесты, нужен PostgreSQL

import io
import math
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from sqlalchemy import func, select

from app.db.session import session_scope
from app.models import Document, Posting
from tests.conftest import DATA_DIR, search, upload_json, wait_job

SMALL_CORPUS = [
    {"title": "Поиск документов", "text": "Система ищет документы. Документ находится быстро.",
     "category": "Информатика", "year": 2024, "author": "Иванова"},
    {"title": "Хранение", "text": "Документами управляет архивная система.",
     "category": "Безопасность", "year": 2025},
    {"title": "Отчёт", "text": "Отчёт о продажах за год. Продажи выросли.", "category": "Экономика", "year": 2025},
    {"title": "Индекс", "text": "Индекс ускоряет поиск по документу и по отчёту.", "category": "Информатика",
     "year": 2023},
]


def _docx_bytes(paragraphs, table=None) -> bytes:
    document = DocxDocument()
    for p in paragraphs:
        document.add_paragraph(p)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(text: str) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_htmlbox(pymupdf.Rect(50, 50, 550, 800), f"<p>{text}</p>")
    return pdf.tobytes()


def _scan_pdf_bytes() -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    pixmap = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 50, 50), False)
    pixmap.set_rect(pixmap.irect, (200,))
    page.insert_image(pymupdf.Rect(50, 50, 100, 100), pixmap=pixmap)
    return pdf.tobytes()


def test_t01_health_after_clean_install(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["migration"] == "0001" and body["documents"] == 0
    assert client.get("/api/openapi.json").status_code == 200


def test_t02_t04_import_formats_and_broken_files(client):
    files = [
        ("files", ("заметка.txt", "Ёлочные игрушки и подшипники".encode("cp1251"), "text/plain")),
        ("files", ("таблица.docx", _docx_bytes(["Параграф про редукторы"], [["вал", "шестерня"]]), "application/octet-stream")),
        ("files", ("статья.pdf", _pdf_bytes("Сварка стальных конструкций"), "application/pdf")),
        ("files", ("скан.pdf", _scan_pdf_bytes(), "application/pdf")),
        ("files", ("битый.docx", b"PK\x03\x04broken", "application/octet-stream")),
        ("files", ("картинка.png", b"\x89PNG", "image/png")),
    ]
    results = client.post("/api/documents/import", files=files, data={"category": "Техника"}).json()["results"]
    statuses = {r["file"]: r["status"] for r in results}
    assert statuses == {"заметка.txt": "imported", "таблица.docx": "imported", "статья.pdf": "imported",
                        "скан.pdf": "error", "битый.docx": "error", "картинка.png": "error"}
    scan = next(r for r in results if r["file"] == "скан.pdf")
    assert "текстового слоя" in scan["message"]
    docx_doc = client.get(f"/api/documents/{results[1]['document_id']}").json()
    assert "вал | шестерня" in docx_doc["body"] and docx_doc["title"] == "таблица"
    assert docx_doc["index_status"] == "ready" and docx_doc["category"] == "Техника"
    assert search(client, "валом")["total"] == 1
    assert search(client, "ёлочный")["total"] == 1
    assert search(client, "сварки")["total"] == 1
    listing = client.get("/api/documents", params={"status": "error"}).json()
    assert listing["total"] == 2
    assert all(item["error_message"] for item in listing["items"])


def test_t03_duplicate_is_not_indexed_twice(client):
    first = upload_json(client, SMALL_CORPUS[:1])
    assert first["records"][0]["status"] == "imported"
    again = upload_json(client, [{**SMALL_CORPUS[0], "text": "  Система   ищет документы.\nДокумент находится быстро. "}])
    assert again["records"][0]["status"] == "duplicate"
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 1
    assert search(client, "система")["total"] == 1


def test_t05_lemma_and_surface_modes_differ(client):
    upload_json(client, SMALL_CORPUS)
    lemma = search(client, "документами", mode="lemma")
    surface = search(client, "документами", mode="surface")
    assert lemma["terms"] == [{"term": "документ", "df": 3}]
    assert {r["title"] for r in lemma["results"]} == {"Поиск документов", "Хранение", "Индекс"}
    assert [r["title"] for r in surface["results"]] == ["Хранение"]


def test_t08_user_lemma_changes_index_and_is_reversible(client):
    upload_json(client, [{"title": "Металл", "text": "Детали из стали прочнее.", "category": "Техника"},
                         {"title": "Сталь", "text": "Сталь плавится при высокой температуре.", "category": "Техника"}])
    assert search(client, "сталь")["total"] == 1
    created = client.post("/api/dictionary/overrides", json={"surface_form": "Стали", "lemma": "сталь"})
    assert created.status_code == 201 and created.json()["reindexed_documents"] == 1
    assert created.json()["item"]["surface_form"] == "стали"
    assert search(client, "сталь")["total"] == 2
    assert client.post("/api/dictionary/overrides", json={"surface_form": "стали", "lemma": "x"}).status_code == 409
    assert client.post("/api/dictionary/overrides", json={"surface_form": "две формы", "lemma": "x"}).status_code == 400
    analysis = client.post("/api/morphology/analyze", json={"text": "стали"}).json()
    assert analysis["tokens"][0]["override"] == "сталь"
    assert analysis["dictionary"]["overrides_count"] == 1
    item_id = created.json()["item"]["id"]
    assert client.delete(f"/api/dictionary/overrides/{item_id}").json()["reindexed_documents"] == 1
    assert search(client, "сталь")["total"] == 1


def test_t09_index_matches_manual_counts(client):
    upload_json(client, [{"title": "Тест индекса", "text": "Индекс и индексы. Индексом пользуются.", "category": "К"}])
    entry = client.get("/api/index/terms", params={"q": "индексами", "mode": "lemma"}).json()
    assert entry["term"] == "индекс" and entry["df"] == 1
    assert entry["postings"][0]["tf"] == 4
    assert entry["postings"][0]["positions"] == [1, 3, 5, 6]
    surface = client.get("/api/index/terms", params={"q": "индексы", "mode": "surface"}).json()
    assert surface["df"] == 1 and surface["postings"][0]["positions"] == [5]
    stats = client.get("/api/index/stats").json()
    assert stats["modes"]["lemma"]["total_tokens"] == 7
    assert stats["modes"]["surface"]["terms"] == 7
    assert stats["modes"]["lemma"]["terms"] == 4


def test_t10_and_or_candidates(client):
    upload_json(client, SMALL_CORPUS)
    or_titles = {r["title"] for r in search(client, "отчёт система", operator="or")["results"]}
    and_titles = {r["title"] for r in search(client, "отчёт индекс", operator="and")["results"]}
    assert or_titles == {"Поиск документов", "Хранение", "Отчёт", "Индекс"}
    assert and_titles == {"Индекс"}
    assert search(client, "отчёт неведомоеслово", operator="and")["total"] == 0


def test_t11_t12_api_scores_match_formulas(client):
    upload_json(client, SMALL_CORPUS)
    bm = search(client, "документ система", ranking="bm25")
    lengths = {"Поиск документов": 8, "Хранение": 5, "Отчёт": 8, "Индекс": 9}
    avgdl = sum(lengths.values()) / 4
    idf_doc = math.log(1 + (4 - 3 + 0.5) / 3.5)
    idf_sys = math.log(1 + (4 - 2 + 0.5) / 2.5)

    def part(tf, dl, idf):
        return idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * dl / avgdl))

    expected = {
        "Поиск документов": part(3, 8, idf_doc) + part(1, 8, idf_sys),
        "Хранение": part(1, 5, idf_doc) + part(1, 5, idf_sys),
        "Индекс": part(1, 9, idf_doc),
    }
    assert {r["title"]: pytest.approx(r["score"], rel=1e-9) for r in bm["results"]} == expected
    assert [r["title"] for r in bm["results"]] == sorted(expected, key=lambda t: -expected[t])
    explain = client.post("/api/search/explain", json={"query": "документ система", "document_id": bm["results"][0]["id"]}).json()
    assert explain["score"] == pytest.approx(bm["results"][0]["score"])
    assert explain["avgdl"] == pytest.approx(avgdl)

    tfidf = search(client, "документ", ranking="tfidf")
    with session_scope() as session:
        doc_id = session.scalar(select(Document.id).where(Document.title == "Хранение"))
    detail = client.post("/api/search/explain", json={"query": "документ", "ranking": "tfidf", "document_id": doc_id}).json()
    idf = {t: math.log(5 / (df + 1)) + 1 for t, df in {"хранение": 1, "документ": 3, "управлять": 1, "архивный": 1, "система": 2}.items()}
    norm = math.sqrt(sum(w * w for w in idf.values()))
    assert detail["doc_norm"] == pytest.approx(norm, rel=1e-9)
    assert detail["score"] == pytest.approx(idf["документ"] / norm, rel=1e-9)
    assert next(r for r in tfidf["results"] if r["id"] == doc_id)["score"] == pytest.approx(detail["score"])


def test_t13_facets_through_api(client):
    upload_json(client, SMALL_CORPUS)
    result = search(client, "документ", filters={"category": ["Информатика", "Безопасность"], "year": [2025]})
    assert [r["title"] for r in result["results"]] == ["Хранение"]
    category = {f["value"]: f["count"] for f in result["facets"]["category"]}
    assert category == {"Безопасность": 1, "Информатика": 0}
    year = {f["value"]: (f["count"], f["selected"]) for f in result["facets"]["year"]}
    assert year == {"2025": (1, True), "2024": (1, False), "2023": (1, False)}
    author = {f["value"]: f["count"] for f in result["facets"]["author"]}
    assert author == {"": 1}


def test_t14_pagination_and_sorting(client):
    upload_json(client, [{"title": f"Документ {i:02d}", "text": f"Слово поиск {'поиск ' * i}", "category": "К",
                          "year": 2000 + i} for i in range(1, 26)])
    pages = [search(client, "поиск", page=p, page_size=10) for p in (1, 2, 3)]
    ids = [r["id"] for page in pages for r in page["results"]]
    assert len(ids) == 25 == len(set(ids))
    assert {p["total"] for p in pages} == {25}
    scores = [r["score"] for page in pages for r in page["results"]]
    assert scores == sorted(scores, reverse=True)
    by_date = search(client, "поиск", sort="date", page_size=5)["results"]
    assert [r["year"] for r in by_date] == [2025, 2024, 2023, 2022, 2021]
    by_title = search(client, "поиск", sort="title", page_size=3)["results"]
    assert [r["title"] for r in by_title] == ["Документ 01", "Документ 02", "Документ 03"]


def test_t15_highlights_are_plain_text_ranges(client):
    text = "<script>alert(1)</script> Emoji 😀 перед словом документами и 🚀 после."
    upload_json(client, [{"title": "Безопасный <b>вывод</b>", "text": text, "category": "К"}])
    result = search(client, "документ")["results"][0]
    assert result["snippet"] == text
    assert [result["snippet"][s:e] for s, e in result["highlights"]] == ["документами"]
    assert result["title"] == "Безопасный <b>вывод</b>"


def test_t16_update_and_delete_keep_index_consistent(client):
    upload_json(client, SMALL_CORPUS)
    doc_id = next(r["id"] for r in search(client, "продажи")["results"])
    patched = client.patch(f"/api/documents/{doc_id}", json={"body": "Квартальная выручка компании."})
    assert patched.status_code == 200 and patched.json()["index_status"] == "ready"
    assert search(client, "продажа")["total"] == 0
    assert search(client, "выручки")["total"] == 1
    client.patch(f"/api/documents/{doc_id}", json={"category": "Финансы", "publication_year": None})
    facet = {f["value"]: f["count"] for f in search(client, "выручка")["facets"]["category"]}
    assert facet == {"Финансы": 1}
    assert client.delete(f"/api/documents/{doc_id}").json() == {"deleted": 1}
    assert search(client, "выручка")["total"] == 0
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(Posting).where(Posting.document_id == doc_id)) == 0
    assert client.get(f"/api/documents/{doc_id}").status_code == 404


def test_t17_empty_database_and_no_matches(client):
    empty = search(client, "что угодно", ranking="tfidf")
    assert empty["total"] == 0 and empty["results"] == [] and all(not v for v in empty["facets"].values())
    upload_json(client, SMALL_CORPUS)
    none = search(client, "квазикристалл")
    assert none["total"] == 0 and none["terms"][0]["df"] == 0
    listing = search(client, "", filters={"category": ["Экономика"]})
    assert listing["total"] == 1 and listing["results"][0]["score"] is None
    stats = client.get("/api/index/stats").json()
    assert all(math.isfinite(v["avg_tokens"]) for v in stats["modes"].values())


def test_t19_quality_run_is_isolated_and_exportable(client):
    upload_json(client, SMALL_CORPUS)
    started = client.post("/api/evaluation/runs", json={"kind": "quality"})
    assert started.status_code == 202
    job = wait_job(client, started.json()["job"]["id"])
    assert job["status"] == "completed", job
    run = client.get(f"/api/evaluation/runs/{started.json()['run']['id']}").json()
    summary = {(s["mode"], s["ranking"]): s for s in run["result_json"]["summary"]}
    assert set(summary) == {("surface", "tfidf"), ("surface", "bm25"), ("lemma", "tfidf"), ("lemma", "bm25")}
    queries = len(run["result_json"]["by_query"]) // 4
    assert all(s["queries"] == queries >= 25 for s in summary.values())
    lemma_rows = [r for r in run["result_json"]["by_query"] if r["mode"] == "lemma" and r["ranking"] == "bm25"]
    assert summary[("lemma", "bm25")]["recall_at_10"] == pytest.approx(sum(r["recall_at_10"] for r in lemma_rows) / queries)
    assert search(client, "")["total"] == 4
    export = client.get(f"/api/evaluation/runs/{run['id']}/export")
    assert export.status_code == 200
    import zipfile

    names = set(zipfile.ZipFile(io.BytesIO(export.content)).namelist())
    assert {"evaluation/quality_summary.csv", "evaluation/quality_by_query.csv", "evaluation/ranked_results.json"} <= names
    csv_text = zipfile.ZipFile(io.BytesIO(export.content)).read("evaluation/quality_summary.csv").decode("utf-8")
    assert csv_text.startswith("﻿mode,ranking,queries,precision_at_10")
    assert client.get("/api/history").json() == []


def test_t20_data_and_dictionary_survive_restart(client):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services.morphology import get_morphology

    upload_json(client, [{"title": "Сталь", "text": "Свойства стали.", "category": "К"}])
    client.post("/api/dictionary/overrides", json={"surface_form": "стали", "lemma": "сталь"})
    get_morphology().set_overrides({})
    with TestClient(app) as restarted:
        assert search(restarted, "сталь")["total"] == 1
        assert get_morphology().lemma("стали") == "сталь"


@pytest.mark.parametrize("payload", [
    {"query": "x" * 501},
    {"query": "a", "mode": "stem"},
    {"query": "a", "page_size": 1000},
    {"query": "a", "filters": {"unknown": ["x"]}},
    {"query": "a", "page": 0},
])
def test_t21_invalid_parameters(client, payload):
    response = client.post("/api/search", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"] == "Некорректные параметры запроса"


def test_t21_injection_strings_are_data(client):
    upload_json(client, SMALL_CORPUS)
    hostile = "'; DROP TABLE documents; --"
    assert search(client, hostile)["total"] >= 0
    assert client.get("/api/documents", params={"q": "%' OR 1=1 --"}).json()["total"] == 0
    assert client.get("/api/documents", params={"q": "%"}).json()["total"] == 0
    assert client.get("/api/documents").json()["total"] == 4
    assert client.get("/api/documents/999999").status_code == 404
    assert client.post("/api/search", json={"query": " ".join(["слово"] * 40)}).status_code == 400


def test_demo_corpus_files_are_consistent():
    assert (DATA_DIR / "demo" / "documents.jsonl").is_file()
    assert len(list(Path(DATA_DIR / "demo" / "sample_files" / "corpus").iterdir())) == 40
