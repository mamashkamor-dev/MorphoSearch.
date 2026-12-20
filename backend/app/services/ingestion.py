# Извлечение текста из файлов, разбор CSV/JSON, хэши для поиска дублей

import csv
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePath

import pymupdf
from docx import Document as DocxDocument
from docx.oxml.ns import qn

FILE_TYPES = ("txt", "docx", "pdf")
STRUCTURED_TYPES = ("csv", "json")
SUPPORTED_EXTENSIONS = FILE_TYPES + STRUCTURED_TYPES
DEFAULT_CATEGORY = "Без категории"
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES_RE = re.compile(r"[ \t ]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_PDF_HYPHEN_BREAK_RE = re.compile(r"(?<=\w)-\n(?=\w)")


class ExtractionError(Exception):
    pass


@dataclass(slots=True)
class Record:
    title: str
    body: str
    author: str | None = None
    category: str | None = None
    year: int | None = None
    source_name: str | None = None
    file_type: str = "txt"


def extension_of(filename: str) -> str:
    return PurePath(filename).suffix.lower().lstrip(".")


def safe_title(filename: str) -> str:
    name = PurePath(filename.replace("\\", "/")).name
    stem = PurePath(name).stem or name
    return stem.strip()[:500] or "Без названия"


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    lines = [_SPACES_RE.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def content_hash(text: str) -> str:
    fingerprint = " ".join(clean_text(text).split())
    return hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()


def raw_hash(data: bytes) -> str:
    return "raw:" + hashlib.sha256(data).hexdigest()


def decode_text(data: bytes) -> str:
    # сначала пробуем UTF-8, потом Windows-1251
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        text = data.decode("cp1251")
    except UnicodeDecodeError as exc:
        raise ExtractionError("Не удалось определить кодировку: ожидается UTF-8 или Windows-1251") from exc
    # в cp1251 "раскодируется" почти что угодно, поэтому проверяем, что там много русских букв
    letters = sum(ch.isalpha() for ch in text)
    if letters == 0 or sum("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in text) / letters < 0.3:
        raise ExtractionError("Файл не похож на текст в кодировке UTF-8 или Windows-1251")
    return text


def extract_docx(data: bytes) -> str:
    try:
        document = DocxDocument(io.BytesIO(data))
    except Exception as exc:
        raise ExtractionError("Файл DOCX повреждён или имеет неподдерживаемый формат") from exc
    parts = []
    for block in document.element.body.iterchildren():
        if block.tag == qn("w:p"):
            parts.append("".join(node.text or "" for node in block.iter(qn("w:t"))))
        elif block.tag == qn("w:tbl"):
            for row in block.iter(qn("w:tr")):
                cells = ["".join(n.text or "" for n in cell.iter(qn("w:t"))).strip() for cell in row.iter(qn("w:tc"))]
                parts.append(" | ".join(c for c in cells if c))
    return "\n".join(parts)


def extract_pdf(data: bytes) -> str:
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("Файл PDF повреждён и не может быть открыт") from exc
    with pdf:
        if pdf.needs_pass or pdf.is_encrypted:
            raise ExtractionError("Зашифрованные PDF не поддерживаются")
        text = "\n".join(page.get_text("text") for page in pdf)
    # перенос после дефиса — это одно слово: "SQL-\nинъекция"
    text = _PDF_HYPHEN_BREAK_RE.sub("-", text)
    if not text.strip():
        raise ExtractionError("В PDF нет текстового слоя (вероятно, это скан); распознавание OCR не поддерживается")
    return text


def extract_text(file_type: str, data: bytes) -> str:
    if file_type == "txt":
        text = decode_text(data)
    elif file_type == "docx":
        text = extract_docx(data)
    elif file_type == "pdf":
        text = extract_pdf(data)
    else:
        raise ExtractionError(f"Формат .{file_type} не поддерживается")
    text = clean_text(text)
    if not text:
        raise ExtractionError("Файл не содержит текста")
    return text


def _parse_year(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        year = int(str(value).strip())
    except ValueError as exc:
        raise ExtractionError(f"Некорректный год: {value}") from exc
    if not 1000 <= year <= 2100:
        raise ExtractionError(f"Год вне допустимого диапазона: {year}")
    return year


def _record_from_mapping(item: dict, index: int, file_type: str) -> Record:
    if not isinstance(item, dict):
        raise ExtractionError(f"Запись {index}: ожидается объект")
    body = str(item.get("body") or item.get("text") or "").strip()
    title = str(item.get("title") or "").strip()
    if not body:
        raise ExtractionError(f"Запись {index}: нет текста (поле body или text)")
    return Record(
        title=title or f"Запись {index}",
        body=body,
        author=(str(item["author"]).strip() or None) if item.get("author") else None,
        category=(str(item["category"]).strip() or None) if item.get("category") else None,
        year=_parse_year(item.get("year", item.get("publication_year"))),
        source_name=(str(item["source"]).strip() or None) if item.get("source") else None,
        file_type=file_type,
    )


def parse_structured(file_type: str, data: bytes) -> list[tuple[Record | None, str | None]]:
    # ошибка в одной строке не ломает весь файл: для неё возвращаем текст ошибки
    text = decode_text(data)
    if file_type == "json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ExtractionError(f"Некорректный JSON: строка {exc.lineno}") from exc
        items = payload.get("documents") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ExtractionError("JSON должен содержать массив документов или объект с полем documents")
    else:
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        items = list(csv.DictReader(io.StringIO(text), dialect=dialect))
        if not items:
            raise ExtractionError("CSV не содержит строк данных")
    parsed = []
    for index, item in enumerate(items, start=1):
        try:
            parsed.append((_record_from_mapping(item, index, file_type), None))
        except ExtractionError as exc:
            parsed.append((None, str(exc)))
    return parsed
