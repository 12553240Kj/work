"""Синтетический отчёт для e2e-тестов сайта. Названия ниш выдуманы и не связаны с исследованием."""
from __future__ import annotations

import random

CLASSES = ["diamond"] * 15 + ["check"] * 10 + ["watch"] * 10 + ["crowded"] * 20 + ["other"] * 5
SPHERES = [
    {"id": "s1", "label": "Сфера Альфа", "icon": "🔧"},
    {"id": "s2", "label": "Сфера Бета", "icon": "🧹"},
    {"id": "s3", "label": "Сфера Гамма", "icon": "📄"},
]


def make_report(seed: int = 7) -> dict:
    rnd = random.Random(seed)
    niches = []
    for i, cls in enumerate(CLASSES):
        demand = rnd.randint(40, 40000)
        ticket = rnd.choice([1500, 4000, 12000, 60000])
        niche = {
            "id": f"t{i:03d}",
            "name": f"Тестовая ниша {i:03d}",
            "query": f"тестовая ниша {i:03d}",
            "sphere": SPHERES[i % 3]["id"],
            "origin": "seed",
            "cls": cls,
            "score": rnd.randint(1, 99),
            "why": "Синтетическое описание для теста.",
            "demand": {
                "total": demand + 100, "buyer": demand, "buyer_share": 0.8, "trend": rnd.uniform(-0.3, 0.5),
                "months": [rnd.randint(10, 500) for _ in range(24)], "peak": "мар–май",
            },
            "competition": {
                "index": rnd.randint(5, 95), "ads": rnd.randint(0, 6), "providers": rnd.randint(0, 10),
                "aggregators": rnd.randint(0, 6), "info": 0, "supply": rnd.randint(5, 900),
                "relevant": rnd.randint(0, 10), "main_pages": rnd.randint(0, 5), "samples": 2, "articles": 3,
                "ad_domains": ["example.com"], "top_domains": ["example.org"],
            },
            "ticket": {"min": ticket // 2, "max": ticket * 2, "typ": ticket, "src": "serp", "samples": [ticket]},
            "money": demand * ticket // 20,
            "tails": [[f"тестовая ниша {i:03d} цена", 50], [f"тестовая ниша {i:03d} на дому", 20]],
            "plan": None,
        }
        if i < 6:
            niche["plan"] = {
                "hire": "Мастер с опытом", "license": "Не нужна", "license_required": i == 0,
                "start_cost": [10000, 50000], "revenue_month": [150000, 300000], "first_money_days": 3 + i,
                "channels": ["Яндекс Услуги", "Авито"], "steps": ["Шаг один", "Шаг два"], "risks": "Сезонность.",
                "model": "Срочный выезд", "expert": True,
            }
        niches.append(niche)
    # Ниша с опасной строкой проверяет, что интерфейс вставляет данные как текст.
    niches[1]["name"] = '<img src=x onerror="window.__xss=1">Ниша с разметкой'
    return {
        "meta": {
            "generated": "17 декабря 2026", "region": "Москва", "period_start": "2024-12",
            "counts": {"phrases": 675675, "seeds": 2631, "serp": 60, "service_keys": 228127},
            "thresholds": {"minDemand": 300, "maxCompetition": 45},
            "method": [{"h": "Тестовая методика", "p": ["Абзац методики."], "list": ["Пункт"]}],
            "notice": "Промежуточная версия <b>отчёта</b>",
        },
        "spheres": SPHERES,
        "quick": ["t000", "t002", "t004"],
        "niches": niches,
    }
