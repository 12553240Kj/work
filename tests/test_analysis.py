import pytest

from niche import analysis as an
from niche.parse import Ad, Doc, Serp, WordstatWords


def test_nested_sum_skips_contained_phrases():
    phrases = [("ремонт своими руками", 100), ("ремонт своими руками видео", 40), ("как ремонт", 30)]
    assert an.nested_sum(phrases) == 130


def test_nested_sum_empty():
    assert an.nested_sum([]) == 0


def test_demand_excludes_informational_tail():
    w = WordstatWords("ремонт кофемашин", 1000, [
        ("ремонт кофемашин", 1000),
        ("ремонт кофемашин своими руками", 150),
        ("ремонт кофемашин своими руками видео", 50),
        ("ремонт кофемашин цена", 120),
        ("ремонт кофемашин в москве", 200),
        ("ремонт кофемашин вакансии", 30),
    ], [])
    d = an.demand_from_wordstat(w)
    assert d.total == 1000 and d.info == 180 and d.buyer == 820
    assert d.commercial_explicit == 320
    assert d.buyer_share == pytest.approx(0.82)


def test_marker_inside_seed_is_not_info():
    w = WordstatWords("курсы массажа", 500, [("курсы массажа", 500), ("курсы массажа цена", 100)], [])
    d = an.demand_from_wordstat(w)
    assert d.info == 0 and d.buyer == 500


def test_info_cannot_exceed_total():
    w = WordstatWords("x", 10, [("как x", 50)], [])
    assert an.demand_from_wordstat(w).buyer == 0


def test_zero_total():
    d = an.demand_from_wordstat(WordstatWords("x", None, [], []))
    assert d.total == 0 and d.buyer_share == 0.0


@pytest.mark.parametrize("domain,kind", [
    ("avito.ru", "aggregator"), ("uslugi.yandex.ru", "aggregator"), ("spb.zoon.ru", "aggregator"),
    ("dzen.ru", "info"), ("nalog.gov.ru", "info"), ("topcoff.ru", "provider"),
])
def test_domain_kind(domain, kind):
    assert an.domain_kind(domain) == kind


@pytest.mark.parametrize("text,expected", [
    ("Ремонт кофемашины в Москве: 175 мастеров по", [175]),
    ("826 объявлений об услугах", [826]),
    ("1 204 специалиста с отзывами", [1204]),
    ("12 лет опыта", []),
])
def test_supply_counts(text, expected):
    assert an.supply_counts(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("Перетяжка мягкой мебели от 6200 руб.", [6200]),
    ("по цене от 3100 р. Перетяжка", [3100]),
    ("от 3 500 ₽ за кресло", [3500]),
    ("средняя цена 956 руб., скидка 15%", [956]),
    ("гарантия 3 года, 12 специалистов", []),
    ("от 50 руб", []),
])
def test_prices(text, expected):
    assert an.prices(text) == expected


def make_serp(ads, domains, texts=None):
    texts = texts or [""] * len(domains)
    return Serp(found=1000, ads=[Ad("topads", f"ad{i}.ru", "", "") for i in range(ads)],
                docs=[Doc(i + 1, d, "", "", t) for i, (d, t) in enumerate(zip(domains, texts))])


def test_competition_hot_niche():
    serp = make_serp(6, ["a.ru", "b.ru", "c.ru", "d.ru", "e.ru", "f.ru", "g.ru", "h.ru", "avito.ru", "i.ru"],
                     [""] * 8 + ["2 500 объявлений", ""])
    c = an.competition_from_serp(serp)
    assert c.providers == 9 and c.aggregators == 1 and c.supply == 2500
    assert c.index >= 90


def test_competition_quiet_niche():
    serp = make_serp(0, ["avito.ru", "profi.ru", "dzen.ru", "youtube.com", "x.ru"],
                     ["12 объявлений", "3 мастера", "", "", ""])
    c = an.competition_from_serp(serp)
    assert c.providers == 1 and c.supply == 12 and c.info == 2
    assert c.index < 25


def test_competition_without_supply_renormalizes():
    c = an.competition_from_serp(make_serp(3, ["a.ru", "b.ru"]))
    assert c.supply is None
    assert c.index == pytest.approx(100 * (0.4 * 0.5 + 0.35 * 0.2) / 0.75, abs=0.1)


def test_prices_from_ads_and_docs():
    serp = Serp(found=1, ads=[Ad("topads", "a.ru", "от 1 500 ₽", "")],
                docs=[Doc(1, "b.ru", "", "", "цены от 2500 руб.")])
    c = an.competition_from_serp(serp)
    assert sorted(c.prices) == [1500, 2500] and c.median_price == 2000


def test_empty_serp_competition():
    c = an.competition_from_serp(Serp(found=0, empty=True))
    assert c.ads == 0 and c.providers == 0 and c.index == 0
