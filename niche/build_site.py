"""Сборка статического сайта для GitHub Pages.

Отчёт лежит в репозитории зашифрованным ключом S (site-data/report.bin). В Actions он
расшифровывается и заново шифруется паролем сайта, который знает только владелец:

    XMLRIVER_KEY=... SITE_PASSWORD=... python -m niche.build_site \
        --sealed site-data/report.bin --static site --out _site

В _site попадают только статические файлы интерфейса и data.enc.json (конверт AES-GCM).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from niche.crypto_box import derive_key, open_sealed
from niche.site_crypto import encrypt_for_browser

DATA_FILE = "data.enc.json"
REQUIRED_TOP_KEYS = ("meta", "spheres", "niches")
REQUIRED_NICHE_KEYS = ("id", "name", "sphere", "cls", "demand", "competition")


class ReportError(ValueError):
    pass


def validate_report(report: dict) -> None:
    """Минимальная проверка формы отчёта, чтобы сломанные данные не ушли на сайт."""
    if not isinstance(report, dict):
        raise ReportError("report must be an object")
    for key in REQUIRED_TOP_KEYS:
        if key not in report:
            raise ReportError(f"missing top-level key: {key}")
    niches = report["niches"]
    if not isinstance(niches, list) or not niches:
        raise ReportError("niches must be a non-empty list")
    ids = set()
    spheres = {s["id"] for s in report["spheres"]}
    for n in niches:
        missing = [k for k in REQUIRED_NICHE_KEYS if k not in n]
        if missing:
            raise ReportError(f"niche {n.get('id')!r} misses {missing}")
        if n["id"] in ids:
            raise ReportError(f"duplicate niche id {n['id']!r}")
        if n["sphere"] not in spheres:
            raise ReportError(f"niche {n['id']!r} has unknown sphere {n['sphere']!r}")
        ids.add(n["id"])


def build(sealed: Path, static: Path, out: Path, transport_secret: str, password: str) -> dict:
    plaintext = open_sealed(derive_key(transport_secret), sealed.read_bytes())
    report = json.loads(plaintext)
    validate_report(report)
    envelope = encrypt_for_browser(password, plaintext)  # до записи: короткий пароль не оставит полусайт
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(static, out)
    (out / DATA_FILE).write_text(json.dumps(envelope), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    return {"niches": len(report["niches"]), "bytes": (out / DATA_FILE).stat().st_size}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sealed", type=Path, required=True)
    parser.add_argument("--static", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    secret, password = os.environ.get("XMLRIVER_KEY", ""), os.environ.get("SITE_PASSWORD", "")
    if not secret or not password:
        print("XMLRIVER_KEY and SITE_PASSWORD must be set", file=sys.stderr)
        return 2
    summary = build(args.sealed, args.static, args.out, secret, password)
    print(json.dumps(summary))  # только счётчики: лог Actions публичный
    return 0


if __name__ == "__main__":
    sys.exit(main())
