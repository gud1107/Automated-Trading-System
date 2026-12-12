"""
리스크 관리: 손절/익절, 포지션 사이징, 동시 보유 종목 수 제한, 일일 손실 한도.

전략(strategy)은 "진입 신호"만 내고, 실제로 살지/얼마나 살지/언제 손절할지는
전부 이 모듈이 결정합니다 — 전략이 아무리 좋아도 리스크 관리가 없으면
자동매매는 위험하다는 원칙을 코드 구조로 강제합니다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from tradingbot.config import RiskConfig


@dataclass
class Position:
    code: str
    name: str
    qty: int
    avg_price: float


class RiskManager:
    def __init__(self, cfg: RiskConfig):
        self.cfg = cfg
        self._trading_day = date.today()
        self._halted = False
        self._day_start_equity: float | None = None
        self._daily_realized_pnl = 0.0

    def new_day_if_needed(self) -> bool:
        """날짜가 바뀌었으면 일일 상태를 초기화하고 True를 반환."""
        today = date.today()
        if today == self._trading_day:
            return False
        self._trading_day = today
        self._daily_realized_pnl = 0.0
        self._day_start_equity = None
        self._halted = False
        return True

    # ---------------- 일일 손실 한도 (계좌 금액 기준) ----------------
    @property
    def day_start_equity(self) -> float | None:
        return self._day_start_equity

    def set_day_start_equity(self, equity: float) -> None:
        """당일 첫 점검 시점의 계좌 평가금액(예수금 + 보유 평가액)을 기준값으로 기록."""
        if equity > 0:
            self._day_start_equity = float(equity)

    @property
    def daily_pnl_pct(self) -> float:
        """당일 누적 실현손익을 당일 시작 평가금액 대비 %로 환산."""
        if not self._day_start_equity:
            return 0.0
        return self._daily_realized_pnl / self._day_start_equity * 100

    def record_realized_pnl(self, amount: float) -> None:
        """청산 시 실현손익(원)을 누적하고, 계좌 대비 손실이 한도를 넘으면 당일 매매를 중지.

        이전 버전은 종목별 손익률(%)을 단순 합산해서, 비중이 다른 종목들의 손익이
        계좌 전체에 미치는 영향을 왜곡했다. 이제는 금액으로 누적해 계좌 기준으로 판단한다.
        """
        self._daily_realized_pnl += amount
        if self._day_start_equity and self.daily_pnl_pct <= self.cfg.daily_loss_limit_pct:
            self._halted = True

    @property
    def halted(self) -> bool:
        return self._halted

    def can_open_new_position(self, open_positions: int) -> bool:
        return not self._halted and open_positions < self.cfg.max_positions

    def position_size(self, cash_available: float, price: float) -> int:
        if price <= 0:
            return 0
        budget = cash_available * self.cfg.capital_per_trade_pct
        return max(int(budget // price), 0)

    def should_stop_loss(self, position: Position, current_price: float) -> bool:
        if position.avg_price <= 0:
            return False
        pnl_pct = (current_price - position.avg_price) / position.avg_price * 100
        return pnl_pct <= self.cfg.stop_loss_pct

    def should_take_profit(self, position: Position, current_price: float) -> bool:
        if position.avg_price <= 0:
            return False
        pnl_pct = (current_price - position.avg_price) / position.avg_price * 100
        return pnl_pct >= self.cfg.take_profit_pct
