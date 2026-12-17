"""Жёсткий стоп по бюджету xmlriver.

Сборщик не отправит запрос, если после него баланс может опуститься ниже пола.
Между сверками реального баланса расход оценивается по числу запросов;
каждый зарезервированный запрос считается оплаченным, даже если он завершился ошибкой.
"""
from __future__ import annotations

import threading
from typing import Callable


class BudgetExhausted(Exception):
    pass


class BudgetGuard:
    def __init__(self, balance_fn: Callable[[], float], min_balance_rub: float,
                 cost_per_request_rub: float, check_every: int = 100):
        if cost_per_request_rub <= 0:
            raise ValueError("cost per request must be positive")
        if check_every < 1:
            raise ValueError("check_every must be >= 1")
        self._balance_fn = balance_fn
        self.min_balance = min_balance_rub
        self.cost = cost_per_request_rub
        self.check_every = check_every
        self._lock = threading.Lock()
        self.start_balance = balance_fn()
        self._last_balance = self.start_balance
        self._since_check = 0
        self.reserved = 0

    @property
    def estimated_balance(self) -> float:
        return self._last_balance - self._since_check * self.cost

    def reserve(self) -> None:
        """Резервирует один запрос или бросает BudgetExhausted."""
        with self._lock:
            if self._since_check >= self.check_every or self.estimated_balance - self.cost < self.min_balance:
                self._refresh()
            if self.estimated_balance - self.cost < self.min_balance:
                raise BudgetExhausted(
                    f"balance {self.estimated_balance:.2f} would drop below floor {self.min_balance:.2f}")
            self._since_check += 1
            self.reserved += 1

    def _refresh(self) -> None:
        # Оценка никогда не растёт: если реальный баланс ещё не учёл запросы «в полёте»
        # или списание отстаёт, мы продолжаем считать по более пессимистичной цифре.
        self._last_balance = min(self._balance_fn(), self.estimated_balance)
        self._since_check = 0

    def spent(self) -> float:
        with self._lock:
            self._refresh()
            return self.start_balance - self._last_balance
