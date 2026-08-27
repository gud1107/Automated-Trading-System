"""
단일 종목 대상의 단순한 이벤트 기반 백테스트.

한계(실전 투입 전 반드시 인지할 것):
  - 룩어헤드 편향을 피하기 위해 매 시점까지의 캔들만 전략에 넘기지만,
    체결가는 "신호 발생일 종가"로 근사한다 (다음날 시가 체결과는 오차 있음).
  - 수수료/세금/슬리피지를 반영하지 않는다 — 실제 수익률은 이보다 낮다.
  - 종목 간 상관관계, 동시 보유 제한(max_positions)은 반영하지 않는다
    (여기서는 종목별 단독 시뮬레이션).
  이 백테스트는 "전략이 명백히 말이 안 되는지" 걸러내는 1차 필터 용도이며,
  이것을 통과했다고 실전에 바로 투입해도 된다는 뜻은 아닙니다. 모의투자에서
  최소 수개월 검증하세요.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from tradingbot.broker.kiwoom_broker import Candle
from tradingbot.strategy.base import Signal
from tradingbot.strategy.ma_rsi import MaRsiStrategy


@dataclass
class BacktestResult:
    trades: list[dict] = field(default_factory=list)
    final_return_pct: float = 0.0


def run_backtest(
    candles: list[Candle],
    strategy: MaRsiStrategy,
    stop_loss_pct: float,
    take_profit_pct: float,
) -> BacktestResult:
    result = BacktestResult()
    position: dict | None = None
    equity = 1.0

    for i in range(len(candles)):
        window = candles[: i + 1]
        price = candles[i].close

        if position is not None:
            pnl_pct = (price - position["entry_price"]) / position["entry_price"] * 100
            if pnl_pct <= stop_loss_pct or pnl_pct >= take_profit_pct:
                equity *= 1 + pnl_pct / 100
                result.trades.append(
                    {
                        "entry_date": position["entry_date"],
                        "exit_date": candles[i].date,
                        "pnl_pct": pnl_pct,
                        "reason": "stop_loss" if pnl_pct <= stop_loss_pct else "take_profit",
                    }
                )
                position = None
            continue

        signal = strategy.evaluate(window)
        if signal.signal == Signal.BUY:
            position = {"entry_price": price, "entry_date": candles[i].date}

    result.final_return_pct = (equity - 1) * 100
    return result
