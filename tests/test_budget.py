import threading

import pytest

from niche.budget import BudgetExhausted, BudgetGuard


class FakeBalance:
    def __init__(self, value):
        self.value = value
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.value


def test_stops_before_crossing_floor():
    bal = FakeBalance(10.0)
    guard = BudgetGuard(bal, min_balance_rub=9.9, cost_per_request_rub=0.025, check_every=1000)
    for _ in range(4):
        guard.reserve()
    with pytest.raises(BudgetExhausted):
        guard.reserve()
    assert guard.reserved == 4


def test_refreshes_real_balance_periodically():
    bal = FakeBalance(100.0)
    guard = BudgetGuard(bal, min_balance_rub=0, cost_per_request_rub=0.025, check_every=3)
    for _ in range(7):
        guard.reserve()
    assert bal.calls == 1 + 2


def test_real_balance_lower_than_estimate_stops_early():
    bal = FakeBalance(100.0)
    guard = BudgetGuard(bal, min_balance_rub=50, cost_per_request_rub=0.025, check_every=2)
    guard.reserve()
    guard.reserve()
    bal.value = 50.01
    with pytest.raises(BudgetExhausted):
        guard.reserve()


def test_refuses_to_start_below_floor():
    guard = BudgetGuard(FakeBalance(5.0), min_balance_rub=5.0, cost_per_request_rub=0.025)
    with pytest.raises(BudgetExhausted):
        guard.reserve()


def test_spent_uses_fresh_balance():
    bal = FakeBalance(100.0)
    guard = BudgetGuard(bal, min_balance_rub=0, cost_per_request_rub=0.025)
    bal.value = 97.5
    assert guard.spent() == pytest.approx(2.5)


def test_thread_safety_never_overspends():
    bal = FakeBalance(1.0)
    guard = BudgetGuard(bal, min_balance_rub=0.0, cost_per_request_rub=0.01, check_every=10_000)
    ok = []

    def worker():
        for _ in range(50):
            try:
                guard.reserve()
                ok.append(1)
            except BudgetExhausted:
                return

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(ok) == 100 - 1 or len(ok) == 100  # floating point at the boundary
    assert len(ok) <= 100


@pytest.mark.parametrize("cost,every", [(0, 10), (-1, 10), (0.1, 0)])
def test_invalid_config(cost, every):
    with pytest.raises(ValueError):
        BudgetGuard(FakeBalance(1), 0, cost, every)
