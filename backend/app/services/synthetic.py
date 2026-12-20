# Генерация тестовых документов для замеров скорости.
# Слова ставим в случайные падежи/формы через pymorphy, чтобы было похоже на настоящий текст.
# Смысла в текстах нет. При одинаковом seed получаются одни и те же документы.

import random
from functools import lru_cache

import pymorphy3

TOPICS: dict[str, dict[str, list[str]]] = {
    "Сети": {
        "nouns": ["сеть", "маршрутизатор", "пакет", "протокол", "коммутатор", "канал", "адрес", "шлюз", "трафик", "узел"],
        "adjs": ["сетевой", "локальный", "беспроводной", "надёжный", "пропускной"],
        "verbs": ["передавать", "маршрутизировать", "фильтровать", "принимать"],
    },
    "Базы данных": {
        "nouns": ["таблица", "запрос", "индекс", "транзакция", "схема", "запись", "ключ", "журнал", "репликация", "кластер"],
        "adjs": ["реляционный", "первичный", "согласованный", "распределённый", "временный"],
        "verbs": ["хранить", "обновлять", "блокировать", "соединять"],
    },
    "Машинное обучение": {
        "nouns": ["модель", "признак", "выборка", "ошибка", "градиент", "классификатор", "нейрон", "слой", "метрика", "датасет"],
        "adjs": ["обучающий", "линейный", "нейронный", "случайный", "точный"],
        "verbs": ["обучать", "предсказывать", "оценивать", "оптимизировать"],
    },
    "Безопасность": {
        "nouns": ["угроза", "уязвимость", "пароль", "шифрование", "атака", "доступ", "сертификат", "ключ", "журнал", "инцидент"],
        "adjs": ["защищённый", "критический", "открытый", "закрытый", "вредоносный"],
        "verbs": ["защищать", "проверять", "обнаруживать", "шифровать"],
    },
    "Экономика": {
        "nouns": ["рынок", "цена", "спрос", "предложение", "бюджет", "инвестиция", "прибыль", "издержка", "налог", "капитал"],
        "adjs": ["экономический", "финансовый", "рыночный", "годовой", "денежный"],
        "verbs": ["снижать", "увеличивать", "планировать", "учитывать"],
    },
    "Образование": {
        "nouns": ["курс", "студент", "занятие", "преподаватель", "программа", "экзамен", "задание", "оценка", "лекция", "навык"],
        "adjs": ["учебный", "практический", "дистанционный", "итоговый", "самостоятельный"],
        "verbs": ["изучать", "объяснять", "выполнять", "проверять"],
    },
    "Механика": {
        "nouns": ["вал", "подшипник", "нагрузка", "деталь", "редуктор", "колесо", "напряжение", "привод", "двигатель", "материал"],
        "adjs": ["стальной", "механический", "допустимый", "зубчатый", "прочный"],
        "verbs": ["выдерживать", "передавать", "рассчитывать", "вращать"],
    },
    "Программирование": {
        "nouns": ["функция", "переменная", "класс", "модуль", "тест", "компилятор", "библиотека", "интерфейс", "поток", "ошибка"],
        "adjs": ["программный", "открытый", "асинхронный", "статический", "внешний"],
        "verbs": ["вызывать", "компилировать", "тестировать", "отлаживать"],
    },
}
COMMON_NOUNS = ["система", "данные", "результат", "процесс", "метод", "задача", "пользователь", "время", "решение", "анализ"]
CASES = ["nomn", "gent", "datv", "accs", "ablt", "loct"]
PREPOSITIONS = [("в", "loct"), ("для", "gent"), ("с", "ablt"), ("о", "loct"), ("без", "gent"), ("к", "datv")]

BENCHMARK_QUERIES = [
    ("P01", "маршрутизаторами"),
    ("P02", "системы"),
    ("P03", "распределённой транзакции"),
    ("P04", "обучающая выборка признаков"),
    ("P05", "защищённых сертификатах"),
    ("P06", "рассчитывают нагрузку на подшипник"),
    ("P07", "квазикристаллический"),
    ("P08", "студенты изучают асинхронные потоки и библиотеки"),
]

_morph = pymorphy3.MorphAnalyzer()


@lru_cache(maxsize=50_000)
def _parse(word: str):
    return _morph.parse(word)[0]


@lru_cache(maxsize=200_000)
def inflect(word: str, grammemes: frozenset[str]) -> str:
    form = _parse(word).inflect(set(grammemes))
    return form.word if form else word


def _noun(rng: random.Random, word: str, case: str) -> tuple[str, str, str]:
    number = "sing" if rng.random() < 0.65 else "plur"
    if "Sgtm" in _parse(word).tag:
        number = "sing"
    if "Pltm" in _parse(word).tag:
        number = "plur"
    return inflect(word, frozenset({case, number})), number, _parse(word).tag.gender or "masc"


def _adj(word: str, case: str, number: str, gender: str) -> str:
    grammemes = {case, number} | ({gender} if number == "sing" else set())
    if case == "accs" and "anim" not in grammemes:
        grammemes.add("inan")
    return inflect(word, frozenset(grammemes))


def _verb(word: str, number: str) -> str:
    return inflect(word, frozenset({"pres", "3per", number}))


def _sentence(rng: random.Random, vocab: dict[str, list[str]], other: dict[str, list[str]]) -> str:
    pool = vocab if rng.random() < 0.8 else other
    subject, number, gender = _noun(rng, rng.choice(pool["nouns"] + COMMON_NOUNS[:3]), "nomn")
    words = [_adj(rng.choice(pool["adjs"]), "nomn", number, gender), subject, _verb(rng.choice(pool["verbs"]), number)]
    obj, obj_number, obj_gender = _noun(rng, rng.choice(pool["nouns"] + COMMON_NOUNS), "accs")
    if rng.random() < 0.5:
        words.append(_adj(rng.choice(pool["adjs"]), "accs", obj_number, obj_gender))
    words.append(obj)
    if rng.random() < 0.7:
        prep, case = rng.choice(PREPOSITIONS)
        noun, _, _ = _noun(rng, rng.choice(vocab["nouns"] + COMMON_NOUNS), case)
        words += [prep, noun]
    if rng.random() < 0.3:
        words += ["и", _noun(rng, rng.choice(COMMON_NOUNS), "gent")[0]]
    text = " ".join(words)
    return text[0].upper() + text[1:] + "."


def generate(count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    names = list(TOPICS)
    documents = []
    for index in range(count):
        topic = names[rng.randrange(len(names))]
        other = TOPICS[names[rng.randrange(len(names))]]
        vocab = TOPICS[topic]
        sentences = [_sentence(rng, vocab, other) for _ in range(rng.randint(10, 22))]
        head, number, gender = _noun(rng, rng.choice(vocab["nouns"]), "nomn")
        title = f"{_adj(rng.choice(vocab['adjs']), 'nomn', number, gender)} {head}".capitalize()
        documents.append({
            "key": f"S{seed}-{index:05d}",
            "title": f"{title} — синтетический документ {index + 1}",
            "body": " ".join(sentences),
            "category": topic,
            "year": 2015 + rng.randrange(11),
        })
    return documents
