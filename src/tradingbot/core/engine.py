"""
메인 트레이딩 루프. 장 시간 동안 poll_interval_sec마다:
  1) 보유 종목 손절/익절 점검
  2) 워치리스트 신규 진입 신호 점검 -> 리스크 통과 시 매수
텔레그램 명령(/자동전환, /수동전환, /일시정지, /재개)으로 실시간 제어 가능.

신호는 일봉 기준이라 장중 내내 같은 값이 유지된다. 그래서 종목별로 "오늘 이미
처리함" 상태를 기억해, 같은 신호로 주문·알림·로그가 매 주기 반복되지 않게 한다.
이 상태는 날짜가 바뀌면 초기화된다.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime
from datetime import time as dtime

from tradingbot.broker.kiwoom_broker import KiwoomBroker
from tradingbot.config import Settings
from tradingbot.db import models as db
from tradingbot.notify.telegram_bot import BotState, TelegramBot
from tradingbot.risk.risk_manager import Position, RiskManager
from tradingbot.strategy.base import Signal
from tradingbot.strategy.ma_rsi import MaRsiStrategy

logger = logging.getLogger(__name__)

# 매도 주문이 연속으로 이만큼 실패하면 당일 자동 재시도를 멈추고 수동 처리를 요청한다.
MAX_EXIT_FAILURES = 3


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

        self._holidays = set(settings.schedule.holidays)
        self._state_date: date | None = None
        self._reset_daily_state()

        db.init_db(settings.db_path)

    # ---------------- 일일 상태 ----------------
    def _reset_daily_state(self) -> None:
        self._state_date = date.today()
        self._entered: set[str] = set()          # 오늘 자동 매수 주문을 낸(또는 실패한) 종목
        self._entry_alerted: set[str] = set()    # 수동모드에서 매수 신호 알림을 보낸 종목
        self._missed_logged: set[str] = set()    # 놓친 기회를 이미 기록한 종목
        self._signal_logged: set[str] = set()    # 매수 신호를 이미 기록한 종목
        self._exited: set[str] = set()           # 오늘 매도 주문을 낸(체결 대기 포함) 종목
        self._exit_alerted: set[str] = set()     # 수동모드에서 청산 신호 알림을 보낸 종목
        self._exit_failures: dict[str, int] = {}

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

    def _is_trading_day(self) -> bool:
        today = date.today()
        if today.weekday() >= 5:  # 토(5)·일(6)
            return False
        return today.isoformat() not in self._holidays

    def _within_market_hours(self) -> bool:
        if not self._is_trading_day():
            return False
        now = datetime.now().time()
        open_t = _parse_hm(self.settings.schedule.market_open)
        close_t = _parse_hm(self.settings.schedule.market_close)
        return open_t <= now <= close_t

    def _run_loop(self) -> None:
        while True:
            self.risk.new_day_if_needed()
            if self._state_date != date.today():
                self._reset_daily_state()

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

        if self.risk.day_start_equity is None:
            equity = cash + sum(h.qty * h.cur_price for h in holdings.values())
            self.risk.set_day_start_equity(equity)
            logger.info("당일 기준 평가금액: %s원", f"{equity:,.0f}")

        for code, h in holdings.items():
            if code in self._exited:
                continue  # 매도 주문 체결 대기 중 — 중복 매도 방지
            pos = Position(code=code, name=h.name, qty=h.qty, avg_price=h.avg_price)
            cur_price = h.cur_price
            stop = self.risk.should_stop_loss(pos, cur_price)
            take = self.risk.should_take_profit(pos, cur_price)
            if stop or take:
                self._exit_position(pos, cur_price, "손절" if stop else "익절", auto_trading)

        # 이번 주기 안에서 매수할 때마다 갱신해 보유 한도·예수금을 넘지 않게 한다
        open_positions = len(holdings)

        for item in self.settings.watchlist:
            code = item.code
            # 오늘 청산한 종목은 같은 신호로 당일 재매수하지 않는다
            if code in holdings or code in self._entered or code in self._exited:
                continue
            if not auto_trading and code in self._entry_alerted:
                continue

            candles = self.broker.get_daily_candles(code)
            result = self.strategy.evaluate(candles)
            if result.signal != Signal.BUY:
                continue

            if code not in self._signal_logged:
                db.log_signal(
                    self.settings.db_path, code=code, name=item.name,
                    signal=result.signal.value, reason=result.reason, price_ref=result.price_ref,
                )
                self._signal_logged.add(code)

            if not self.risk.can_open_new_position(open_positions):
                reason = "DAILY_LOSS_HALT" if self.risk.halted else "MAX_POSITIONS"
                self._log_missed_once(code, item.name, reason, result.price_ref)
                continue

            qty = self.risk.position_size(cash, result.price_ref)
            if qty <= 0:
                self._log_missed_once(code, item.name, "INSUFFICIENT_CASH", result.price_ref)
                continue

            if self._enter_position(code, item.name, qty, result, auto_trading):
                open_positions += 1
                cash -= qty * result.price_ref

    def _log_missed_once(self, code: str, name: str, reason: str, price_ref: float) -> None:
        if code in self._missed_logged:
            return
        db.log_missed_opportunity(
            self.settings.db_path, code=code, name=name, reason_missed=reason, price_ref=price_ref,
        )
        self._missed_logged.add(code)

    def _notify(self, text: str) -> None:
        if self.telegram:
            self.telegram.send(text)

    def _enter_position(self, code: str, name: str, qty: int, result, auto_trading: bool) -> bool:
        """매수 주문을 내고, 주문이 접수되면 True를 반환."""
        msg = f"[매수 신호] {name}({code}) {qty}주 @~{result.price_ref:,.0f}원\n사유: {result.reason}"
        if not auto_trading:
            self._entry_alerted.add(code)
            self._notify(msg + "\n(수동모드: 자동주문 안 함)")
            return False

        # 성공·실패 모두 오늘은 다시 시도하지 않는다 (실패 반복 주문 방지)
        self._entered.add(code)
        order = self.broker.buy(code, qty)
        if not order.ok:
            logger.error("매수 주문 실패 %s(%s): %s", name, code, order.message)
            self._notify(msg + f"\n주문 실패: {order.message}\n(오늘은 이 종목 재시도 안 함)")
            return False

        db.log_trade(
            self.settings.db_path, code=code, name=name, side="BUY", qty=qty,
            price=result.price_ref, order_no=order.order_no, reason=result.reason,
            mode=self.settings.kiwoom_mode,
        )
        self._notify(msg + "\n주문 결과: 접수 완료")
        return True

    def _exit_position(self, pos: Position, cur_price: float, reason: str, auto_trading: bool) -> None:
        msg = f"[{reason} 신호] {pos.name}({pos.code}) {pos.qty}주 @~{cur_price:,.0f}원"
        if not auto_trading:
            if pos.code not in self._exit_alerted:
                self._exit_alerted.add(pos.code)
                self._notify(msg + "\n(수동모드: 자동주문 안 함)")
            return

        order = self.broker.sell(pos.code, pos.qty)
        if not order.ok:
            fails = self._exit_failures.get(pos.code, 0) + 1
            self._exit_failures[pos.code] = fails
            logger.error("매도 주문 실패 %s(%s) %d회: %s", pos.name, pos.code, fails, order.message)
            if fails >= MAX_EXIT_FAILURES:
                self._exited.add(pos.code)  # 오늘은 더 시도하지 않음
                self._notify(
                    msg + f"\n매도 주문 {fails}회 연속 실패: {order.message}\n"
                    "자동 재시도를 멈췄습니다. 직접 확인해 주세요."
                )
            return

        self._exited.add(pos.code)
        self._exit_failures.pop(pos.code, None)
        db.log_trade(
            self.settings.db_path, code=pos.code, name=pos.name, side="SELL", qty=pos.qty,
            price=cur_price, order_no=order.order_no, reason=reason, mode=self.settings.kiwoom_mode,
        )
        pnl_amount = (cur_price - pos.avg_price) * pos.qty
        pnl_pct = (cur_price - pos.avg_price) / pos.avg_price * 100 if pos.avg_price else 0.0
        self.risk.record_realized_pnl(pnl_amount)
        halt_note = ""
        if self.risk.halted:
            halt_note = f"\n일일 손실 한도 도달(계좌 대비 {self.risk.daily_pnl_pct:+.2f}%) — 오늘 신규 매수 중지"
        self._notify(
            msg + f" (손익 {pnl_pct:+.2f}%, {pnl_amount:+,.0f}원)\n주문 결과: 접수 완료" + halt_note
        )
