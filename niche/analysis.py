"""Метрики ниши: спрос по Wordstat и конкуренция по выдаче Яндекса.

Все пороги и веса лежат в константах этого модуля, чтобы формулу было видно целиком.
"""
from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field

from niche.parse import Serp, WordstatWords, normalize_phrase, word_set

# --- Спрос --------------------------------------------------------------------------------

# Фразы с этими словами ищут не заказчики, а те, кто хочет сделать сам, учится или ищет работу.
INFO_MARKERS = (
    "своими руками", "самостоятельно", "в домашних условиях", "как ", "что такое", "что это",
    "почему", "зачем", "видео", "схема", "инструкция", "скачать", "бесплатно", "реферат", "форум",
    "вакансии", "вакансия", "работа ", "зарплата", "курсы", "обучение", "гост", "снип", "можно ли",
    "википедия", "фото", "картинки", "своими", "чертеж", "размеры", "отличие", "лучше ли",
)
COMMERCIAL_MARKERS = (
    "цена", "цены", "стоимость", "сколько стоит", "заказать", "услуги", "услуга", "москва", "москве",
    "недорого", "вызов", "вызвать", "мастер", "на дому", "с выездом", "компания", "фирма", "под ключ",
    "прайс", "срочно", "круглосуточно", "рядом", "отзывы", "сервис", "аренда", "заказ",
)


def _has_marker(phrase: str, markers: tuple[str, ...], seed: str) -> bool:
    padded = f" {phrase} "
    seed_padded = f" {seed} "
    for marker in markers:
        m = marker if marker.endswith(" ") else marker + " "
        if f" {m}" in padded and f" {m}" not in seed_padded:
            return True
    return False


def nested_sum(phrases: list[tuple[str, int]]) -> int:
    """Сумма частот без двойного счёта: фраза, вложенная в уже учтённую, не добавляется.

    Частоты Wordstat «широкие»: «ремонт кофемашин своими руками» уже включает
    «ремонт кофемашин своими руками видео». Берём фразы по убыванию частоты и
    пропускаем те, чьи слова содержат слова уже взятой фразы.
    """
    taken: list[frozenset[str]] = []
    total = 0
    for text, value in sorted(phrases, key=lambda p: -p[1]):
        words = word_set(text)
        if any(t <= words for t in taken):
            continue
        taken.append(words)
        total += value
    return total


@dataclass
class Demand:
    query: str
    total: int
    info: int
    commercial_explicit: int

    @property
    def buyer(self) -> int:
        """Оценка спроса заказчиков: всё, кроме явно информационных запросов."""
        return max(self.total - min(self.info, self.total), 0)

    @property
    def buyer_share(self) -> float:
        return self.buyer / self.total if self.total else 0.0


def demand_from_wordstat(w: WordstatWords) -> Demand:
    seed = normalize_phrase(w.query)
    tail = [(t, v) for t, v in w.popular if word_set(t) != word_set(seed)]
    info = nested_sum([(t, v) for t, v in tail if _has_marker(t, INFO_MARKERS, seed)])
    commercial = nested_sum([(t, v) for t, v in tail if _has_marker(t, COMMERCIAL_MARKERS, seed)
                             and not _has_marker(t, INFO_MARKERS, seed)])
    return Demand(query=seed, total=w.total or 0, info=info, commercial_explicit=commercial)


# --- Конкуренция ----------------------------------------------------------------------------

