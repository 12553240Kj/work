import json

import pytest

from niche import parse

WORDS = json.dumps({
    "associations": [{"isAssociations": True, "value": "240", "text": "как варить кофе"},
                     {"isAssociations": True, "value": "x", "text": "битое значение"}],
    "popular": [{"isAssociations": False, "value": "13885", "text": "Ремонт  кофемашин"},
                {"isAssociations": False, "value": "2052", "text": "ремонт кофемашин в москве"},
                {"isAssociations": False, "value": "0", "text": "ремонт кофемашин крупс"}],
}, ensure_ascii=False)

HISTORY = json.dumps({"graph": {"tableData": [
    {"startTimestamp": 1733011200000, "absoluteValue": "19278", "text": "декабрь 2024"},
    {"startTimestamp": 1735689600000, "absoluteValue": "15427", "text": "январь 2025"},
    {"startTimestamp": "bad", "absoluteValue": "1"},
]}, "totalValue": 13885}, ensure_ascii=False)

SERP = """<?xml version="1.0" encoding="utf-8"?>
<yandexsearch version="1.0"><response date="20261217T075915">
<found priority="all">606000</found>
<advcount>2</advcount>
<topads>
 <query><url>http://fix-coffee.ru</url><title>Мастер по %3Cb%3Eремонту%3C/b%3E</title><snippet>От 1&amp;nbsp;500 ₽ %3Cb%3Eгарантия%3C/b%3E</snippet></query>
</topads>
<bottomads><query><url>https://www.other.ru/x</url><title>Другая</title><snippet>Текст</snippet></query></bottomads>
<results><grouping><page>0</page>
 <group><doccount>1</doccount><doc><url>https://www.avito.ru/moskva/uslugi</url><title>ремонт &amp; чистка</title>
   <passages><passage>826 объявлений об услугах</passage></passages><contenttype>organic</contenttype></doc></group>
 <group><doccount>1</doccount><doc><url>https://topcoff.ru/</url><title>Ремонт кофемашин</title>
   <passages><passage>Цены от 990 руб.</passage><passage>Выезд</passage></passages></doc></group>
</grouping></results>
</response></yandexsearch>"""


def test_normalize_and_word_set():
    assert parse.normalize_phrase("  Ремонт   Ёлок ") == "ремонт елок"
    assert parse.word_set("ремонт кофемашин в Москве") == frozenset({"ремонт", "кофемашин", "в", "москве"})


@pytest.mark.parametrize("raw,expected", [
    ("%3Cb%3EРемонт%3C/b%3E кофе", "Ремонт кофе"),
    ("a &amp; b<br/>c", "a & bc"),
    (None, ""),
    ("скидка 15%", "скидка 15%"),
])
def test_clean_text(raw, expected):
    assert parse.clean_text(raw) == expected


@pytest.mark.parametrize("url,expected", [
    ("https://www.avito.ru/moskva", "avito.ru"),
    ("http://msk.coffee-rescue.ru", "coffee-rescue.ru"),
    ("https://m.avito.ru/x", "avito.ru"),
    ("koferem.com", "koferem.com"),
    ("https://uslugi.yandex.ru/213-moscow", "uslugi.yandex.ru"),
    ("https://m.ru/", "m.ru"),
])
def test_domain_of(url, expected):
    assert parse.domain_of(url) == expected


def test_parse_wordstat_words():
    w = parse.parse_wordstat_words("ремонт кофемашин", WORDS)
    assert w.total == 13885
    assert w.popular[0] == ("ремонт кофемашин", 13885)
    assert w.associations == [("как варить кофе", 240)]


def test_total_falls_back_to_max_when_query_missing():
    body = json.dumps({"popular": [{"value": "50", "text": "a b"}, {"value": "70", "text": "a c"}]})
    assert parse.parse_wordstat_words("zzz", body).total == 70


def test_empty_wordstat():
    w = parse.parse_wordstat_words("x", "{}")
    assert w.total is None and w.popular == [] and w.associations == []


def test_parse_history():
    h = parse.parse_wordstat_history(HISTORY)
    assert h.total == 13885
    assert h.months == [(1733011200000, 19278), (1735689600000, 15427)]


def test_parse_serp():
    s = parse.parse_serp(SERP)
    assert s.found == 606000 and not s.empty
    assert [(a.block, a.domain) for a in s.ads] == [("topads", "fix-coffee.ru"), ("bottomads", "other.ru")]
    assert s.ads[0].title == "Мастер по ремонту"
    assert "1 500 ₽" in s.ads[0].snippet.replace("\xa0", " ")
    assert [(d.position, d.domain) for d in s.docs] == [(1, "avito.ru"), (2, "topcoff.ru")]
    assert s.docs[0].title == "ремонт & чистка"
    assert s.docs[1].text == "Цены от 990 руб. Выезд"


def test_parse_empty_serp():
    body = '<yandexsearch><response><error code="15">Искомая комбинация слов нигде не встречается</error></response></yandexsearch>'
    s = parse.parse_serp(body)
    assert s.empty and s.found == 0 and s.docs == []


def test_parse_serp_without_response():
    with pytest.raises(ValueError):
        parse.parse_serp("<yandexsearch/>")
