"""Сборка отчёта: метрики ниш из сырых ответов и правила классификации.

Здесь только формулы и пороги. Данные (ответы API, экспертные оценки) хранятся
зашифрованными вне репозитория и передаются в эти функции локально.
"""
from __future__ import annotations

import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from niche.analysis import INFO_MARKERS, Competition, _has_marker, competition_index, nested_sum
from niche.parse import WordstatHistory, normalize_phrase, word_set

# --- Пороги классификации (видны целиком, проверяются тестами) ---------------------------------

# Пороги конкуренции откалиброваны на 37 заведомо занятых нишах (сантехник, юрист, клининг, грузчики…),
# прошедших тот же конвейер: два замера выдачи (основной запрос и «<ниша> цена»), индекс по самому
# конкурентному из них. Распределение их индекса (17.12.2026): 5-й процентиль 39, 10-й — 50, медиана 71.
#   «бриллиант» ≤ 35 — ниже всех контрольных ниш, кроме одной («окна пвх», выдача почти товарная);
#   «тихий чек» ≤ 40 — ниже 5-го процентиля контрольной группы (формально проходят 2 из 37);
#   «на заметку» ≤ 50 — ниже 10-го процентиля.
DIAMOND_MIN_BUYER = 300        # запросов заказчиков в месяц по Москве
DIAMOND_MAX_COMPETITION = 35   # индекс конкуренции 0–100
# Наёмному исполнителю уходит 40–60% чека, рекламе 10–15%: с заказа дешевле 3 000 ₽ остаётся слишком мало.
DIAMOND_MIN_TICKET = 3000
CHECK_MIN_BUYER = 30
CHECK_MAX_COMPETITION = 40
CHECK_MIN_TICKET = 15000       # «тихий чек»: спрос небольшой, зато заказ дорогой
WATCH_MAX_COMPETITION = 50
MIN_BUYER = 20                 # ниже — данных слишком мало для выводов
CONVERSION = 0.1               # условная доля запросов, превращающихся в заказ (для «денег в нише»)

# --- Хвосты запросов ----------------------------------------------------------------------------

class PhraseIndex:
    """Все фразы Wordstat с частотами и индекс «слово → фразы» для поиска хвостов ниши."""

    def __init__(self, phrases: dict[str, int]):
        self.phrases = phrases
        self.sets = {}
        self.by_word: dict[str, set[str]] = defaultdict(set)
        for text in phrases:
            ws = word_set(text)
            self.sets[text] = ws
            for w in ws:
                self.by_word[w].add(text)

    def tails(self, phrase: str) -> list[tuple[str, int]]:
        """Фразы, содержащие все слова phrase (включая её саму), по убыванию частоты."""
        words = sorted(word_set(phrase), key=lambda w: len(self.by_word.get(w, ())))
        if not words:
            return []
        found = set(self.by_word.get(words[0], ()))
        for w in words[1:]:
            found &= self.by_word.get(w, set())
            if not found:
                return []
        return sorted(((t, self.phrases[t]) for t in found), key=lambda p: (-p[1], p[0]))


@dataclass
class DemandEstimate:
    total: int
    info: int
    buyer: int
    buyer_share: float
    tails: list[tuple[str, int]]


def estimate_demand(phrase: str, total: int, tails: list[tuple[str, int]], top: int = 10) -> DemandEstimate:
    """Спрос заказчиков = все запросы минус явно информационные («своими руками», «вакансии»...)."""
    seed = normalize_phrase(phrase)
    own = word_set(seed)
    rest = [(t, v) for t, v in tails if word_set(t) != own]
    info = min(nested_sum([(t, v) for t, v in rest if _has_marker(t, INFO_MARKERS, seed)]), total)
    buyer = max(total - info, 0)
    commercial_tails = [(t, v) for t, v in rest if not _has_marker(t, INFO_MARKERS, seed)][:top]
    return DemandEstimate(total=total, info=info, buyer=buyer,
                          buyer_share=round(buyer / total, 3) if total else 0.0, tails=commercial_tails)


