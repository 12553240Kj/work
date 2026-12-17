"""Клиент xmlriver.com: Wordstat (новый) и выдача Яндекса.

Сеть подключается через fetch-функцию (url -> (http_status, body)), чтобы клиент
тестировался без интернета. Ошибки API классифицируются по кодам из документации:
https://xmlriver.com/apiwordstatnew/apiwn-errors/
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Callable

BASE_URL = "https://xmlriver.com"
ENDPOINTS = {
    "wordstat_words": "/wordstat/new/json",
    "wordstat_history": "/wordstat/new/json",
    "serp": "/search_yandex/xml",
}
DEFAULT_PARAMS = {
    "wordstat_words": {"regions": "213", "pagetype": "words"},
    "wordstat_history": {"regions": "213", "pagetype": "history"},
    "serp": {"lr": "213", "groupby": "10", "domain": "ru", "lang": "ru", "device": "desktop"},
}
BALANCE_PATH = "/api/get_balance/"

# Временные ошибки: повторяем с паузой. 101 — техработы, 110 и 111 — нет свободных каналов,
# 115 — превышен лимит потоков, 500 — Wordstat не ответил.
RETRYABLE_CODES = {101, 110, 111, 115, 500}
# 15 — у Яндекса нет результатов по запросу: это валидный пустой ответ, а не сбой.
EMPTY_RESULT_CODES = {15}
INSUFFICIENT_BALANCE = 200

Fetch = Callable[[str], "tuple[int, bytes]"]


class XmlRiverError(Exception):
    def __init__(self, code: int | None, message: str, retryable: bool):
        super().__init__(f"xmlriver error {code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class Task:
    kind: str
    query: str
    params: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in ENDPOINTS:
            raise ValueError(f"unknown task kind: {self.kind}")
        if not self.query.strip():
            raise ValueError("empty query")

    @property
    def key(self) -> str:
        canonical = json.dumps([self.kind, self.query, sorted(self.params.items())], ensure_ascii=False)
        return hashlib.sha1(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {"kind": self.kind, "query": self.query, "params": dict(self.params)}

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        return cls(kind=data["kind"], query=data["query"], params=dict(data.get("params") or {}))


def build_url(task: Task, user: str, key: str) -> str:
    params = {"user": user, "key": key, **DEFAULT_PARAMS[task.kind], **task.params, "query": task.query}
    # urlencode кодирует «&» в запросе как %26, как того требует документация.
    return BASE_URL + ENDPOINTS[task.kind] + "?" + urllib.parse.urlencode(params)


def extract_error(body: bytes) -> tuple[int | None, str] | None:
    """Возвращает (код, текст), если ответ — ошибка API, иначе None."""
    text = body.lstrip()
    if text.startswith((b"{", b"[")):
        try:
            data = json.loads(body)
        except ValueError:
            return None, "malformed json"
        if isinstance(data, dict) and "error" in data:
            err = data["error"]
            code = data.get("code")
            message = err
            if isinstance(err, dict):
                code = err.get("code", code)
                message = err.get("message") or err.get("text") or json.dumps(err, ensure_ascii=False)
            return _to_int(code) or _first_int(str(message)), str(message)
        return None
    if text[:15].lower().startswith((b"<!doctype html", b"<html")):
        # raw=page: полная HTML-страница Яндекса; неполная страница бесплатна и требует перезапроса.
        return None if b"</html>" in body[-4096:].lower() else (500, "incomplete html page")
    if text.startswith(b"<"):
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            return None, "malformed xml"
        node = root if root.tag == "error" else root.find(".//error")
        if node is not None:
            return _to_int(node.get("code")) or _first_int(node.text or ""), (node.text or "").strip()
        return None
    if not text:
        return None, "empty body"
    return None, "unexpected body"


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _first_int(text: str) -> int | None:
    match = re.search(r"\b(\d{1,3})\b", text)
    return int(match.group(1)) if match else None


def default_fetch(url: str, timeout: float = 180.0) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "niche-research/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""


def parse_balance(body: bytes) -> float:
    match = re.search(r"-?\d+(?:[.,]\d+)?", body.decode("utf-8", "replace"))
    if not match:
        raise ValueError("balance not found in response")
    return float(match.group(0).replace(",", "."))


class Client:
    def __init__(self, user: str, key: str, fetch: Fetch = default_fetch,
                 sleep: Callable[[float], None] = time.sleep, max_attempts: int = 6):
        if not user or not key:
            raise ValueError("XMLRIVER_USER and XMLRIVER_KEY must be set")
        self.user, self.key = user, key
        self.fetch_fn, self.sleep, self.max_attempts = fetch, sleep, max_attempts

    def balance(self) -> float:
        url = BASE_URL + BALANCE_PATH + "?" + urllib.parse.urlencode({"user": self.user, "key": self.key})
        status, body = self._fetch_with_network_retries(url)
        if status != 200:
            raise XmlRiverError(None, f"balance http {status}", retryable=False)
        return parse_balance(body)

    def fetch(self, task: Task) -> bytes:
        """Возвращает тело успешного ответа или бросает XmlRiverError."""
        url = build_url(task, self.user, self.key)
        last: XmlRiverError | None = None
        for attempt in range(self.max_attempts):
            status, body = self._fetch_with_network_retries(url)
            if status == 429:
                # Сервис блокирует сбор на 10 минут при частых ошибках 110.
                last = XmlRiverError(429, "temporarily blocked", retryable=True)
                self.sleep(600)
                continue
            if status >= 500:
                last = XmlRiverError(500, f"http {status}", retryable=True)
                self.sleep(5 * (attempt + 1))
                continue
            error = extract_error(body)
            if error is None:
                return body
            code, message = error
            if code in EMPTY_RESULT_CODES:
                return body
            if code in RETRYABLE_CODES:
                last = XmlRiverError(code, message, retryable=True)
                self.sleep(self._retry_delay(code, message, attempt))
                continue
            raise XmlRiverError(code, message, retryable=False)
        assert last is not None
        raise last

    def _fetch_with_network_retries(self, url: str, attempts: int = 3) -> tuple[int, bytes]:
        for attempt in range(attempts):
            try:
                return self.fetch_fn(url)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                if attempt == attempts - 1:
                    raise XmlRiverError(None, "network error", retryable=True) from None
                self.sleep(5 * (attempt + 1))
        raise AssertionError("unreachable")

    @staticmethod
    def _retry_delay(code: int, message: str, attempt: int) -> float:
        if code == 115:
            seconds = re.search(r"(\d+)\s*(?:сек|sec|s\b)", message)
            return float(seconds.group(1)) if seconds else 30.0
        if code == 101:
            return 60.0
        return float(min(2 ** attempt, 30))
