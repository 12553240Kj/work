"""Разбор ответов xmlriver: Wordstat (слова и динамика) и выдача Яндекса."""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")


def normalize_phrase(text: str) -> str:
    return _SPACES.sub(" ", text.lower().replace("ё", "е")).strip()


def word_set(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-zа-я0-9]+", normalize_phrase(text)))


def clean_text(text: str | None) -> str:
    """Убирает процентное кодирование, HTML-теги и сущности из заголовков и сниппетов."""
    if not text:
        return ""
    if "%3C" in text or "%3c" in text:
        text = urllib.parse.unquote(text)
    text = html.unescape(_TAG.sub("", text))
    return _SPACES.sub(" ", text).strip()


def domain_of(url: str) -> str:
    netloc = urllib.parse.urlparse(url if "://" in url else "http://" + url).netloc.lower()
    netloc = netloc.split("@")[-1].split(":")[0]
    for prefix in ("www.", "m.", "msk.", "moscow."):
        if netloc.startswith(prefix) and netloc.count(".") >= 2:
            netloc = netloc[len(prefix):]
    return netloc


@dataclass
class WordstatWords:
    query: str
    total: int | None
    popular: list[tuple[str, int]]
    associations: list[tuple[str, int]]


def _pairs(items) -> list[tuple[str, int]]:
    result = []
    for item in items or []:
        text = normalize_phrase(str(item.get("text", "")))
        try:
            value = int(str(item.get("value", "0")).replace(" ", ""))
        except ValueError:
            continue
        if text:
            result.append((text, value))
    return result


def parse_wordstat_words(query: str, body: str | bytes) -> WordstatWords:
    data = json.loads(body)
    popular = _pairs(data.get("popular"))
    associations = _pairs(data.get("associations"))
    target = word_set(query)
    exact = [v for t, v in popular if word_set(t) == target]
    total = max(exact) if exact else (max((v for _, v in popular), default=None))
    return WordstatWords(query=normalize_phrase(query), total=total, popular=popular, associations=associations)


@dataclass
class WordstatHistory:
    total: int | None
    months: list[tuple[int, int]]  # (startTimestamp в мс, частота)


def parse_wordstat_history(body: str | bytes) -> WordstatHistory:
    data = json.loads(body)
    rows = ((data.get("graph") or {}).get("tableData")) or []
    months = []
    for row in rows:
        try:
            months.append((int(row["startTimestamp"]), int(str(row["absoluteValue"]).replace(" ", ""))))
        except (KeyError, ValueError, TypeError):
            continue
    total = data.get("totalValue")
    return WordstatHistory(total=int(total) if total is not None else None, months=months)


@dataclass
class Ad:
    block: str
    domain: str
    title: str
    snippet: str


@dataclass
class Doc:
    position: int
    domain: str
    url: str
    title: str
    text: str


@dataclass
class Serp:
    found: int | None
    ads: list[Ad] = field(default_factory=list)
    docs: list[Doc] = field(default_factory=list)
    empty: bool = False


def parse_serp(body: str | bytes) -> Serp:
    root = ET.fromstring(body)
    response = root.find("response") if root.tag != "response" else root
    if response is None:
        raise ValueError("no <response> element")
    error = response.find("error")
    if error is not None and error.get("code") == "15":
        return Serp(found=0, empty=True)
    found_text = response.findtext("found")
    found = int(found_text) if found_text and found_text.strip().isdigit() else None
    serp = Serp(found=found)
    for block in ("topads", "bottomads"):
        for q in response.findall(f"{block}/query"):
            serp.ads.append(Ad(block=block, domain=domain_of(q.findtext("url") or ""),
                               title=clean_text(q.findtext("title")), snippet=clean_text(q.findtext("snippet"))))
    position = 0
    for group in response.iter("group"):
        doc = group.find("doc")
        if doc is None:
            continue
        position += 1
        url = doc.findtext("url") or ""
        passages = " ".join(clean_text(p.text) for p in doc.findall("passages/passage"))
        serp.docs.append(Doc(position=position, domain=domain_of(url), url=url,
                             title=clean_text(doc.findtext("title")), text=passages))
    return serp
