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
        self._daily_realized_pnl_pct = 0.0
        self._trading_day = date.today()
        self._halted = False

    def new_day_if_needed(self) -> None:
        today = date.today()
        if today != self._trading_day:
            self._trading_day = today
            self._daily_realized_pnl_pct = 0.0
            self._halted = False

    def record_realized_pnl_pct(self, pnl_pct: float) -> None:
        """포지션 청산 시 손익률(%)을 누적하고, 일일 손실 한도 초과 시 당일 매매를 중지."""
        self._daily_realized_pnl_pct += pnl_pct
        if self._daily_realized_pnl_pct <= self.cfg.daily_loss_limit_pct:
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
