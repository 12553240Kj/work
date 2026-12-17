from datetime import datetime, timezone

import pytest

from niche import report as rp
from niche.analysis import Competition
from niche.parse import WordstatHistory


def ts(year, month):
    return int(datetime(year, month, 1, tzinfo=timezone.utc).timestamp() * 1000)


def comp(ads=0, providers=5, aggregators=3, info=0, supply=None, prices=(), relevant=0, main_pages=0, shops=0,
         articles=0, commercial=5, products=0):
    return Competition(ads=ads, providers=providers, aggregators=aggregators, info=info, supply=supply,
                       prices=list(prices), relevant=relevant, main_pages=main_pages, shops=shops, articles=articles,
                       commercial=commercial, products=products)


def summary(index_ads=0, providers=5, supply=None, shops=0, info=0, aggregators=3, articles=0, commercial=5, products=0):
    return rp.summarize_competition([(comp(index_ads, providers, aggregators, info, supply, shops=shops,
                                           articles=articles, commercial=commercial, products=products), [], [])])


# --- хвосты и спрос ---

def test_phrase_index_finds_supersets_sorted():
    idx = rp.PhraseIndex({
        "ремонт кофемашин": 1000, "ремонт кофемашин delonghi": 300, "кофемашина купить": 900,
        "ремонт кофемашин своими руками": 200, "ремонт": 50000,
    })
    tails = idx.tails("ремонт кофемашин")
    assert [t for t, _ in tails] == ["ремонт кофемашин", "ремонт кофемашин delonghi", "ремонт кофемашин своими руками"]
    assert idx.tails("неизвестное слово") == []
    assert idx.tails("") == []


def test_estimate_demand_subtracts_info_and_keeps_commercial_tails():
    tails = [("ремонт кофемашин", 1000), ("ремонт кофемашин своими руками", 200),
             ("ремонт кофемашин своими руками видео", 50), ("ремонт кофемашин цена", 150)]
    d = rp.estimate_demand("ремонт кофемашин", 1000, tails)
    assert d.info == 200
    assert d.buyer == 800
    assert d.buyer_share == 0.8
    assert d.tails == [("ремонт кофемашин цена", 150)]


def test_estimate_demand_never_negative():
    d = rp.estimate_demand("x y", 10, [("x y своими руками", 500)])
    assert d.buyer == 0 and d.info == 10


# --- динамика ---

def history(values, start=(2024, 12)):
    months = []
    y, m = start
    for v in values:
        months.append((ts(y, m), v))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return WordstatHistory(total=values[-1], months=months)


def test_dynamics_trend_and_flat_season():
    d = rp.dynamics(history([100] * 12 + [150] * 12))
    assert d.start == "2024-12"
    assert d.trend == 0.5
    assert d.peak is None
    assert len(d.months) == 24


def test_dynamics_detects_summer_peak():
    # дек..ноя: пик в май–июл
    base = [50, 50, 50, 60, 80, 200, 220, 210, 90, 60, 50, 50]
    d = rp.dynamics(history(base + base))
    assert d.peak == "май–июл"
    assert d.trend == 0.0


def test_dynamics_peak_wraps_year():
    base = [300, 280, 260, 50, 50, 50, 50, 50, 50, 50, 50, 250]  # дек, янв, фев высокие; ноя тоже
    d = rp.dynamics(history(base + base))
    assert d.peak in {"дек–фев", "ноя–янв"}


def test_dynamics_requires_enough_months():
    assert rp.dynamics(history([1] * 6)) is None


# --- конкуренция ---

def test_summarize_takes_most_competitive_view():
    s = rp.summarize_competition([
        (comp(ads=0, providers=4, supply=100, prices=[1000], relevant=6, main_pages=1, info=3, articles=4), [], ["a.ru"]),
        (comp(ads=3, providers=6, supply=None, prices=[2000], relevant=8, main_pages=3, shops=1, info=1, articles=0),
         ["ad.ru", "ad2.ru"], ["a.ru", "b.ru"]),
    ])
    assert s.ads == 3
    assert s.providers == 6 and s.relevant == 8 and s.main_pages == 3
    assert s.info == 1 and s.articles == 0 and s.shops == 0  # справочные и товарные признаки — по минимуму
    assert s.supply == 100
    assert s.samples == 2
    assert s.ad_domains == ["ad.ru", "ad2.ru"]
    assert s.top_domains == ["a.ru", "b.ru"]
    assert s.prices == [1000, 2000]


def test_extra_sample_never_lowers_index():
    base = comp(ads=1, providers=5, relevant=6, main_pages=1, supply=300)
    quiet = comp(ads=0, providers=1, relevant=0, main_pages=0, supply=None)
    one = rp.summarize_competition([(base, [], [])])
    two = rp.summarize_competition([(base, [], []), (quiet, [], [])])
    assert two.index == one.index


def test_informational_base_query_rescued_by_commercial_sample():
    info = comp(ads=0, providers=1, aggregators=0, info=3, articles=6, commercial=0)
    commercial = comp(ads=2, providers=6, aggregators=2, info=0, articles=0, relevant=7)
    assert not rp.is_service_serp(rp.summarize_competition([(info, [], [])]))
    assert rp.is_service_serp(rp.summarize_competition([(info, [], []), (commercial, [], [])]))


