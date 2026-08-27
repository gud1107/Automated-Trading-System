"""
메인 트레이딩 루프. 장 시간 동안 poll_interval_sec마다:
  1) 보유 종목 손절/익절 점검
  2) 워치리스트 신규 진입 신호 점검 -> 리스크 통과 시 매수
텔레그램 명령(/자동전환, /수동전환, /일시정지, /재개)으로 실시간 제어 가능.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from datetime import time as dtime

from tradingbot.broker.kiwoom_broker import KiwoomBroker
from tradingbot.config import Settings
from tradingbot.db import models as db
from tradingbot.notify.telegram_bot import BotState, TelegramBot
from tradingbot.risk.risk_manager import Position, RiskManager
from tradingbot.strategy.base import Signal
from tradingbot.strategy.ma_rsi import MaRsiStrategy

logger = logging.getLogger(__name__)


def _parse_hm(value: str) -> dtime:
    h, m = value.split(":")
    return dtime(int(h), int(m))


class TradingEngine:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.broker = KiwoomBroker()
        self.strategy = MaRsiStrategy(
            short_ma=settings.strategy.short_ma,
            long_ma=settings.strategy.long_ma,
            rsi_period=settings.strategy.rsi_period,
            rsi_buy_lower=settings.strategy.rsi_buy_lower,
            rsi_buy_upper=settings.strategy.rsi_buy_upper,
        )
        self.risk = RiskManager(settings.risk)
        self.bot_state = BotState()
        self.telegram: TelegramBot | None = None
        if settings.telegram_bot_token and settings.telegram_chat_id:
            self.telegram = TelegramBot(settings.telegram_bot_token, settings.telegram_chat_id, self.bot_state)

        db.init_db(settings.db_path)

    def start(self) -> None:
        if self.telegram:
            self.telegram.start_polling()
            self.telegram.send(f"트레이딩 봇 시작 (mode={self.settings.kiwoom_mode})")
        logger.info("트레이딩 봇 시작 (mode=%s)", self.settings.kiwoom_mode)
        try:
            self._run_loop()
        finally:
            if self.telegram:
                self.telegram.send("트레이딩 봇 종료")
                self.telegram.stop()

    def _within_market_hours(self) -> bool:
        now = datetime.now().time()
        open_t = _parse_hm(self.settings.schedule.market_open)
        close_t = _parse_hm(self.settings.schedule.market_close)
        return open_t <= now <= close_t

    def _run_loop(self) -> None:
        while True:
            self.risk.new_day_if_needed()

            if not self._within_market_hours():
                logger.debug("장 시간 외, 대기")
                time.sleep(self.settings.schedule.poll_interval_sec)
                continue

            with self.bot_state.lock:
                paused = self.bot_state.paused
                auto_trading = self.bot_state.auto_trading_enabled

            if paused:
                time.sleep(self.settings.schedule.poll_interval_sec)
                continue

            try:
                self._tick(auto_trading=auto_trading)
            except Exception:
                logger.exception("루프 실행 중 오류")

            time.sleep(self.settings.schedule.poll_interval_sec)

    def _tick(self, *, auto_trading: bool) -> None:
        holdings = {h.code: h for h in self.broker.get_holdings()}
        cash = self.broker.get_cash_balance()

        for code, h in holdings.items():
            pos = Position(code=code, name=h.name, qty=h.qty, avg_price=h.avg_price)
            cur_price = h.cur_price
            stop = self.risk.should_stop_loss(pos, cur_price)
            take = self.risk.should_take_profit(pos, cur_price)
            if stop or take:
                self._exit_position(pos, cur_price, "손절" if stop else "익절", auto_trading)

        for item in self.settings.watchlist:
            if item.code in holdings:
                continue

            candles = self.broker.get_daily_candles(item.code)
            result = self.strategy.evaluate(candles)
            if result.signal != Signal.BUY:
                continue

            db.log_signal(
                self.settings.db_path, code=item.code, name=item.name,
                signal=result.signal.value, reason=result.reason, price_ref=result.price_ref,
            )

            if not self.risk.can_open_new_position(len(holdings)):
                db.log_missed_opportunity(
                    self.settings.db_path, code=item.code, name=item.name,
                    reason_missed="MAX_POSITIONS_OR_DAILY_HALT", price_ref=result.price_ref,
                )
                continue

            qty = self.risk.position_size(cash, result.price_ref)
            if qty <= 0:
                db.log_missed_opportunity(
                    self.settings.db_path, code=item.code, name=item.name,
                    reason_missed="INSUFFICIENT_CASH", price_ref=result.price_ref,
                )
                continue

            self._enter_position(item.code, item.name, qty, result, auto_trading)

    def _enter_position(self, code: str, name: str, qty: int, result, auto_trading: bool) -> None:
        msg = f"[매수 신호] {name}({code}) {qty}주 @~{result.price_ref:,.0f}원\n사유: {result.reason}"
        if not auto_trading:
            if self.telegram:
                self.telegram.send(msg + "\n(수동모드: 자동주문 안 함)")
            return

        order = self.broker.buy(code, qty)
        db.log_trade(
            self.settings.db_path, code=code, name=name, side="BUY", qty=qty,
            price=result.price_ref, order_no=order.order_no, reason=result.reason,
            mode=self.settings.kiwoom_mode,
        )
        status = "체결요청 완료" if order.ok else f"실패: {order.message}"
        if self.telegram:
            self.telegram.send(msg + f"\n주문 결과: {status}")

    def _exit_position(self, pos: Position, cur_price: float, reason: str, auto_trading: bool) -> None:
        msg = f"[{reason} 신호] {pos.name}({pos.code}) {pos.qty}주 @~{cur_price:,.0f}원"
        if not auto_trading:
            if self.telegram:
                self.telegram.send(msg + "\n(수동모드: 자동주문 안 함)")
            return

        order = self.broker.sell(pos.code, pos.qty)
        db.log_trade(
            self.settings.db_path, code=pos.code, name=pos.name, side="SELL", qty=pos.qty,
            price=cur_price, order_no=order.order_no, reason=reason, mode=self.settings.kiwoom_mode,
        )
        pnl_pct = (cur_price - pos.avg_price) / pos.avg_price * 100 if pos.avg_price else 0.0
        self.risk.record_realized_pnl_pct(pnl_pct)
        status = "체결요청 완료" if order.ok else f"실패: {order.message}"
        if self.telegram:
            self.telegram.send(msg + f" (손익 {pnl_pct:+.2f}%)\n주문 결과: {status}")
