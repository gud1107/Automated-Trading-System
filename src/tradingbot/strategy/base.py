"""전략 인터페이스. 새 전략을 추가하려면 Strategy를 상속해 evaluate만 구현하면 됩니다."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Sequence

from tradingbot.broker.kiwoom_broker import Candle


class Signal(str, Enum):
    BUY = "BUY"
    HOLD = "HOLD"


@dataclass
class SignalResult:
    signal: Signal
    reason: str
    price_ref: float


class Strategy:
    def evaluate(self, candles: Sequence[Candle]) -> SignalResult:
        raise NotImplementedError
