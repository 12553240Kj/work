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
    ("dzen.ru", "info"), ("nalog.gov.ru", "info"), ("topcoff.ru", "provider"), ("ozon.ru", "shop"),
    ("msk.leroymerlin.ru", "shop"), ("gosuslugi.ru", "info"), ("mos.ru", "info"), ("47.gbmse.ru", "info"),
    ("utp.rossetimr.ru", "info"), ("mintrud.gov.ru", "info"), ("clients.rosseti-sz.ru", "info"),
    ("governor-shop.ru", "provider"),
])
def test_domain_kind(domain, kind):
    assert an.domain_kind(domain) == kind


@pytest.mark.parametrize("text,expected", [
    ("Ремонт кофемашины в Москве: 175 мастеров по", [175]),
    ("826 объявлений об услугах", [826]),
    ("1 204 специалиста с отзывами", [1204]),
    ("12 лет опыта", []),
    ("9795 фрилансеров, 194 отзыва", [9795]),
])
def test_supply_counts(text, expected):
    assert an.supply_counts(text) == expected


def test_supply_counts_uses_query_stems():
    title = "Сантехник в Москве: 138 сантехников со средним рейтингом"
    assert an.supply_counts(title) == []
    assert an.supply_counts(title, ("сантехник",)) == [138]
    assert an.supply_counts("180 фотографов", ("фотограф",)) == [180]
    assert an.supply_counts("12 отзывов", ("фотограф",)) == []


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


def make_serp(ads, domains, texts=None, titles=None, urls=None):
    texts = texts or [""] * len(domains)
    titles = titles or [""] * len(domains)
    urls = urls or [f"https://{d}/page" for d in domains]
    return Serp(found=1000, ads=[Ad("topads", f"ad{i}.ru", "", "") for i in range(ads)],
                docs=[Doc(i + 1, d, u, ti, t) for i, (d, u, ti, t) in enumerate(zip(domains, urls, titles, texts))])


HOT = ["a.ru", "b.ru", "c.ru", "d.ru", "e.ru", "f.ru", "g.ru", "h.ru", "avito.ru", "i.ru"]


def test_competition_hot_niche():
    serp = make_serp(6, HOT, texts=[""] * 8 + ["2 500 объявлений", ""],
                     titles=["Ремонт кофемашин в Москве"] * 10, urls=[f"https://{d}/" for d in HOT])
    c = an.competition_from_serp(serp, "ремонт кофемашин цена")
    assert c.providers == 9 and c.aggregators == 1 and c.supply == 2500
    assert c.relevant == 10 and c.main_pages == 5 + 4  # корни всех 9 сайтов исполнителей
    assert c.index >= 95


def test_competition_quiet_niche():
    serp = make_serp(0, ["avito.ru", "profi.ru", "dzen.ru", "youtube.com", "x.ru"],
                     ["12 объявлений", "3 мастера", "", "", ""],
                     titles=["Ремонт кофемашин", "", "Как починить кофемашину", "", "Бытовая техника"])
    c = an.competition_from_serp(serp, "ремонт кофемашин")
    assert c.providers == 1 and c.supply == 12 and c.info == 2 and c.relevant == 1 and c.main_pages == 0
    assert c.index < 20


def test_relevance_tolerates_missing_action_word_in_long_queries():
    serp = make_serp(0, ["a.ru", "b.ru", "c.ru"],
                     titles=["Автоматические ворота под ключ", "Ворота", "Ремонт кофемашин"])
    assert an.competition_from_serp(serp, "установка автоматических ворот").relevant == 1
    # у коротких запросов нужны все слова
    assert an.competition_from_serp(serp, "ремонт ворот").relevant == 0


def test_relevance_ignores_modifiers_and_needs_query():
    serp = make_serp(0, ["a.ru"], titles=["Химчистка ковров на дому"])
    assert an.competition_from_serp(serp, "химчистка ковров москва недорого").relevant == 1
    assert an.competition_from_serp(serp).relevant == 0


def test_competition_index_formula():
    assert an.competition_index(0, 0, 0, 0, 0) == 0
    assert an.competition_index(9, 10, 9, 10**6, 10) == 100
    # без предложения вес 0.15 перераспределяется на остальные компоненты
    expected = 100 * (0.35 * 0.5 + 0.25 * 0.2 + 0.15 * 0.2 + 0.10 * 0.2) / 0.85
    assert an.competition_index(2, 2, 1, None, 2) == pytest.approx(expected, abs=0.1)
    assert an.competition_index(1, 5, 1, 100, 5) < an.competition_index(3, 5, 1, 100, 5)


def test_shops_counted():
    c = an.competition_from_serp(make_serp(0, ["ozon.ru", "market.yandex.ru", "a.ru"]))
    assert c.shops == 2 and c.providers == 1


