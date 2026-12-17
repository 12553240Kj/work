"""Метрики ниши: спрос по Wordstat и конкуренция по выдаче Яндекса.

Все пороги и веса лежат в константах этого модуля, чтобы формулу было видно целиком.
"""
from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass, field
from urllib.parse import urlparse

from niche.parse import Serp, WordstatWords, normalize_phrase, word_set
from niche.text import significant_stems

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
    "kudago.com", "restoclub.ru",
    "prodoctorov.ru", "napopravku.ru", "docdoc.ru", "sberhealth.ru", "pravoved.ru", "9111.ru",
    "vsetsveti.ru", "mskguru.ru", "moskvaa.ru", "cataloxy.ru", "hipdir.com", "tutu.ru", "ya.ru",
    "msk.ru", "hh.ru", "superjob.ru",
}
INFO_DOMAINS = {
    "ru.wikipedia.org", "wikipedia.org", "youtube.com", "rutube.ru", "dzen.ru", "pikabu.ru",
    "otzovik.com", "irecommend.ru", "vc.ru", "habr.com", "livejournal.com", "otvet.mail.ru",
    "mail.ru", "ok.ru", "vk.com", "t.me", "consultant.ru", "garant.ru", "nalog.gov.ru", "kp.ru",
    "rbc.ru", "ria.ru", "lenta.ru", "tinkoff.ru", "tbank.ru", "sberbank.ru", "pinterest.com",
    "ivd.ru", "forumhouse.ru", "drive2.ru", "krasotaimedicina.ru", "zen.yandex.ru",
}
SHOP_DOMAINS = {
    "market.yandex.ru", "ozon.ru", "wildberries.ru", "megamarket.ru", "leroymerlin.ru", "vseinstrumenti.ru",
    "dns-shop.ru", "mvideo.ru", "eldorado.ru", "citilink.ru", "petrovich.ru", "obi.ru", "lemanapro.ru",
    "aliexpress.ru", "aliexpress.com", "kazanexpress.ru", "sbermegamarket.ru", "220-volt.ru", "castorama.ru",
}
# Госорганы и сетевые компании: их страницы в топе означают «как оформить самому», а не рынок услуг.
GOV_DOMAINS = {
    "gosuslugi.ru", "mos.ru", "nalog.ru", "rosreestr.ru", "fbmse.ru", "gbmse.ru", "dszn.ru", "mvd.ru",
    "xn--90adear.xn--p1ai", "rospotrebnadzor.ru", "rosseti.ru", "rossetimr.ru", "mosoblenergo.ru", "moesk.ru",
    "mrsk-1.ru", "uneco.ru", "iesk.ru", "mosenergosbyt.ru", "gu.spb.ru", "gub.nso.ru", "mintrud.ru",
    "kontur.ru", "kontur-extern.ru", "advgazeta.ru", "pravo.ru", "rg.ru", "fns.ru", "sfr.ru", "pfr.ru",
    "fssp.ru", "notariat.ru", "мвд.рф", "гибдд.рф",
}
_GOV_PATTERN = re.compile(r"(^|\.)gov(\.|$)|(^|\.)mse\.|rosseti")
# Статьи и калькуляторы на сайтах исполнителей и агрегаторов: такая страница отвечает на вопрос,
# а не продаёт услугу, поэтому конкурентом за заказ её не считаем.
_ARTICLE_PATH = re.compile(
    r"/(blog|stati|statyi|statya|articles?|journal|wiki|wikibank|press|media|mag|text|news|novosti|poleznoe"
    r"|information|faq|sovety|spravka|knowledge|baza-znanij|encyclopedia|guides?|vopros|questions?|otvety"
    r"|answers|posts?|publications?|tool|calc|calculator|kalkulyator)(/|$)", re.IGNORECASE)
_ARTICLE_TITLE = re.compile(
    r"что это|что такое|\bкак |калькулятор|инструкци|гайд|плюсы и минус|\?|пошагов|самостоятельно"
    r"|своими руками|\bвиды |советы|чем отлича|зачем|почему|сколько стоит|разбираемся|рассказываем"
    r"|руководство|полезн", re.IGNORECASE)
_COMMERCIAL_TITLE = re.compile(
    r"москв|цен[аыу]|стоимост|заказ|услуг|вызов|вызват|недорого|₽|руб|под ключ|от \d|прайс|выезд"
    r"|круглосуточ|срочн|на дом", re.IGNORECASE)
