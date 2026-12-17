"""Первый запуск в Actions: передать аналитику транспортный ключ и замерить цены.

1. Выводит ключ S из XMLRIVER_KEY и шифрует его открытым ключом аналитика (age),
   так что прочитать S может только владелец закрытого ключа.
2. С флагом --probe делает несколько пробных запросов, сверяя баланс после каждого,
   и сохраняет ответы зашифрованными ключом S (для разработки парсеров).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from niche.crypto_box import derive_key, seal
from niche.store import git_publisher
from niche.xmlriver import Client, Task, XmlRiverError

PROBE_TASKS = [
    Task("wordstat_words", "ремонт кофемашин"),
    Task("wordstat_words", "перетяжка мебели"),
    Task("wordstat_words", "химчистка дивана"),
    Task("wordstat_history", "ремонт кофемашин", {"period": "month", "start": "01.12.2024", "end": "30.11.2026"}),
    Task("serp", "ремонт кофемашин"),
    Task("serp", "ремонт кофемашин", {"additional": "y_topads"}),
    Task("serp", "перетяжка мебели", {"additional": "y_topads"}),
    Task("serp", "перетяжка мебели", {"device": "mobile", "additional": "y_topads"}),
]


def write_transport_key(api_key: str, recipient: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["age", "-r", recipient, "-o", str(out)], input=derive_key(api_key).hex().encode(), check=True)


def run_probe(client: Client, tasks: list[Task], settle_seconds: float = 3.0) -> dict:
    report = {"balance_start": client.balance(), "results": []}
    for task in tasks:
        started = time.monotonic()
        entry = {"task": task.to_dict()}
        try:
            body = client.fetch(task)
            entry.update(ok=True, body=body.decode("utf-8", "replace"))
        except XmlRiverError as exc:
            entry.update(ok=False, code=exc.code, error=exc.message[:300])
        entry["seconds"] = round(time.monotonic() - started, 2)
        time.sleep(settle_seconds)
        entry["balance_after"] = client.balance()
        report["results"].append(entry)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipient-file", required=True, type=Path)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--git", action="store_true")
    args = parser.parse_args(argv)

    user, api_key = os.environ.get("XMLRIVER_USER", ""), os.environ.get("XMLRIVER_KEY", "")
    if not user or not api_key:
        print("XMLRIVER_USER / XMLRIVER_KEY are not set", file=sys.stderr)
        return 2
    recipient = args.recipient_file.read_text().strip()
    written = [args.data_dir / "bootstrap" / "transport-key.age"]
    write_transport_key(api_key, recipient, written[0])
    if args.probe:
        report = run_probe(Client(user, api_key), PROBE_TASKS)
        probe_path = args.data_dir / "bootstrap" / "probe.bin"
        probe_path.write_bytes(seal(derive_key(api_key), json.dumps(report, ensure_ascii=False).encode()))
        written.append(probe_path)
        ok = sum(1 for r in report["results"] if r["ok"])
        print(f"probe: {ok}/{len(report['results'])} ok")
    if args.git:
        git_publisher(args.data_dir)(written, "bootstrap")
    print("bootstrap done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
