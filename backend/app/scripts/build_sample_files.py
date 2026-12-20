"""Генерирует DOCX/PDF для демо-корпуса и примеры для ручного импорта.

Тексты берутся из data/demo/documents.jsonl (поле body), файлы потом импортируются обычным путём.
Запуск: python -m app.scripts.build_sample_files [data_dir]
"""

import html
import json
import sys
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument

PAGE = pymupdf.Rect(56, 56, 539, 786)
CSS = "* {font-family: sans-serif; font-size: 11pt; line-height: 1.35;} h1 {font-size: 15pt;} td, th {border: 1px solid #999; padding: 3px;}"


def _paragraphs(body: str) -> tuple[list[str], list[list[str]]]:
    text, table = [], []
    for line in body.split("\n"):
        (table if " | " in line else text).append(line.split(" | ") if " | " in line else line)
    return text, table


def write_docx(path: Path, title: str, body: str, heading: bool = True) -> None:
    document = DocxDocument()
    document.core_properties.title = title
    if heading:
        document.add_heading(title, level=1)
    text, table = _paragraphs(body)
    for paragraph in text:
        document.add_paragraph(paragraph)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        grid.style = "Table Grid"
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                grid.cell(r, c).text = cell
    document.save(path)


def write_pdf(path: Path, title: str, body: str, heading: bool = True) -> None:
    text, table = _paragraphs(body)
    parts = ([f"<h1>{html.escape(title)}</h1>"] if heading else []) + [f"<p>{html.escape(p)}</p>" for p in text]
    if table:
        rows = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>" for row in table)
        parts.append(f"<table>{rows}</table>")
    pdf = pymupdf.open()
    pdf.set_metadata({"title": title, "producer": "MorphoSearch sample builder"})
    remaining = "".join(parts)
    page = pdf.new_page(width=595, height=842)
    spare, _ = page.insert_htmlbox(PAGE, remaining, css=CSS)
    if spare < 0:
        raise RuntimeError(f"Текст не поместился на страницу: {path.name}")
    pdf.save(path, garbage=4, deflate=True)


def write_scanned_pdf(path: Path) -> None:
    # PDF только с картинкой (как скан) — для проверки, что импорт выдаёт ошибку
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    pixmap = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 400, 120), False)
    pixmap.set_rect(pixmap.irect, (235,))
    pixmap.set_rect(pymupdf.IRect(20, 40, 380, 50), (40,))
    pixmap.set_rect(pymupdf.IRect(20, 70, 300, 80), (40,))
    page.insert_image(pymupdf.Rect(56, 56, 456, 176), pixmap=pixmap)
    pdf.save(path)


IMPORT_SAMPLES = {
    "Морфология в поисковых системах.txt": (
        "Морфология в поисковых системах",
        "Пользователь редко вводит слово в той же форме, в которой оно встречается в документе. "
        "Запрос «поиск документов» должен находить тексты, где написано «найденные документы», "
        "«документом» или «документа». Поисковые системы для русского языка поэтому приводят слова "
        "к леммам при индексации и при обработке запроса.\n"
        "Словарная лемматизация точнее стемминга, но требует большого словаря словоформ. "
        "Для неизвестных слов анализатор предсказывает разбор по окончанию, а пользовательский "
        "словарь позволяет исправить ошибки для специальных терминов.",
    ),
    "Инвертированный индекс.docx": (
        "Инвертированный индекс",
        "Инвертированный индекс сопоставляет каждому терму список документов, в которых он встречается. "
        "Для каждого документа хранится частота терма и позиции вхождений.\n"
        "При поиске система читает списки только для термов запроса и объединяет или пересекает их. "
        "Статистика индекса используется формулами ранжирования.\n"
        "Терм | Документы | Частота\n"
        "индекс | 1, 4, 7 | 5\n"
        "поиск | 2, 4 | 3",
    ),
    "Фасетная навигация.pdf": (
        "Фасетная навигация в каталогах",
        "Фасетная навигация позволяет сужать результаты поиска по нескольким независимым признакам: "
        "категории, году, автору, типу документа. Внутри одного фасета выбранные значения объединяются "
        "логическим ИЛИ, а разные фасеты — логическим И.\n"
        "Счётчики рядом со значениями показывают, сколько документов останется после выбора. "
        "Чтобы пользователь видел альтернативы, счётчик значения рассчитывают с учётом всех фильтров, "
        "кроме фильтра этого же фасета.",
    ),
}

STRUCTURED_RECORDS = [
    {"title": "Стоп-слова в полнотекстовом поиске", "category": "Информационный поиск", "year": 2024,
     "author": "Учебная группа", "text": "Стоп-словами называют частые служебные слова: предлоги, союзы, частицы. "
     "Их удаление уменьшает индекс, но мешает поиску фраз и запросам, где служебные слова важны."},
    {"title": "Опечатки в поисковых запросах", "category": "Информационный поиск", "year": 2025,
     "author": "", "text": "Исправление опечаток сравнивает слово запроса со словарём индекса по редакционному "
     "расстоянию и предлагает наиболее частый близкий терм."},
    {"title": "Запись без текста", "category": "Информационный поиск", "year": 2025, "author": "", "text": ""},
]


def build(data_dir: Path) -> None:
    demo = data_dir / "demo"
    corpus_dir = demo / "sample_files" / "corpus"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    with (demo / "documents.jsonl").open(encoding="utf-8") as fh:
        items = [json.loads(line) for line in fh if line.strip()]
    for item in items:
        if not item.get("file"):
            continue
        path = demo / item["file"]
        # заголовок в сам файл не пишем, иначе он попадёт в индекс два раза
        (write_docx if path.suffix == ".docx" else write_pdf)(path, item["title"], item["body"], heading=False)

    imports = demo / "sample_files" / "import"
    imports.mkdir(parents=True, exist_ok=True)
    for name, (title, body) in IMPORT_SAMPLES.items():
        path = imports / name
        if path.suffix == ".txt":
            path.write_text(title + "\n\n" + body, encoding="utf-8-sig")
        elif path.suffix == ".docx":
            write_docx(path, title, body)
        else:
            write_pdf(path, title, body)
    (imports / "Заметка в кодировке Windows-1251.txt").write_bytes(
        "Заметка в кодировке Windows-1251\n\nСтарые текстовые файлы часто сохранены в кодировке Windows-1251. "
        "Импорт определяет кодировку и сохраняет текст в Юникоде.".encode("cp1251"))
    write_scanned_pdf(imports / "Скан без текстового слоя.pdf")
    (imports / "Повреждённый документ.docx").write_bytes(b"PK\x03\x04 this is not a complete docx archive")
    (imports / "Пакет записей.json").write_text(
        json.dumps({"documents": STRUCTURED_RECORDS}, ensure_ascii=False, indent=2), encoding="utf-8")
    header = "title,category,year,author,text\n"
    rows = "".join(
        f'"{r["title"]}","{r["category"]}",{r["year"]},"{r["author"]}","{r["text"]}"\n' for r in STRUCTURED_RECORDS[:2]
    )
    (imports / "Пакет записей.csv").write_text(header + rows, encoding="utf-8-sig")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app/data"))