_SUPPLY_WORDS = (
    "мастер|специалист|исполнител|объявлен|компани|организац|предложен|частн|салон|сервис|клиник|студи|фирм"
    "|адрес|фрилансер|профессионал|эксперт|анкет|резюме|бригад|предприят|центр"
)
_NUMBER = r"(\d{1,3}(?:[ \u00a0]\d{3})+|\d{1,6})\s*(?:\+\s*)?"
_SUPPLY = re.compile(_NUMBER + rf"({_SUPPLY_WORDS})", re.IGNORECASE)
_PRICE = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ \u00a0]\d{3})+|\d{3,7})\s*(?:₽|руб\.?|рублей|р\.(?=\s|$|,)|р(?=\s|$|,))",
    re.IGNORECASE)
# Признаки страницы, продающей услугу, и страницы, продающей товар (по заголовку документа).
_SERVICE_TITLE = re.compile(
    r"москв|цен[аыуе]|стоимост|заказ|услуг|вызов|вызват|недорого|₽|руб|под ключ|от \d|прайс|выезд"
    r"|круглосуточ|срочн|на дом|мастер|специалист|компани|сервис|студи|салон|клиник|агентств|бюро|центр",
    re.IGNORECASE)
_PRODUCT_TITLE = re.compile(
    r"\bкупить|\bмагазин|каталог|в наличии|\bтовары\b|\bоптом|в розницу|маркетплейс|скидк|артикул|в корзину",
    re.IGNORECASE)

# Веса индекса конкуренции. Реклама — сильнейший сигнал (за неё платят), но Яндекс показывает её
# не при каждом запросе; поэтому рядом стоят сигналы, которые от показа рекламы не зависят.
ADS_FULL = 4            # рекламных мест сверху, при которых компонента рекламы = 1
MAIN_PAGES_FULL = 5     # главных страниц профильных сайтов в топ-10
SUPPLY_FULL = 10_000    # исполнителей на агрегаторах
INDEX_WEIGHTS = {"ads": 0.35, "relevant": 0.25, "main_pages": 0.15, "supply": 0.15, "providers": 0.10}


def domain_kind(domain: str) -> str:
    if _in(domain, SHOP_DOMAINS):  # раньше агрегаторов: market.yandex.ru — магазин, а не yandex.ru
        return "shop"
    if _in(domain, AGGREGATOR_DOMAINS):
        return "aggregator"
    if _in(domain, INFO_DOMAINS) or _in(domain, GOV_DOMAINS) or _GOV_PATTERN.search(domain) \
            or domain.endswith((".gov.ru", ".edu.ru")):
        return "info"
    return "provider"


def is_article(title: str, url: str) -> bool:
    """Информационная страница: раздел статей в адресе или «вопросный» заголовок без признаков продажи."""
    if _ARTICLE_PATH.search(urlparse(url).path):
        return True
    return bool(_ARTICLE_TITLE.search(title)) and not _COMMERCIAL_TITLE.search(title)


def _is_ad_network(url: str) -> bool:
    """Ссылки рекламной сети Яндекса, иногда попадающие в органику: не документ выдачи."""
    u = urlparse(url)
    return u.netloc.endswith("yandex.ru") and u.path.startswith(("/an/count", "/clck/"))


def _in(domain: str, domains: set[str]) -> bool:
    return domain in domains or any(domain.endswith("." + d) for d in domains)


def _to_int(raw: str) -> int:
    return int(re.sub(r"[ \u00a0]", "", raw))


def supply_counts(text: str, query_stems: tuple[str, ...] = ()) -> list[int]:
    """Числа исполнителей из сниппетов агрегаторов: «175 мастеров», «138 сантехников», «826 объявлений».

    Кроме общих слов («мастер», «специалист») подходит слово, начинающееся с основы из запроса.
    """
    found = [_to_int(m.group(1)) for m in _SUPPLY.finditer(text)]
    heads = tuple(s[:5] for s in query_stems if len(s) >= 4)
    if heads:
        for m in re.finditer(_NUMBER + r"([а-яё]+)", text, re.IGNORECASE):
            if m.group(2).lower().startswith(heads):
                found.append(_to_int(m.group(1)))
    return [n for n in found if 1 <= n <= 200_000]


def prices(text: str) -> list[int]:
    return [n for n in (_to_int(m.group(1)) for m in _PRICE.finditer(text)) if 100 <= n <= 10_000_000]