# --- Динамика -----------------------------------------------------------------------------------

MONTH_NAMES = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]


@dataclass
class Dynamics:
    start: str               # «2024-12»
    months: list[int]
    trend: float | None      # последние 12 мес. к предыдущим 12
    peak: str | None         # «мар–май»


def dynamics(history: WordstatHistory) -> Dynamics | None:
    if len(history.months) < 13:
        return None
    rows = sorted(history.months)
    values = [v for _, v in rows]
    first = datetime.fromtimestamp(rows[0][0] / 1000, tz=timezone.utc)
    trend = None
    if len(values) >= 24:
        prev, last = sum(values[-24:-12]), sum(values[-12:])
        trend = round(last / prev - 1, 3) if prev else None
    by_month: dict[int, list[int]] = defaultdict(list)
    for ts, v in rows:
        by_month[datetime.fromtimestamp(ts / 1000, tz=timezone.utc).month].append(v)
    avg = {m: statistics.mean(v) for m, v in by_month.items()}
    return Dynamics(start=f"{first.year}-{first.month:02d}", months=values, trend=trend, peak=peak_label(avg))


def peak_label(avg_by_month: dict[int, float]) -> str | None:
    """Самые сильные три месяца подряд, если они заметно выше среднего (сезонность), иначе None."""
    if len(avg_by_month) < 12:
        return None
    mean = statistics.mean(avg_by_month.values())
    if mean <= 0:
        return None
    best_start, best_sum = 1, -1.0
    for start in range(1, 13):
        s = sum(avg_by_month[(start - 1 + k) % 12 + 1] for k in range(3))
        if s > best_sum:
            best_start, best_sum = start, s
    if best_sum / 3 < mean * 1.15:
        return None  # спрос ровный
    end = (best_start + 1) % 12 + 1
    return f"{MONTH_NAMES[best_start - 1]}–{MONTH_NAMES[end - 1]}"


# --- Конкуренция из нескольких замеров выдачи --------------------------------------------------

@dataclass
class CompetitionSummary:
    index: float
    ads: int
    providers: int
    aggregators: int
    info: int
    shops: int
    supply: int | None
    samples: int
    relevant: int = 0
    main_pages: int = 0
    articles: int = 0
    commercial: int = 0
    products: int = 0
    ad_domains: list[str] = field(default_factory=list)
    top_domains: list[str] = field(default_factory=list)
    prices: list[int] = field(default_factory=list)


def summarize_competition(samples: list[tuple[Competition, list[str], list[str]]]) -> CompetitionSummary:
    """samples: (Competition, домены рекламы, домены сайтов исполнителей в топе) по каждому замеру выдачи.

    Нишу оцениваем по самому «коммерческому» из замеров. Эксперимент на 100 нишах показал, что один
    замер ловит рекламу лишь в 50–70% случаев, а запрос без «цена» часто даёт справочную выдачу.
    Поэтому признаки конкуренции (реклама, страницы под услугу, профильные сайты, исполнители,
    агрегаторы) берём по максимуму, а признаки справочной или товарной выдачи — по минимуму.
    Новые замеры могут только поднять индекс: «бриллиант» не появляется из-за лишнего замера.
    """
    if not samples:
        raise ValueError("no SERP samples")
    comps = [s[0] for s in samples]

    def most(attr: str) -> int:
        return max(getattr(c, attr) for c in comps)

    def least(attr: str) -> int:
        return min(getattr(c, attr) for c in comps)

    supplies = [c.supply for c in comps if c.supply is not None]
    supply = max(supplies) if supplies else None
    ad_domains: list[str] = []
    top_domains: list[str] = []
    for _, ad_d, top_d in samples:
        ad_domains += [d for d in ad_d if d not in ad_domains]
        top_domains += [d for d in top_d if d not in top_domains]
    ads, relevant, main_pages, providers = most("ads"), most("relevant"), most("main_pages"), most("providers")
    return CompetitionSummary(
        index=competition_index(ads, relevant, main_pages, supply, providers), ads=ads, providers=providers,
        aggregators=most("aggregators"), info=least("info"), shops=least("shops"), supply=supply,
        samples=len(samples), relevant=relevant, main_pages=main_pages, ad_domains=ad_domains[:6],
        top_domains=top_domains[:6], prices=[p for c in comps for p in c.prices], articles=least("articles"),
        commercial=most("commercial"), products=least("products"))


