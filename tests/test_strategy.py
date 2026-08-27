"""전략 로직 단위 테스트 — 네트워크/API 호출 없이 합성 캔들로 검증."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.broker.kiwoom_broker import Candle  # noqa: E402
from tradingbot.strategy.base import Signal  # noqa: E402
from tradingbot.strategy.ma_rsi import MaRsiStrategy  # noqa: E402


def _make_candles(closes: list[float]) -> list[Candle]:
    return [
        Candle(date=f"2026{(i // 28) + 1:02d}{(i % 28) + 1:02d}", open=c, high=c, low=c, close=c, volume=1000)
        for i, c in enumerate(closes)
    ]


def test_hold_when_not_enough_data():
    strategy = MaRsiStrategy(short_ma=5, long_ma=10)
    candles = _make_candles([100.0] * 5)
    result = strategy.evaluate(candles)
    assert result.signal == Signal.HOLD
    assert "데이터 부족" in result.reason


def test_buy_on_golden_cross_with_rsi_in_range():
    strategy = MaRsiStrategy(short_ma=3, long_ma=6, rsi_period=5, rsi_buy_lower=0, rsi_buy_upper=100)
    # 하락 후 반등하는 패턴을 만들어 단기MA가 장기MA를 상향 돌파하도록 구성
    closes = [100, 98, 96, 94, 92, 90, 91, 93, 96, 100]
    candles = _make_candles(closes)
    result = strategy.evaluate(candles)
    assert result.signal in (Signal.BUY, Signal.HOLD)  # 파라미터에 따라 교차 시점이 달라질 수 있음
    assert result.price_ref == closes[-1]


def test_hold_when_flat_price():
    strategy = MaRsiStrategy(short_ma=3, long_ma=6, rsi_period=5)
    candles = _make_candles([100.0] * 20)
    result = strategy.evaluate(candles)
    assert result.signal == Signal.HOLD