def competition_index(ads: int, relevant: int, main_pages: int, supply: int | None, providers: int) -> float:
    """0 — пусто, 100 — перегрето. Без данных о предложении его вес делится между остальными."""
    parts = {
        "ads": min(ads, ADS_FULL) / ADS_FULL,
        "relevant": min(relevant, 10) / 10,
        "main_pages": min(main_pages, MAIN_PAGES_FULL) / MAIN_PAGES_FULL,
        "providers": min(providers, 10) / 10,
    }
    if supply is not None:
        parts["supply"] = min(math.log10(1 + supply) / math.log10(1 + SUPPLY_FULL), 1.0)
    weight = sum(INDEX_WEIGHTS[k] for k in parts)
    return round(100 * sum(INDEX_WEIGHTS[k] * v for k, v in parts.items()) / weight, 1)


@dataclass
class Competition:
    ads: int
    providers: int
    aggregators: int
    info: int
    supply: int | None
    prices: list[int] = field(default_factory=list)
    found: int | None = None
    relevant: int = 0      # страниц исполнителей и агрегаторов в топ-10 с услугой в заголовке (не статей)
    main_pages: int = 0    # главные страницы сайтов исполнителей в топ-10 (профильные сайты)
    shops: int = 0         # интернет-магазины в топ-10: запрос скорее товарный
    articles: int = 0      # статьи и калькуляторы на сайтах исполнителей и агрегаторов
    commercial: int = 0    # страниц исполнителей и агрегаторов с признаками продажи услуги в заголовке
    products: int = 0      # документов с признаками продажи товара в заголовке («купить», «каталог»)

    @property
    def median_price(self) -> int | None:
        return int(statistics.median(self.prices)) if self.prices else None

    @property
    def index(self) -> float:
        return competition_index(self.ads, self.relevant, self.main_pages, self.supply, self.providers)


def _title_matches(title: str, stems: list[str]) -> bool:
    """Заголовок про эту услугу: есть все значимые слова, а у длинных запросов — хотя бы 2/3 из них
    (в заголовках часто опускают действие: «Автоматические ворота» вместо «Установка автоматических ворот»)."""
    if not stems:
        return False
    words = re.findall(r"[a-zа-я0-9]+", normalize_phrase(title))
    # Сравниваем по началу слова (до 6 букв): грубый стеммер не срезает все окончания
    # («автоматических» и «автоматические»).
    hits = sum(1 for s in stems if any(w.startswith(s[:6]) for w in words))
    need = len(stems) if len(stems) <= 2 else math.ceil(len(stems) * 2 / 3)
    return hits >= need


def _is_main_page(url: str) -> bool:
    return urlparse(url).path in ("", "/")


def competition_from_serp(serp: Serp, query: str = "") -> Competition:
    stems = [s for s in significant_stems(query, min_len=3)] if query else []
    docs = [d for d in serp.docs if not _is_ad_network(d.url)][:10]
    kinds = []
    for d in docs:
        kind = domain_kind(d.domain)
        if kind in ("provider", "aggregator", "shop") and is_article(d.title, d.url):
            kind = "article"
        kinds.append(kind)
    supply: list[int] = []
    found_prices: list[int] = []
    for doc, kind in zip(docs, kinds):
        text = f"{doc.title} {doc.text}"
        if kind == "aggregator":
            supply.extend(supply_counts(text, tuple(stems)))
        found_prices.extend(prices(text))
    for ad in serp.ads:
        found_prices.extend(prices(f"{ad.title} {ad.snippet}"))
    return Competition(
        ads=len(serp.ads), providers=kinds.count("provider"), aggregators=kinds.count("aggregator"),
        info=kinds.count("info"), supply=max(supply) if supply else None, prices=found_prices, found=serp.found,
        relevant=sum(1 for d, k in zip(docs, kinds) if k in ("provider", "aggregator")
                     and _title_matches(d.title, stems)),
        main_pages=sum(1 for d, k in zip(docs, kinds) if k == "provider" and _is_main_page(d.url)),
        shops=kinds.count("shop"), articles=kinds.count("article"),
        commercial=sum(1 for d, k in zip(docs, kinds) if k in ("provider", "aggregator") and _SERVICE_TITLE.search(d.title)),
        products=sum(1 for d in docs if _PRODUCT_TITLE.search(d.title)))
