"""Сквозные тесты сайта в настоящем Chrome: вход, фильтры, карточка, карта, мобильная вёрстка.

Сайт собирается тем же кодом, что и в Actions (niche.build_site), из синтетического отчёта.
Нужны пакет playwright и установленный Chrome/Chromium; иначе тесты пропускаются.
"""
from __future__ import annotations

import functools
import http.server
import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from niche.build_site import build
from niche.crypto_box import derive_key, seal

from .fixture import make_report

playwright_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "e2e-test-password-123"
SECRET = "e2e-transport-secret"
CHROME = os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
SHOTS = Path(os.environ.get("E2E_SCREENSHOTS", "/tmp/e2e-shots"))

pytestmark = pytest.mark.skipif(not CHROME, reason="Chrome is not installed")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def report():
    return make_report()


@pytest.fixture(scope="module")
def site_url(tmp_path_factory, report):
    tmp = tmp_path_factory.mktemp("site")
    sealed = tmp / "report.bin"
    sealed.write_bytes(seal(derive_key(SECRET), json.dumps(report, ensure_ascii=False).encode()))
    out = tmp / "_site"
    build(sealed, ROOT / "site", out, SECRET, PASSWORD)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(out)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        yield b
        b.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ru-RU")
    pg = context.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" else None)
    yield pg
    context.close()


def unlock(page, url, password=PASSWORD, remember=False):
    page.goto(url)
    page.wait_for_selector("#lock:not([hidden])")
    page.fill("#pw", password)
    if remember:
        page.check("#remember")
    page.click("#unlock")


def count_cls(report, cls):
    return sum(1 for n in report["niches"] if n["cls"] == cls)


def test_wrong_password_keeps_data_locked(page, site_url):
    unlock(page, site_url, password="wrong-password-000")
    page.wait_for_function("() => document.querySelector('#lock-msg').textContent.length > 0", timeout=20000)
    assert "Неверный пароль" in page.inner_text("#lock-msg")
    assert page.is_hidden("#app")
    assert page.errors == []


def test_unlock_shows_diamonds_and_kpis(page, site_url, report):
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    assert page.locator("#list .card").count() == count_cls(report, "diamond")
    assert page.locator(".kpi").count() == 5
    assert "228 тыс." in page.inner_text("#kpis")
    assert page.inner_text("#notice") == "Промежуточная версия <b>отчёта</b>"  # текстом, без разметки
    tab_text = page.inner_text('.tab[data-tab="diamond"]')
    assert str(count_cls(report, "diamond")) in tab_text
    assert page.is_visible("#quick")
    assert page.locator(".quick-card").count() == 3
    # данные вставляются как текст: разметка из названия не исполняется
    assert page.evaluate("window.__xss") is None
    assert page.locator("#list .card h3", has_text="<img").count() == 1
    assert page.errors == []


def test_tabs_search_and_filters(page, site_url, report):
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    page.click('.tab[data-tab="check"]')
    assert page.locator("#list .card").count() == count_cls(report, "check")
    page.click('.tab[data-tab="all"]')
    visible = len(report["niches"]) - count_cls(report, "other")
    expected_first_page = min(visible, 40)
    assert page.locator("#list .card").count() == expected_first_page
    page.click("#more")
    assert page.locator("#list .card").count() == visible
    page.fill("#q", "ниша 010")
    page.wait_for_function("() => document.querySelectorAll('#list .card').length === 1")
    page.fill("#q", "")
    page.wait_for_function(f"() => document.querySelectorAll('#list .card').length === {expected_first_page}")
    diamonds_s2 = sum(1 for n in report["niches"] if n["sphere"] == "s2" and n["cls"] == "diamond")
    page.click('.tab[data-tab="diamond"]')
    assert page.inner_text('#sphere-chips .chip[data-sphere="s2"] .chip-n') == str(diamonds_s2)
    page.click('.tab[data-tab="all"]')
    page.click('#sphere-chips .chip[data-sphere="s2"]')
    in_s2 = sum(1 for n in report["niches"] if n["sphere"] == "s2" and n["cls"] != "other")
    assert page.locator("#list .card").count() == min(in_s2, 40)
    assert "spheres=s2" in page.url
    page.click("#filters-btn")
    page.check("#f-other")
    in_s2_all = sum(1 for n in report["niches"] if n["sphere"] == "s2")
    assert page.locator("#list .card").count() == min(in_s2_all, 40)
    page.click("#f-reset")
    assert page.locator("#list .card").count() == expected_first_page
    assert page.errors == []


