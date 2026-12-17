"""Сборщик: выполняет зашифрованный файл задания в GitHub Actions.

    python -m niche.collect --job jobs/wave1.bin --data-dir data --git

Ключи берутся из XMLRIVER_USER и XMLRIVER_KEY. В лог пишутся только счётчики.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from niche.budget import BudgetExhausted, BudgetGuard
from niche.crypto_box import derive_key, open_sealed
from niche.store import ResultStore, git_publisher
from niche.xmlriver import INSUFFICIENT_BALANCE, Client, Task, XmlRiverError

# Ошибки учётной записи: продолжать бессмысленно, останавливаем весь сбор.
ACCOUNT_FATAL_CODES = {31, 42, 45, INSUFFICIENT_BALANCE}
REQUIRED_JOB_FIELDS = ("job_id", "min_balance_rub", "cost_per_request_rub", "tasks")


@dataclass
class Summary:
    total: int = 0
    skipped_done: int = 0
    ok: int = 0
    failed: int = 0
    not_started: int = 0
    stop_reason: str = "finished"
    errors: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def validate_job(job: dict) -> None:
    missing = [f for f in REQUIRED_JOB_FIELDS if f not in job]
    if missing:
        raise ValueError(f"job is missing fields: {missing}")
    if not isinstance(job["tasks"], list):
        raise ValueError("tasks must be a list")
    if float(job["cost_per_request_rub"]) <= 0:
        raise ValueError("cost_per_request_rub must be positive")


def run_job(job: dict, client: Client, guard: BudgetGuard, store: ResultStore, *,
            threads: int = 5, flush_seconds: float = 300, max_seconds: float = 5 * 3600,
            clock: Callable[[], float] = time.monotonic,
            log: Callable[[str], None] = lambda m: print(m, flush=True)) -> Summary:
    validate_job(job)
    summary = Summary()
    unique: dict[str, Task] = {}
    for raw in job["tasks"]:
        task = Task.from_dict(raw)
        unique.setdefault(task.key, task)
    summary.total = len(unique)
    done = store.done_keys()
    queue = [t for k, t in unique.items() if k not in done]
    summary.skipped_done = summary.total - len(queue)

    lock = threading.Lock()
    stop = threading.Event()
    buffer: list[dict] = []
    position = 0
    started = clock()

    def next_task() -> Task | None:
        nonlocal position
        with lock:
            if stop.is_set() or position >= len(queue):
                return None
            task = queue[position]
            position += 1
            return task

    def halt(reason: str) -> None:
        with lock:
            if summary.stop_reason == "finished":
                summary.stop_reason = reason
        stop.set()

    def worker() -> None:
        while True:
            task = next_task()
            if task is None:
                return
            try:
                guard.reserve()
            except BudgetExhausted:
                # Задача не выполнялась и не записана: следующий запуск возьмёт её снова.
                halt("budget")
                return
            record = {"key": task.key, "task": task.to_dict(), "ts": int(time.time())}
            try:
                body = client.fetch(task)
                record.update(ok=True, code=None, error=None, body=body.decode("utf-8", "replace"))
            except XmlRiverError as exc:
                record.update(ok=False, code=exc.code, error=exc.message[:300], body=None)
                if exc.code in ACCOUNT_FATAL_CODES:
                    halt(f"account error {exc.code}")
            with lock:
                buffer.append(record)
                if record["ok"]:
                    summary.ok += 1
                else:
                    summary.failed += 1
                    summary.errors[str(record["code"])] = summary.errors.get(str(record["code"]), 0) + 1

    def flush() -> bool:
        with lock:
            records = list(buffer)
        if not records:
            return True
        try:
            store.write_part(records)
        except Exception as exc:  # запись не удалась: записи остаются в буфере до следующей попытки
            log(f"flush failed ({type(exc).__name__}); {len(records)} records kept in memory")
            return False
        with lock:
            del buffer[:len(records)]
        log(f"saved {len(records)} records; ok={summary.ok} failed={summary.failed}")
        return True

    def final_flush(attempts: int = 3) -> None:
        for attempt in range(attempts):
            if flush():
                return
            time.sleep(min(5 * (attempt + 1), 15) if attempt < attempts - 1 else 0)
        raise RuntimeError("could not save collected records")

    last_flush = clock()
    try:
        with ThreadPoolExecutor(max_workers=max(1, threads)) as pool:
            futures = [pool.submit(worker) for _ in range(max(1, threads))]
            while not all(f.done() for f in futures):
                time.sleep(0.2)
                now = clock()
                if now - started >= max_seconds:
                    halt("time limit")
                if now - last_flush >= flush_seconds:
                    flush()
                    last_flush = now
            for f in futures:
                f.result()
    except BaseException:
        stop.set()
        raise
    finally:
        final_flush()
    summary.not_started = summary.total - summary.skipped_done - summary.ok - summary.failed
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--git", action="store_true", help="коммитить и пушить каждую порцию в ветку data")
    args = parser.parse_args(argv)

    user, api_key = os.environ.get("XMLRIVER_USER", ""), os.environ.get("XMLRIVER_KEY", "")
    if not user or not api_key:
        print("XMLRIVER_USER / XMLRIVER_KEY are not set", file=sys.stderr)
        return 2
    key = derive_key(api_key)
    job = json.loads(open_sealed(key, args.job.read_bytes()))
    validate_job(job)
    client = Client(user, api_key)
    guard = BudgetGuard(client.balance, float(job["min_balance_rub"]), float(job["cost_per_request_rub"]),
                        check_every=int(job.get("balance_check_every", 100)))
    publish = git_publisher(args.data_dir) if args.git else None
    store = ResultStore(args.data_dir, job["job_id"], key, publish)
    summary = run_job(job, client, guard, store, threads=int(job.get("threads", 5)),
                      flush_seconds=float(job.get("flush_seconds", 300)),
                      max_seconds=float(job.get("max_minutes", 300)) * 60)
    report = summary.as_dict()
    report["spent_estimate_rub"] = round(guard.spent(), 2)
    print(json.dumps(report))
    return 0 if summary.stop_reason in ("finished", "budget", "time limit") else 1


if __name__ == "__main__":
    sys.exit(main())