AGGREGATOR_DOMAINS = {
    "avito.ru", "profi.ru", "uslugi.yandex.ru", "yandex.ru", "2gis.ru", "zoon.ru", "yell.ru",
    "flamp.ru", "youdo.com", "remontnik.ru", "orgpage.ru", "spr.ru", "uslugio.com", "kwork.ru",
    "fl.ru", "workzilla.com", "sravni.ru", "banki.ru", "cian.ru", "domclick.ru", "auto.ru", "drom.ru",
    "market.yandex.ru", "ozon.ru", "wildberries.ru", "megamarket.ru", "kudago.com", "restoclub.ru",
    "prodoctorov.ru", "napopravku.ru", "docdoc.ru", "sberhealth.ru", "pravoved.ru", "9111.ru",
    "vsetsveti.ru", "mskguru.ru", "moskvaa.ru", "cataloxy.ru", "hipdir.com", "tutu.ru", "ya.ru",
    "msk.ru", "mos.ru", "gosuslugi.ru", "hh.ru", "superjob.ru",
}
INFO_DOMAINS = {
    "ru.wikipedia.org", "wikipedia.org", "youtube.com", "rutube.ru", "dzen.ru", "pikabu.ru",
    "otzovik.com", "irecommend.ru", "vc.ru", "habr.com", "livejournal.com", "otvet.mail.ru",
    "mail.ru", "ok.ru", "vk.com", "t.me", "consultant.ru", "garant.ru", "nalog.gov.ru", "kp.ru",
    "rbc.ru", "ria.ru", "lenta.ru", "tinkoff.ru", "tbank.ru", "sberbank.ru", "pinterest.com",
    "ivd.ru", "forumhouse.ru", "drive2.ru", "krasotaimedicina.ru", "zen.yandex.ru",
}
_SUPPLY = re.compile(
    r"(\d{1,3}(?:[ \u00a0]\d{3})+|\d{1,6})\s*(?:\+\s*)?"
    r"(мастер|специалист|исполнител|объявлен|компани|организац|предложен|частн|салон|сервис|клиник|студи|фирм|адрес)",
    re.IGNORECASE)
_PRICE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,7})\s*(?:₽|руб\.?|рублей|р\.(?=\s|$|,)|р(?=\s|$|,))",
    re.IGNORECASE)
ADS_CAP = 6
WEIGHTS = {"ads": 0.40, "providers": 0.35, "supply": 0.25}


def domain_kind(domain: str) -> str:
    if domain in AGGREGATOR_DOMAINS or any(domain.endswith("." + d) for d in AGGREGATOR_DOMAINS):
        return "aggregator"
    if domain in INFO_DOMAINS or any(domain.endswith("." + d) for d in INFO_DOMAINS):
        return "info"
    if domain.endswith((".gov.ru", ".edu.ru")):
        return "info"
    return "provider"


def _to_int(raw: str) -> int:
    return int(re.sub(r"[ \u00a0]", "", raw))


def supply_counts(text: str) -> list[int]:
    return [n for n in (_to_int(m.group(1)) for m in _SUPPLY.finditer(text)) if 1 <= n <= 200_000]


def prices(text: str) -> list[int]:
    return [n for n in (_to_int(m.group(1)) for m in _PRICE.finditer(text)) if 100 <= n <= 10_000_000]


@dataclass
class Competition:
    ads: int
    providers: int
    aggregators: int
    info: int
    supply: int | None
    prices: list[int] = field(default_factory=list)
    found: int | None = None

    @property
    def median_price(self) -> int | None:
        return int(statistics.median(self.prices)) if self.prices else None

    @property
    def index(self) -> float:
        """0 — пусто, 100 — перегрето."""
        parts = {
            "ads": min(self.ads, ADS_CAP) / ADS_CAP,
            "providers": min(self.providers, 10) / 10,
        }
        if self.supply is not None:
            parts["supply"] = min(math.log10(1 + self.supply) / 3, 1.0)
        weight = sum(WEIGHTS[k] for k in parts)
        return round(100 * sum(WEIGHTS[k] * v for k, v in parts.items()) / weight, 1)


def competition_from_serp(serp: Serp) -> Competition:
    kinds = [domain_kind(d.domain) for d in serp.docs[:10]]
    supply: list[int] = []
    found_prices: list[int] = []
    for doc, kind in zip(serp.docs[:10], kinds):
        text = f"{doc.title} {doc.text}"
        if kind == "aggregator":
            supply.extend(supply_counts(text))
        found_prices.extend(prices(text))
    for ad in serp.ads:
        found_prices.extend(prices(f"{ad.title} {ad.snippet}"))
    return Competition(
        ads=len(serp.ads), providers=kinds.count("provider"), aggregators=kinds.count("aggregator"),
        info=kinds.count("info"), supply=max(supply) if supply else None, prices=found_prices, found=serp.found)
