# Две формулы ранжирования: BM25 и косинусная мера по TF-IDF.
# Кроме итогового балла сохраняем вклад каждого слова — он выводится в окне «Почему этот документ».

import math
from collections import Counter
from dataclasses import dataclass

# стандартные значения, подбор под коллекцию не делали
BM25_K1 = 1.2
BM25_B = 0.75


@dataclass(frozen=True, slots=True)
class CorpusStats:
    documents: int
    avgdl: float


@dataclass(frozen=True, slots=True)
class TermContribution:
    term: str
    query_tf: int
    tf: int
    df: int
    idf: float
    weight: float
    query_weight: float
    contribution: float


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    score: float
    terms: list[TermContribution]
    doc_length: int
    doc_norm: float | None = None
    query_norm: float | None = None


# idf для BM25: чем в меньшем числе документов встречается терм, тем он важнее.
# +1 под логарифмом — чтобы idf не стал отрицательным для очень частых термов
def bm25_idf(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))


def bm25(query_terms: list[str], tf: dict[str, int], doc_length: int, stats: CorpusStats, df: dict[str, int],
         k1: float = BM25_K1, b: float = BM25_B) -> ScoreBreakdown:
    counts = Counter(query_terms)
    length_ratio = doc_length / stats.avgdl if stats.avgdl > 0 else 0.0
    # b — нормализация длины документа, k1 — насыщение частоты (повторы дают всё меньший прирост)
    norm = k1 * (1 - b + b * length_ratio)
    parts = []
    for term in dict.fromkeys(query_terms):
        f = tf.get(term, 0)
        term_df = df.get(term, 0)
        idf = bm25_idf(stats.documents, term_df)
        saturation = f * (k1 + 1) / (f + norm) if f else 0.0
        parts.append(TermContribution(term, counts[term], f, term_df, idf, saturation, 1.0, idf * saturation))
    return ScoreBreakdown(sum(p.contribution for p in parts), parts, doc_length)


def tfidf_idf(n_docs: int, df: int) -> float:
    return math.log((n_docs + 1) / (df + 1)) + 1


# вес терма: логарифм от tf, чтобы 10 повторов не весили в 10 раз больше одного
def tfidf_weight(tf: int, idf: float) -> float:
    return (1 + math.log(tf)) * idf if tf > 0 else 0.0


def query_norm(query_terms: list[str], stats: CorpusStats, df: dict[str, int]) -> float:
    counts = Counter(query_terms)
    return math.sqrt(sum(tfidf_weight(c, tfidf_idf(stats.documents, df.get(t, 0))) ** 2 for t, c in counts.items()))


def tfidf_cosine(query_terms: list[str], tf: dict[str, int], doc_length: int, doc_norm: float,
                 stats: CorpusStats, df: dict[str, int]) -> ScoreBreakdown:
    counts = Counter(query_terms)
    q_norm = query_norm(query_terms, stats, df)
    # косинусная мера: скалярное произведение / (длина вектора документа * длина вектора запроса).
    # длина вектора документа заранее посчитана и лежит в document_stats.tfidf_norm
    denominator = doc_norm * q_norm
    parts = []
    for term in dict.fromkeys(query_terms):
        f = tf.get(term, 0)
        term_df = df.get(term, 0)
        idf = tfidf_idf(stats.documents, term_df)
        w_doc = tfidf_weight(f, idf)
        w_query = tfidf_weight(counts[term], idf)
        contribution = w_doc * w_query / denominator if denominator > 0 else 0.0
        parts.append(TermContribution(term, counts[term], f, term_df, idf, w_doc, w_query, contribution))
    return ScoreBreakdown(sum(p.contribution for p in parts), parts, doc_length, doc_norm, q_norm)