def test_prices_from_ads_and_docs():
    serp = Serp(found=1, ads=[Ad("topads", "a.ru", "от 1 500 ₽", "")],
                docs=[Doc(1, "b.ru", "", "", "цены от 2500 руб.")])
    c = an.competition_from_serp(serp)
    assert sorted(c.prices) == [1500, 2500] and c.median_price == 2000


def test_empty_serp_competition():
    c = an.competition_from_serp(Serp(found=0, empty=True))
    assert c.ads == 0 and c.providers == 0 and c.index == 0


@pytest.mark.parametrize("title,url,expected", [
    ("Ремонт кофемашин", "https://a.ru/", False),
    ("Ремонт кофемашин в Москве", "https://a.ru/blog/remont", True),
    ("Шугаринг", "https://a.ru/stati/shugaring/", True),
    ("Шугаринг: что это такое и как проходит процедура", "https://a.ru/uslugi/shugaring/", True),
    ("Сахарная эпиляция в Москве - низкая цена", "https://a.ru/depilyatsiya/", False),
    ("Капельница на дому в Москве – цена вызова медсестры", "https://a.ru/services/kapelnica/", False),
    ("Калькулятор растаможки автомобилей", "https://calcus.ru/rastamozhka-auto", True),
    ("Как заказать ремонт кофемашины в Москве", "https://a.ru/remont/", False),
    ("Услуги блогеров", "https://a.ru/blogger-services/", False),  # раздел должен совпасть целиком
    ("Таможенный калькулятор", "https://drom.ru/world/calculator/", True),
    ("Таможенная пошлина на автомобиль", "https://banki.ru/wikibank/poshlina/", True),
])
def test_is_article(title, url, expected):
    assert an.is_article(title, url) is expected


def test_articles_are_not_competitors():
    domains = ["a.ru", "b.ru", "avito.ru", "c.ru"]
    titles = ["Шугаринг: что это такое", "Шугаринг в Москве — цены", "Шугаринг в Москве: 135 мастеров",
              "Шугаринг"]
    urls = ["https://a.ru/uslugi/", "https://b.ru/", "https://avito.ru/moskva/shugaring", "https://c.ru/blog/x"]
    c = an.competition_from_serp(make_serp(0, domains, titles=titles, urls=urls), "шугаринг")
    assert c.articles == 2 and c.providers == 1 and c.aggregators == 1
    assert c.relevant == 2 and c.main_pages == 1


def test_info_sites_do_not_count_as_relevant():
    serp = make_serp(0, ["ru.wikipedia.org", "gosuslugi.ru", "a.ru"], titles=["Растаможка автомобиля"] * 3)
    c = an.competition_from_serp(serp, "растаможка автомобиля")
    assert c.info == 2 and c.relevant == 1


def test_ad_network_links_are_skipped():
    domains = ["yandex.ru"] + [f"s{i}.ru" for i in range(10)]
    urls = ["https://yandex.ru/an/count/WuOejI"] + [f"https://s{i}.ru/" for i in range(10)]
    c = an.competition_from_serp(make_serp(0, domains, titles=["Ремонт"] * 11, urls=urls), "ремонт")
    assert c.aggregators == 0 and c.providers == 10 and c.relevant == 10


def test_shop_journal_is_article_not_shop():
    serp = make_serp(0, ["journal.citilink.ru", "ozon.ru"], titles=["Генеральная уборка: как убраться", "Швабра"],
                     urls=["https://journal.citilink.ru/articles/uborka", "https://ozon.ru/product/1"])
    c = an.competition_from_serp(serp, "уборка квартир")
    assert c.articles == 1 and c.shops == 1


def test_commercial_and_product_titles_counted():
    domains = ["a.ru", "b.ru", "c.ru", "d.ru", "e.ru"]
    titles = ["Ремонт кофемашин в Москве — цены", "Вызов мастера на дом", "Кофемашины — купить в интернет-магазине",
              "Ремонт кофемашин: как это работает?", "Каталог кофемашин в наличии"]
    urls = ["https://a.ru/", "https://b.ru/remont", "https://c.ru/catalog", "https://d.ru/blog/x", "https://e.ru/k"]
    c = an.competition_from_serp(make_serp(0, domains, titles=titles, urls=urls), "ремонт кофемашин")
    assert c.commercial == 2  # статья d.ru и товарные страницы не в счёт; c.ru — «интернет-магазин» без услуги
    assert c.products == 2


def test_product_words_need_whole_words():
    serp = make_serp(0, ["a.ru"], titles=["Регистрация товарного знака под ключ"])
    c = an.competition_from_serp(serp, "регистрация товарного знака")
    assert c.products == 0 and c.commercial == 1
