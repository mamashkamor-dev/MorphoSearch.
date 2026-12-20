# Обработка текста: разбиваем на слова (токены), приводим к нижнему регистру, ё -> е,
# и находим лемму (начальную форму) через pymorphy3.
# Одна и та же обработка используется и при индексации, и для запроса пользователя.
# Режим surface — только регистр и ё, режим lemma — ещё и лемматизация.
# Стоп-слова специально не выкидываем (см. замеры с союзом «и»).

import importlib.metadata
import re
import threading
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

import pymorphy3

# слово — это буквы и цифры; слова через дефис ("что-то") считаем одним токеном
TOKEN_RE = re.compile(r"[^\W_]+(?:[-‐][^\W_]+)*")
MODES = ("surface", "lemma")
CACHE_SIZE = 200_000  # LRU-кэш лемм
MAX_TOKEN_LENGTH = 100

# переводим внутренние названия анализаторов pymorphy в понятные метки для интерфейса
_METHOD_LABELS = {
    "DictionaryAnalyzer": "dictionary",
    "LatinAnalyzer": "latin",
    "NumberAnalyzer": "number",
    "RomanNumberAnalyzer": "number",
    "PunctuationAnalyzer": "punctuation",
    "HyphenSeparatedParticleAnalyzer": "dictionary",
    "HyphenatedWordsAnalyzer": "predicted",
    "HyphenAdverbAnalyzer": "dictionary",
    "KnownPrefixAnalyzer": "predicted",
    "UnknownPrefixAnalyzer": "predicted",
    "KnownSuffixAnalyzer": "predicted",
    "FakeDictionary": "predicted",
    "UnknAnalyzer": "unknown",
}


@dataclass(frozen=True, slots=True)
class Token:
    text: str
    start: int
    end: int
    position: int
    norm: str


def fold(text: str) -> str:
    return text.lower().replace("ё", "е")


def to_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def tokenize(text: str, first_position: int = 0) -> list[Token]:
    matches = (m for m in TOKEN_RE.finditer(text) if m.end() - m.start() <= MAX_TOKEN_LENGTH)
    return [
        Token(m.group(), m.start(), m.end(), first_position + i, fold(m.group()))
        for i, m in enumerate(matches)
    ]


def is_single_term(text: str) -> bool:
    tokens = tokenize(to_nfc(text.strip()))
    return len(tokens) == 1 and tokens[0].text == to_nfc(text.strip())


def _method_of(parse) -> str:
    return _METHOD_LABELS.get(type(parse.methods_stack[0][0]).__name__, "predicted")


class Morphology:
    def __init__(self) -> None:
        self._analyzer = pymorphy3.MorphAnalyzer()
        self._overrides: dict[str, str] = {}
        self._lock = threading.Lock()
        self._lemma_cached = lru_cache(maxsize=CACHE_SIZE)(self._dictionary_lemma)

    def _dictionary_lemma(self, norm: str) -> str:
        return fold(self._analyzer.parse(norm)[0].normal_form)

    @property
    def overrides(self) -> dict[str, str]:
        return self._overrides

    def set_overrides(self, mapping: dict[str, str]) -> None:
        with self._lock:
            self._overrides = dict(mapping)
            self._lemma_cached.cache_clear()

    def lemma(self, norm: str) -> str:
        override = self._overrides.get(norm)
        return override if override is not None else self._lemma_cached(norm)

    def term(self, token: Token, mode: str) -> str:
        return token.norm if mode == "surface" else self.lemma(token.norm)

    def query_terms(self, text: str, mode: str) -> list[str]:
        return [self.term(token, mode) for token in tokenize(to_nfc(text))]

    def cache_info(self) -> dict:
        info = self._lemma_cached.cache_info()
        return {"hits": info.hits, "misses": info.misses, "size": info.currsize, "max_size": info.maxsize}

    def analyze(self, text: str) -> list[dict]:
        result = []
        for token in tokenize(to_nfc(text)):
            parses = self._analyzer.parse(token.norm)
            override = self._overrides.get(token.norm)
            result.append({
                "token": token.text,
                "start": token.start,
                "end": token.end,
                "normalized": token.norm,
                "lemma": self.lemma(token.norm),
                "override": override,
                "known": self._analyzer.word_is_known(token.norm),
                "parses": [
                    {
                        "normal_form": p.normal_form,
                        "tag": str(p.tag),
                        "tag_ru": p.tag.cyr_repr,
                        "pos": p.tag.POS,
                        "score": float(p.score),
                        "method": _method_of(p),
                    }
                    for p in parses
                ],
            })
        return result

    def dictionary_info(self) -> dict:
        meta = dict(self._analyzer.dictionary.meta)
        return {
            "resource": "OpenCorpora",
            "pymorphy3_version": importlib.metadata.version("pymorphy3"),
            "dictionary_package": "pymorphy3-dicts-ru",
            "dictionary_version": importlib.metadata.version("pymorphy3-dicts-ru"),
            "source_revision": meta.get("source_revision"),
            "source_lexemes_count": meta.get("source_lexemes_count"),
            "compiled_at": meta.get("compiled_at"),
        }


_instance: Morphology | None = None
_instance_lock = threading.Lock()


def get_morphology() -> Morphology:
    global _instance
    if _instance is None:
        # словари pymorphy загружаются долго, поэтому создаём анализатор один раз
        with _instance_lock:
            if _instance is None:
                _instance = Morphology()
    return _instance