def test_summarize_requires_samples():
    with pytest.raises(ValueError):
        rp.summarize_competition([])


# --- чек ---

def test_ticket_ignores_pennies_when_real_prices_exist():
    t = rp.ticket_from_prices([100, 150, 3000, 3500, 5000, 8000])
    assert t.typ == 4200 or t.typ == 4300  # медиана 3000/3500/5000/8000 = 4250 → округление до сотен
    assert t.min <= t.typ <= t.max
    assert 100 not in t.samples


def test_ticket_needs_enough_samples():
    assert rp.ticket_from_prices([5000]) is None
    assert rp.ticket_from_prices([]) is None


@pytest.mark.parametrize("value,expected", [(123, 100), (980, 1000), (4250, 4200), (12345, 12000), (154000, 150000), (10, 50)])
def test_round_price(value, expected):
    assert rp.round_price(value) == expected


# --- классификация ---

def test_service_detection():
    assert rp.is_service_serp(summary(providers=5, aggregators=3))
    assert not rp.is_service_serp(summary(providers=5, shops=4))
    assert rp.is_service_serp(summary(providers=3, aggregators=2, shops=3))  # смешанная выдача — ещё услуга
    assert not rp.is_service_serp(summary(providers=2, aggregators=1))
    assert not rp.is_service_serp(summary(providers=2, aggregators=2, info=6))
    # статьи на сайтах исполнителей вместе со справочниками: выдача информационная
    assert not rp.is_service_serp(summary(providers=4, aggregators=0, info=2, articles=4))
    assert rp.is_service_serp(summary(providers=4, aggregators=0, info=1, articles=4))
    # в топе почти никто не продаёт услугу (фильмы, термины) — не рынок услуг
    assert not rp.is_service_serp(summary(providers=8, aggregators=2, commercial=2))
    # заголовки «купить», «каталог» — товарный запрос
    assert not rp.is_service_serp(summary(providers=8, aggregators=2, commercial=6, products=4))
    assert rp.is_service_serp(summary(providers=8, aggregators=2, commercial=6, products=3))


def low_comp():
    return rp.CompetitionSummary(index=20, ads=0, providers=3, aggregators=3, info=0, shops=0, supply=50, samples=2)


def with_index(i):
    s = low_comp()
    s.index = i
    return s


def test_classify_rules():
    assert rp.classify(1000, with_index(30), 3000) == "diamond"
    assert rp.classify(1000, with_index(rp.DIAMOND_MAX_COMPETITION), rp.DIAMOND_MIN_TICKET) == "diamond"
    assert rp.classify(1000, with_index(30), 1000) == "watch"          # дешёвый чек
    assert rp.classify(1000, with_index(30), 2500) == "watch"          # ниже 3 000 ₽ — мало маржи
    assert rp.classify(100, with_index(38), 50000) == "check"          # мало спроса, дорогой заказ
    assert rp.classify(100, with_index(38), 5000) == "watch"
    assert rp.classify(1000, with_index(rp.DIAMOND_MAX_COMPETITION + 1), 5000) == "watch"
    assert rp.classify(100, with_index(rp.CHECK_MAX_COMPETITION + 1), 50000) == "watch"
    assert rp.classify(100, with_index(rp.WATCH_MAX_COMPETITION + 1), 50000) == "crowded"
    assert rp.classify(5000, with_index(80), 5000) == "crowded"
    assert rp.classify(10, with_index(10), 50000) == "other"           # данных мало
    assert rp.classify(5000, with_index(10), 5000, service=False) == "other"
    assert rp.classify(1000, with_index(30), None) == "watch"          # без цены бриллиантом не назовём


def test_score_rewards_money_and_low_competition():
    assert rp.score(1000, 20, 5000) > rp.score(1000, 60, 5000)
    assert rp.score(5000, 30, 5000) > rp.score(500, 30, 5000)
    assert rp.score(1000, 100, 5000) == 0
    assert 0 <= rp.score(10**7, 0, 10**6) <= 100
    assert rp.score(1000, 30, None) > 0


def test_money():
    assert rp.money(1000, 3000) == 300000
    assert rp.money(1000, None) is None


def test_slug_is_ascii_and_stable():
    assert rp.slug("Ремонт кофемашин") == "remont-kofemasin"
    assert rp.slug("Химчистка ёлок!") == "himcistka-elok"
    assert rp.slug("???") == "n"


def test_thresholds_are_ordered():
    """Классы вложены: бриллиант строже «тихого чека», тот строже «на заметку»."""
    assert rp.DIAMOND_MAX_COMPETITION <= rp.CHECK_MAX_COMPETITION <= rp.WATCH_MAX_COMPETITION
    assert rp.CHECK_MIN_BUYER <= rp.DIAMOND_MIN_BUYER
    assert rp.DIAMOND_MIN_TICKET <= rp.CHECK_MIN_TICKET
    assert rp.MIN_BUYER <= rp.CHECK_MIN_BUYER
