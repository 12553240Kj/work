import pytest

from niche import discover as dc


@pytest.mark.parametrize("word,expected", [
    ("кофемашин", "кофемашин"), ("кофемашины", "кофемашин"), ("диванов", "диван"), ("дивана", "диван"),
    ("ремонт", "ремонт"), ("мебели", "мебел"), ("ковров", "ковр"), ("кот", "кот"),
])
def test_stem(word, expected):
    assert dc.stem(word) == expected


def test_niche_key_merges_variants():
    a = dc.niche_key("ремонт кофемашин в москве недорого")
    b = dc.niche_key("Ремонт кофемашины цена")
    c = dc.niche_key("кофемашин ремонт")
    assert a == b == c == "кофемашин ремонт"
    assert dc.niche_key("химчистка дивана на дому") == dc.niche_key("химчистка диванов")


def test_niche_key_keeps_meaningful_words():
    assert dc.niche_key("ремонт кофемашин delonghi") != dc.niche_key("ремонт кофемашин")


@pytest.mark.parametrize("phrase,expected", [
    ("ремонт кофемашин", True), ("химчистка ковров", True), ("юрист по разводам", True),
    ("кофемашина delonghi", False), ("как варить кофе", False),
])
def test_is_service_like(phrase, expected):
    assert dc.is_service_like(phrase) is expected


@pytest.mark.parametrize("phrase,expected", [
    ("ремонт кофемашин своими руками", True), ("купить кофемашину", True), ("ремонт кофемашин спб", True),
    ("вакансии сантехник", True), ("ремонт кофемашин", False), ("ремонт кофемашин в москве", False),
    ("ремонт кофемашин бу", True), ("бурение скважин", False),
    ("бесплатная консультация юриста", True), ("эротический массаж", True), ("чем заменить", True),
    ("перевод с английского на русский", True), ("перевод документов", False), ("массажер для шеи", True),
    ("день юриста", False), ("the перевод", True), ("перевод документов с нотариальным заверением", False),
    ("доставка еды", True), ("заказать пиццу с доставкой", True), ("с годовщиной свадьбы", True),
    ("часы ремонта в будни", True), ("ремонт часов", False), ("ии для создания", True),
    ("установка window", True), ("средство для чистки посудомоечных машин", True), ("доставка грузов", False),
    ("телохранители 1 сезон 1 серия", True), ("сдэк доставка", True),
])
def test_is_excluded(phrase, expected):
    assert dc.is_excluded(phrase) is expected


def test_collect_candidates_groups_and_filters():
    items = [
        ("ремонт кофемашин", 13885, "ремонт кофемашин", "04"),
        ("ремонт кофемашин в москве", 2052, "ремонт кофемашин", "04"),
        ("ремонт кофемашины своими руками", 900, "ремонт кофемашин", "04"),
        ("химчистка ковров", 5000, "химчистка", "12"),
        ("химчистка ковров на дому", 800, "химчистка ковров", "12"),
        ("кофемашина delonghi", 9000, "ремонт кофемашин", "04"),
        ("ремонт пылесосов", 50, "ремонт", "04"),
        ("доставка", 1_000_000, "доставка", "00"),
    ]
    pool = dc.collect_candidates(items, min_value=100)
    assert set(pool) == {"кофемашин ремонт", "ковр химчистк"}
    assert pool["кофемашин ремонт"].value == 13885 and pool["кофемашин ремонт"].phrase == "ремонт кофемашин"
    assert pool["ковр химчистк"].sources == {"химчистка", "химчистка ковров"}
    assert pool["ковр химчистк"].spheres == {"12"}


def test_single_word_keys_allowed_when_requested():
    pool = dc.collect_candidates([("арборист", 900, "арборист", "13")], min_key_words=1)
    assert "арборист" not in pool  # «арборист» не содержит основы услуги из списка
    pool = dc.collect_candidates([("ремонт", 900, "ремонт", "13")], min_key_words=1)
    assert set(pool) == {"ремонт"}