def test_detail_sheet_opens_and_closes(page, site_url, report):
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    page.locator("#list .card").first.click()
    page.wait_for_selector("#sheet:not([hidden])")
    first = sorted([n for n in report["niches"] if n["cls"] == "diamond"], key=lambda n: (-n["score"], n["name"]))[0]
    assert page.inner_text("#detail-title") == first["name"]
    assert page.locator("#detail svg.spark").count() == 1
    detail = page.inner_text("#detail")
    assert "Замеров выдачи: 2" in detail and "3 статьи" in detail
    assert "профильных сайтов" in detail
    assert f"n={first['id']}" in page.url
    page.keyboard.press("Escape")
    assert page.is_hidden("#sheet")
    assert "n=" not in page.url
    assert page.errors == []


def test_keyboard_opens_card_and_restores_focus(page, site_url):
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    first = page.locator("#list .card").first
    first.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#sheet:not([hidden])")
    page.keyboard.press("Escape")
    assert page.is_hidden("#sheet")
    assert page.evaluate("document.activeElement.classList.contains('card')")


def test_plan_section_and_deep_link(page, site_url):
    page.goto(site_url + "#tab=all&n=t000")
    page.fill("#pw", PASSWORD)
    page.click("#unlock")
    page.wait_for_selector("#sheet:not([hidden])", timeout=20000)
    assert page.inner_text("#detail-title") == "Тестовая ниша 000"
    text = page.inner_text("#detail")
    assert "Как запустить" in text and "Кого нанять" in text and "Первые деньги" in text
    page.click(".sheet-close")
    assert page.is_hidden("#sheet")
    assert page.get_attribute('.tab[data-tab="all"]', "aria-selected") == "true"


def test_remember_me_and_logout(page, site_url):
    unlock(page, site_url, remember=True)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    page.reload()
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    assert page.is_hidden("#lock")
    stored = page.evaluate("localStorage.getItem('niche-report-key-v1')")
    assert stored and PASSWORD not in stored
    page.click("#lock-btn")
    page.wait_for_selector("#lock:not([hidden])", timeout=20000)
    assert page.evaluate("localStorage.getItem('niche-report-key-v1')") is None


def test_map_view_draws_points_and_opens_niche(page, site_url):
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    page.click('#view button[data-view="map"]')
    page.wait_for_selector("#map:not([hidden])")
    painted = page.evaluate("""() => {
        const c = document.querySelector('#map canvas');
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++;
        return n;
    }""")
    assert painted > 1000
    # Ищем на холсте пиксель цвета «Бриллиант» и кликаем по нему, как пользователь.
    hit = page.evaluate("""() => {
        const c = document.querySelector('#map canvas');
        const color = getComputedStyle(document.querySelector('#map')).getPropertyValue('--series-1').trim();
        const rgb = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        const dpr = c.width / c.getBoundingClientRect().width;
        for (let i = 0; i < d.length; i += 4) {
            if (Math.abs(d[i] - rgb[0]) + Math.abs(d[i + 1] - rgb[1]) + Math.abs(d[i + 2] - rgb[2]) < 12) {
                const p = i / 4;
                const r = c.getBoundingClientRect();
                return { x: r.left + (p % c.width) / dpr, y: r.top + Math.floor(p / c.width) / dpr };
            }
        }
        return null;
    }""")
    assert hit is not None
    page.mouse.move(hit["x"], hit["y"] + 2)
    page.wait_for_selector(".map-tip:not([hidden])")
    page.mouse.click(hit["x"], hit["y"] + 2)
    page.wait_for_selector("#sheet:not([hidden])")
    assert page.errors == []


@pytest.mark.parametrize("width,height", [(375, 812), (1280, 900)])
def test_layout_has_no_horizontal_overflow(browser, site_url, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, locale="ru-RU",
                                  device_scale_factor=2, is_mobile=width < 500, has_touch=width < 500)
    page = context.new_page()
    unlock(page, site_url)
    page.wait_for_selector("#app:not([hidden])", timeout=20000)
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / f"list-{width}.png"), full_page=False)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.locator("#list .card").first.click()
    page.wait_for_selector("#sheet:not([hidden])")
    page.wait_for_timeout(400)  # дождаться анимации появления
    page.screenshot(path=str(SHOTS / f"detail-{width}.png"), full_page=False)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    context.close()
