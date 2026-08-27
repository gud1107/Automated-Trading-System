"""
저평가 우량주 단타를 목표로 한 기본 규칙 기반 전략: MA 골든크로스 + RSI 필터.

설계 근거 (기획안 검증 결과 반영):
  - 급등주 스캘핑은 슬리피지/유동성 리스크가 커서 개인 자동매매에 부적합 ->
    변동성이 낮은 일봉 기준 스윙성 전략으로 시작.
  - 매도(손절/익절)는 이 전략이 아니라 RiskManager가 전담 (관심사 분리).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
import pandas as pd

from tradingbot.broker.kiwoom_broker import Candle
from tradingbot.strategy.base import Signal, SignalResult, Strategy


def _rsi(closes: pd.Series, period: int) -> pd.Series:
    delta = closes.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


@dataclass
class MaRsiStrategy(Strategy):
    """
    매수 조건: 단기이동평균(short_ma)이 장기이동평균(long_ma)을 아래에서 위로
    돌파(골든크로스)하고, 동시에 RSI가 과매수가 아닌
    [rsi_buy_lower, rsi_buy_upper] 구간에 있을 때 BUY 신호.
    """

    short_ma: int = 20
    long_ma: int = 60
    rsi_period: int = 14
    rsi_buy_lower: float = 30.0
    rsi_buy_upper: float = 50.0

    def evaluate(self, candles: Sequence[Candle]) -> SignalResult:
        if len(candles) < self.long_ma + 2:
            last_close = candles[-1].close if candles else 0.0
            return SignalResult(Signal.HOLD, "데이터 부족", last_close)

        closes = pd.Series([c.close for c in candles])
        short = closes.rolling(self.short_ma).mean()
        long_ = closes.rolling(self.long_ma).mean()
        rsi = _rsi(closes, self.rsi_period)

        cross_up = bool(short.iloc[-2] <= long_.iloc[-2] and short.iloc[-1] > long_.iloc[-1])
        rsi_ok = bool(self.rsi_buy_lower <= rsi.iloc[-1] <= self.rsi_buy_upper)
        price_ref = float(closes.iloc[-1])

        if cross_up and rsi_ok:
            reason = f"골든크로스(MA{self.short_ma}>MA{self.long_ma}) + RSI {rsi.iloc[-1]:.1f}"
            return SignalResult(Signal.BUY, reason, price_ref)

        return SignalResult(Signal.HOLD, "조건 미충족", price_ref)
