"""트레이딩 엔진 단위 테스트 — 가짜 브로커로 주문 흐름만 검증 (API 호출 없음)."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.broker.kiwoom_broker import Holding, OrderResult  # noqa: E402
from tradingbot.config import (  # noqa: E402
    RiskConfig, ScheduleConfig, Settings, StrategyConfig, WatchlistItem,
)
from tradingbot.core import engine as engine_mod  # noqa: E402
from tradingbot.strategy.base import Signal, SignalResult  # noqa: E402


class FakeBroker:
    def __init__(self, cash: int = 10_000_000):
        self.cash = cash
        self.holdings: list[Holding] = []
        self.orders: list[tuple[str, str, int]] = []
        self.fail_buy = False
        self.fail_sell = False

    def get_holdings(self):
        return list(self.holdings)

    def get_cash_balance(self):
        return self.cash

    def get_daily_candles(self, code):
        return []

    def buy(self, code, qty):
        self.orders.append(("buy", code, qty))
        if self.fail_buy:
            return OrderResult(ok=False, order_no=None, message="거부", raw={})
        return OrderResult(ok=True, order_no="1", message="정상", raw={})

    def sell(self, code, qty):
        self.orders.append(("sell", code, qty))
        if self.fail_sell:
            return OrderResult(ok=False, order_no=None, message="거부", raw={})
        return OrderResult(ok=True, order_no="2", message="정상", raw={})


class AlwaysBuy:
    def evaluate(self, candles):
        return SignalResult(Signal.BUY, "테스트", 10_000.0)


def _settings(tmp_path, codes, **risk) -> Settings:
    risk_cfg = dict(
        max_positions=2, capital_per_trade_pct=0.2, stop_loss_pct=-3.0,
        take_profit_pct=5.0, daily_loss_limit_pct=-5.0, order_type="market",
    )
    risk_cfg.update(risk)
    return Settings(
        kiwoom_mode="demo", telegram_bot_token=None, telegram_chat_id=None,
        db_path=tmp_path / "t.db", log_dir=tmp_path,
        watchlist=[WatchlistItem(code=c, name=c) for c in codes],
        strategy=StrategyConfig("ma_rsi", 20, 60, 14, 30, 50),
        risk=RiskConfig(**risk_cfg),
        schedule=ScheduleConfig(60, "09:00", "15:20", ["2026-12-25"]),
    )


@pytest.fixture
def make_engine(tmp_path, monkeypatch):
    def _make(codes, broker=None, **risk):
        broker = broker or FakeBroker()
        monkeypatch.setattr(engine_mod, "KiwoomBroker", lambda: broker)
        eng = engine_mod.TradingEngine(_settings(tmp_path, codes, **risk))
        eng.strategy = AlwaysBuy()
        return eng, broker
    return _make


def test_same_signal_not_reordered_every_tick(make_engine):
    eng, broker = make_engine(["A"])
    eng._tick(auto_trading=True)
    eng._tick(auto_trading=True)  # 아직 잔고에 안 잡힌 상태에서 다시 점검
    assert broker.orders == [("buy", "A", 200)]


def test_max_positions_enforced_within_one_tick(make_engine):
    eng, broker = make_engine(["A", "B", "C"], max_positions=2)
    eng._tick(auto_trading=True)
    assert [o[1] for o in broker.orders] == ["A", "B"]


def test_cash_reduced_within_one_tick(make_engine):
    eng, broker = make_engine(["A", "B"], broker=FakeBroker(cash=1_000_000), capital_per_trade_pct=0.5)
    eng._tick(auto_trading=True)
    # 첫 매수 50만원 -> 남은 50만원의 50% = 25만원
    assert broker.orders == [("buy", "A", 50), ("buy", "B", 25)]


def test_failed_sell_does_not_record_pnl_and_stops_after_retries(make_engine):
    broker = FakeBroker()
    broker.fail_sell = True
    broker.holdings = [Holding("A", "A", 100, avg_price=10_000, cur_price=9_000)]  # -10%
    eng, _ = make_engine(["A"], broker=broker)
    for _ in range(5):
        eng._tick(auto_trading=True)
    assert eng.risk.daily_pnl_pct == 0.0
    assert broker.orders.count(("sell", "A", 100)) == engine_mod.MAX_EXIT_FAILURES


def test_successful_sell_sent_once_and_pnl_recorded(make_engine):
    broker = FakeBroker(cash=9_100_000)
    broker.holdings = [Holding("A", "A", 100, avg_price=10_000, cur_price=9_000)]
    eng, _ = make_engine(["A"], broker=broker)
    eng._tick(auto_trading=True)
    eng._tick(auto_trading=True)  # 체결 전이라 아직 보유 중
    assert broker.orders.count(("sell", "A", 100)) == 1
    # 기준 평가금액 1,000만원, 실현손실 10만원 -> -1%
    assert eng.risk.daily_pnl_pct == pytest.approx(-1.0)


def test_weekend_and_holiday_are_not_trading_days(make_engine, monkeypatch):
    eng, _ = make_engine(["A"])

    class FakeDate(date):
        current = date(2026, 12, 12)  # 토요일

        @classmethod
        def today(cls):
            return cls.current

    monkeypatch.setattr(engine_mod, "date", FakeDate)
    assert eng._is_trading_day() is False
    FakeDate.current = date(2026, 12, 25)  # 금요일, 휴장일
    assert eng._is_trading_day() is False
    FakeDate.current = date(2026, 12, 14)  # 월요일
    assert eng._is_trading_day() is True


def test_sold_stock_not_rebought_same_day(make_engine):
    broker = FakeBroker()
    broker.holdings = [Holding("A", "A", 100, avg_price=10_000, cur_price=9_000)]
    eng, _ = make_engine(["A"], broker=broker)
    eng._tick(auto_trading=True)
    broker.holdings = []  # 매도 체결됨
    eng._tick(auto_trading=True)
    assert broker.orders == [("sell", "A", 100)]