# --- Чек -----------------------------------------------------------------------------------------

@dataclass
class Ticket:
    min: int
    max: int
    typ: int
    src: str
    samples: list[int]


def ticket_from_prices(prices: list[int], min_samples: int = 2) -> Ticket | None:
    """Типичный чек по ценам из сниппетов. «От 100 ₽» за мелкую позицию занижает оценку,
    поэтому копейки отбрасываем, если есть цены порядком выше."""
    if len(prices) < min_samples:
        return None
    vals = sorted(prices)
    top = vals[-1]
    vals = [v for v in vals if v >= min(300, top / 20)] or vals
    q = statistics.quantiles(vals, n=4, method="inclusive") if len(vals) >= 2 else [vals[0]] * 3
    return Ticket(min=round_price(q[0]), max=round_price(q[2]), typ=round_price(statistics.median(vals)),
                  src="serp", samples=vals[:12])


def round_price(v: float) -> int:
    if v < 1000:
        return int(round(v / 50) * 50) or 50
    if v < 10000:
        return int(round(v / 100) * 100)
    if v < 100000:
        return int(round(v / 1000) * 1000)
    return int(round(v / 10000) * 10000)


# --- Классификация ------------------------------------------------------------------------------

def is_service_serp(comp: CompetitionSummary) -> bool:
    """Выдача похожа на рынок услуг, а не на магазин или справочник."""
    if comp.shops >= 4:  # магазины занимают почти половину топа — запрос товарный
        return False
    if comp.products >= 4:  # заголовки «купить», «каталог»: продают товар, а не услугу
        return False
    if comp.info + comp.articles >= 6:  # топ занят справочниками и статьями: спрашивают «как», а не «кто»
        return False
    if comp.commercial < 3:  # почти никто в топе не предлагает услугу: фильмы, термины, новости
        return False
    return comp.providers + comp.aggregators >= 4


def classify(buyer: int, comp: CompetitionSummary, ticket: int | None, service: bool = True) -> str:
    if not service or buyer < MIN_BUYER:
        return "other"
    c = comp.index
    t = ticket or 0
    if buyer >= DIAMOND_MIN_BUYER and c <= DIAMOND_MAX_COMPETITION and t >= DIAMOND_MIN_TICKET:
        return "diamond"
    if buyer >= CHECK_MIN_BUYER and c <= CHECK_MAX_COMPETITION and t >= CHECK_MIN_TICKET:
        return "check"
    if c <= WATCH_MAX_COMPETITION and buyer >= CHECK_MIN_BUYER:
        return "watch"
    return "crowded"


def money(buyer: int, ticket: int | None) -> int | None:
    return int(buyer * CONVERSION * ticket) if ticket else None


def score(buyer: int, comp_index: float, ticket: int | None) -> int:
    """0–100: среднее геометрическое «денег в нише» (лог-шкала) и свободы от конкуренции."""
    m = money(buyer, ticket)
    if not m:
        m = buyer * CONVERSION * 1000  # без цены считаем скромный чек, чтобы ниша не обнулялась
    money_part = min(max((math.log10(max(m, 1)) - 4) / 4, 0.0), 1.0)  # 10 тыс. ₽ → 0, 100 млн ₽ → 1
    free_part = max(0.0, 1 - comp_index / 100)
    return round(100 * math.sqrt(money_part * free_part))


def slug(text: str) -> str:
    table = str.maketrans("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", "abvgdeejziiklmnoprstufhccss_y_eua")
    s = normalize_phrase(text).translate(table)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60] or "n"
