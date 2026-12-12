"""리스크 매니저 단위 테스트."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.config import RiskConfig  # noqa: E402
from tradingbot.risk.risk_manager import Position, RiskManager  # noqa: E402


def _cfg(**overrides) -> RiskConfig:
    base = dict(
        max_positions=3,
        capital_per_trade_pct=0.2,
        stop_loss_pct=-3.0,
        take_profit_pct=5.0,
        daily_loss_limit_pct=-5.0,
        order_type="market",
    )
    base.update(overrides)
    return RiskConfig(**base)


def test_position_size_respects_budget():
    rm = RiskManager(_cfg(capital_per_trade_pct=0.5))
    qty = rm.position_size(cash_available=1_000_000, price=10_000)
    assert qty == 50  # 1,000,000 * 0.5 / 10,000


def test_stop_loss_triggers_below_threshold():
    rm = RiskManager(_cfg(stop_loss_pct=-3.0))
    pos = Position(code="005930", name="삼성전자", qty=10, avg_price=10_000)
    assert rm.should_stop_loss(pos, 9_600) is True   # -4%
    assert rm.should_stop_loss(pos, 9_800) is False  # -2%


def test_take_profit_triggers_above_threshold():
    rm = RiskManager(_cfg(take_profit_pct=5.0))
    pos = Position(code="005930", name="삼성전자", qty=10, avg_price=10_000)
    assert rm.should_take_profit(pos, 10_600) is True   # +6%
    assert rm.should_take_profit(pos, 10_300) is False  # +3%


def test_daily_loss_limit_halts_trading():
    rm = RiskManager(_cfg(daily_loss_limit_pct=-5.0, max_positions=3))
    rm.set_day_start_equity(10_000_000)
    assert rm.can_open_new_position(open_positions=0) is True
    rm.record_realized_pnl(-300_000)   # -3%
    assert rm.halted is False
    rm.record_realized_pnl(-250_000)   # 누적 -5.5%
    assert rm.halted is True
    assert rm.can_open_new_position(open_positions=0) is False


def test_daily_loss_limit_is_account_weighted():
    """종목 손익률이 커도 계좌 대비 손실이 작으면 중지하지 않는다."""
    rm = RiskManager(_cfg(daily_loss_limit_pct=-5.0))
    rm.set_day_start_equity(10_000_000)
    # 100만원어치 종목에서 -10% (= -10만원), 두 번 -> 계좌 대비 -2%
    rm.record_realized_pnl(-100_000)
    rm.record_realized_pnl(-100_000)
    assert rm.daily_pnl_pct == -2.0
    assert rm.halted is False


def test_max_positions_blocks_new_entry():
    rm = RiskManager(_cfg(max_positions=2))
    assert rm.can_open_new_position(open_positions=2) is False
    assert rm.can_open_new_position(open_positions=1) is True
