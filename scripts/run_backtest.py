"""
워치리스트 전 종목에 대해 과거 일봉으로 단순 백테스트를 돌립니다.
키움 계좌 인증이 되어 있어야 합니다 (일봉 조회 자체가 API 호출이므로).
사용법: python scripts/run_backtest.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.backtest.engine import run_backtest  # noqa: E402
from tradingbot.broker.kiwoom_broker import KiwoomBroker  # noqa: E402
from tradingbot.config import load_settings  # noqa: E402
from tradingbot.strategy.ma_rsi import MaRsiStrategy  # noqa: E402


def main() -> None:
    settings = load_settings()
    broker = KiwoomBroker()
    strategy = MaRsiStrategy(
        short_ma=settings.strategy.short_ma,
        long_ma=settings.strategy.long_ma,
        rsi_period=settings.strategy.rsi_period,
        rsi_buy_lower=settings.strategy.rsi_buy_lower,
        rsi_buy_upper=settings.strategy.rsi_buy_upper,
    )

    print(f"{'종목':<12}{'거래건수':>8}{'누적수익률':>12}")
    for item in settings.watchlist:
        candles = broker.get_daily_candles(item.code)
        if not candles:
            print(f"{item.name:<12}{'데이터없음':>8}")
            continue
        result = run_backtest(
            candles, strategy,
            stop_loss_pct=settings.risk.stop_loss_pct,
            take_profit_pct=settings.risk.take_profit_pct,
        )
        print(f"{item.name:<12}{len(result.trades):>8}{result.final_return_pct:>11.2f}%")


if __name__ == "__main__":
    main()
