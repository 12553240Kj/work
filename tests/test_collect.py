import json
import threading

import pytest

from niche import collect
from niche.budget import BudgetGuard
from niche.crypto_box import derive_key
from niche.store import ResultStore
from niche.xmlriver import Client

KEY = derive_key("k")


class FakeApi:
    """Отвечает по тексту запроса; считает списания как настоящий баланс."""

    def __init__(self, balance=100.0, cost=0.025, script=None):
        self.balance = balance
        self.cost = cost
        self.script = script or {}
        self.lock = threading.Lock()
        self.requests = []

    def fetch(self, url):
        if "/api/get_balance/" in url:
            return 200, f"{self.balance:.4f}".encode()
        query = [p.split("=", 1)[1] for p in url.split("?", 1)[1].split("&") if p.startswith("query=")][0]
        with self.lock:
            self.requests.append(query)
            self.balance -= self.cost
        body = self.script.get(query, b'{"popular": [], "associations": []}')
        return 200, body


def job(queries, **extra):
    data = {"job_id": "t", "min_balance_rub": 0, "cost_per_request_rub": 0.025,
            "tasks": [{"kind": "wordstat_words", "query": q} for q in queries]}
    data.update(extra)
    return data


def setup(tmp_path, api, min_balance=0.0):
    client = Client("u", "k", fetch=api.fetch, sleep=lambda s: None, max_attempts=2)
    guard = BudgetGuard(client.balance, min_balance, 0.025, check_every=10)
    store = ResultStore(tmp_path, "t", KEY)
    return client, guard, store


def test_runs_all_tasks_and_dedupes(tmp_path):
    api = FakeApi()
    client, guard, store = setup(tmp_path, api)
    summary = collect.run_job(job(["a", "b", "a", "c"]), client, guard, store, threads=3)
    assert summary.total == 3 and summary.ok == 3 and summary.stop_reason == "finished"
    assert sorted(api.requests) == ["a", "b", "c"]
    assert {r["task"]["query"] for r in store.iter_records()} == {"a", "b", "c"}


def test_resume_skips_done_tasks(tmp_path):
    api = FakeApi()
    client, guard, store = setup(tmp_path, api)
    collect.run_job(job(["a", "b"]), client, guard, store, threads=1)
    api.requests.clear()
    summary = collect.run_job(job(["a", "b", "c"]), client, guard, store, threads=1)
    assert api.requests == ["c"] and summary.skipped_done == 2


def test_budget_stop_leaves_rest_for_next_run(tmp_path):
    api = FakeApi(balance=1.0)
    client, guard, store = setup(tmp_path, api, min_balance=0.9)
    summary = collect.run_job(job([f"q{i}" for i in range(20)]), client, guard, store, threads=2)
    assert summary.stop_reason == "budget"
    assert summary.ok == 4 and summary.not_started == 16
    assert api.balance >= 0.9 - 1e-9


def test_account_error_halts_everything(tmp_path):
    api = FakeApi(script={"bad": b'{"error": "low balance", "code": 200}'})
    client, guard, store = setup(tmp_path, api)
    summary = collect.run_job(job(["bad"] + [f"q{i}" for i in range(50)]), client, guard, store, threads=1)
    assert summary.stop_reason == "account error 200"
    assert summary.failed == 1 and summary.ok == 0


def test_task_level_error_is_recorded_and_run_continues(tmp_path):
    api = FakeApi(script={"x": b'{"error": "bad param", "code": 400}'})
    client, guard, store = setup(tmp_path, api)
    summary = collect.run_job(job(["x", "y"]), client, guard, store, threads=1)
    assert summary.ok == 1 and summary.failed == 1 and summary.errors == {"400": 1}
    assert summary.stop_reason == "finished"


def test_time_limit(tmp_path):
    api = FakeApi()
    client, guard, store = setup(tmp_path, api)
    ticks = iter([0, 0] + [10_000] * 1000)
    summary = collect.run_job(job([f"q{i}" for i in range(5)]), client, guard, store,
                              threads=1, max_seconds=60, clock=lambda: next(ticks))
    assert summary.stop_reason in ("time limit", "finished")


@pytest.mark.parametrize("bad", [
    {"job_id": "t", "min_balance_rub": 0, "tasks": []},
    {"job_id": "t", "min_balance_rub": 0, "cost_per_request_rub": 0, "tasks": []},
    {"job_id": "t", "min_balance_rub": 0, "cost_per_request_rub": 1, "tasks": {}},
])
def test_validate_job(bad):
    with pytest.raises(ValueError):
        collect.validate_job(bad)


def test_main_requires_credentials(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("XMLRIVER_USER", raising=False)
    monkeypatch.delenv("XMLRIVER_KEY", raising=False)
    assert collect.main(["--job", str(tmp_path / "j.bin"), "--data-dir", str(tmp_path)]) == 2


class FlakyStore(ResultStore):
    def __init__(self, *a, fail_times=1, **kw):
        super().__init__(*a, **kw)
        self.fail_times = fail_times

    def write_part(self, records):
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("push rejected")
        return super().write_part(records)


def test_failed_flush_keeps_records_for_next_flush(tmp_path):
    api = FakeApi()
    client = Client("u", "k", fetch=api.fetch, sleep=lambda s: None)
    guard = BudgetGuard(client.balance, 0, 0.025)
    store = FlakyStore(tmp_path, "t", KEY, fail_times=1)
    logs = []
    ticks = iter(range(0, 10_000_000, 1000))
    summary = collect.run_job(job(["a", "b", "c"]), client, guard, store, threads=1, flush_seconds=1,
                              clock=lambda: next(ticks), log=logs.append)
    assert summary.ok == 3
    assert {r["task"]["query"] for r in store.iter_records()} == {"a", "b", "c"}
    assert any("flush failed" in m for m in logs)


def test_final_flush_failure_is_raised(tmp_path, monkeypatch):
    api = FakeApi()
    client = Client("u", "k", fetch=api.fetch, sleep=lambda s: None)
    guard = BudgetGuard(client.balance, 0, 0.025)
    store = FlakyStore(tmp_path, "t", KEY, fail_times=99)
    monkeypatch.setattr(collect.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        collect.run_job(job(["a"]), client, guard, store, threads=1, log=lambda m: None)
