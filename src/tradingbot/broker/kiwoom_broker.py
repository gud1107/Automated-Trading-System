"""
키움증권 공식 REST API 파이썬 패키지(PyPI `kwcli`, import 이름 `kiwoom`) 위에
얹는 얇은 브로커 어댑터.

이 모듈은 kwcli가 제공하는 인증(App Key/Secret -> 접근토큰 발급/캐싱/자동 재발급)과
HTTP 클라이언트를 그대로 사용하고, 우리 시스템에 필요한 몇 개 엔드포인트만 감쌉니다.
kwcli 자체를 복제/포함하지 않고 정식 배포 채널(pip install kwcli)로 의존합니다.

인증은 kwcli 규약을 따릅니다 (요약):
  - 환경변수 KIWOOM_MODE=demo|real
  - demo: APP_KEY_MOCK / APP_SECRET_MOCK
  - real: APP_KEY / APP_SECRET
  (또는 `kiwoomcli setup`으로 OS 자격 증명 저장소에 저장 — 로컬 PC에서는 이 방식 권장)

참고한 api_id / 엔드포인트 (키움증권 공식 REST API 저장소 기준, 2026-08 확인):
  - POST /oauth2/token                    : 접근토큰 발급 (kwcli가 내부에서 자동 처리)
  - POST /api/dostk/ordr   kt10000        : 주식 매수주문
  - POST /api/dostk/ordr   kt10001        : 주식 매도주문
  - POST /api/dostk/acnt   kt00018        : 계좌평가잔고내역요청 (보유종목)
  - POST /api/dostk/acnt   kt00001        : 예수금상세현황요청 (주문가능 현금)
  - POST /api/dostk/mrkcond ka10005       : 주식일주월시분요청 (일봉 OHLCV)

주의: 정확한 필드/응답 스펙은 버전에 따라 바뀔 수 있습니다. 실전 자금 연동 전
반드시 `kiwoomcli` 및 공식 문서(openapi.kiwoom.com)로 재검증하세요. 이 모듈은
방어적으로 파싱(.get, 기본값)하도록 작성했지만 필드명이 바뀌면 조용히 0/빈 값을
반환할 수 있으므로, 최초 연동 시 로그를 반드시 확인하세요.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal, Optional

from kiwoom import KiwoomError, get_client

logger = logging.getLogger(__name__)

OrderSide = Literal["buy", "sell"]

_ORDER_API_ID = {"buy": "kt10000", "sell": "kt10001"}
_ORDER_PATH = "/api/dostk/ordr"
_ACCOUNT_PATH = "/api/dostk/acnt"
_MARKET_PATH = "/api/dostk/mrkcond"

_TRDE_TP_MARKET = "3"  # 시장가
_TRDE_TP_LIMIT = "0"   # 보통(지정가)

_BALANCE_API_ID = "kt00018"
_DEPOSIT_API_ID = "kt00001"
_DAILY_CANDLE_API_ID = "ka10005"

_MAX_CANDLE_PAGES = 3  # 페이지당 반환량이 넉넉하다는 전제하에, long_ma 계산에 필요한 만큼만


def _to_float(value, default: float = 0.0) -> float:
    if value is None:
        return default
    text = str(value).strip().replace(",", "")
    if not text:
        return default
    try:
        return float(text)
    except ValueError:
        return default


def _to_int(value, default: int = 0) -> int:
    return int(_to_float(value, default))


@dataclass
class OrderResult:
    ok: bool
    order_no: Optional[str]
    message: str
    raw: dict


@dataclass
class Candle:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Holding:
    code: str
    name: str
    qty: int
    avg_price: float
    cur_price: float


class KiwoomBroker:
    """모의/실전 계좌에 대해 시세 조회·주문·잔고 조회를 수행하는 어댑터."""

    def __init__(self, exchange: str = "KRX"):
        self.exchange = exchange
        self._client = get_client()

    # ---------------- 주문 ----------------
    def place_order(self, side: OrderSide, stock_code: str, qty: int) -> OrderResult:
        """시장가 주문만 지원 (MVP). 지정가는 이후 확장 지점."""
        body = {
            "dmst_stex_tp": self.exchange,
            "stk_cd": stock_code,
            "ord_qty": str(qty),
            "trde_tp": _TRDE_TP_MARKET,
            "ord_uv": "",
            "cond_uv": "",
        }
        try:
            resp = self._client.fetch_page(api_id=_ORDER_API_ID[side], path=_ORDER_PATH, body=body)
        except KiwoomError as exc:
            logger.error("주문 실패(%s %s x%d주): %s", side, stock_code, qty, exc)
            return OrderResult(ok=False, order_no=None, message=str(exc), raw={})

        data = resp.body
        ok = data.get("return_code") in (None, 0)
        message = str(data.get("return_msg", "") or ("정상" if ok else "실패"))
        return OrderResult(ok=ok, order_no=data.get("ord_no"), message=message, raw=data)

    def buy(self, stock_code: str, qty: int) -> OrderResult:
        return self.place_order("buy", stock_code, qty)

    def sell(self, stock_code: str, qty: int) -> OrderResult:
        return self.place_order("sell", stock_code, qty)

    # ---------------- 계좌 조회 ----------------
    def get_cash_balance(self) -> int:
        """주문가능 현금(원화 예수금 기준 추정치)을 반환."""
        body = {"qry_tp": "3"}  # 3: 추정조회
        try:
            resp = self._client.fetch_page(api_id=_DEPOSIT_API_ID, path=_ACCOUNT_PATH, body=body)
        except KiwoomError as exc:
            logger.error("예수금 조회 실패: %s", exc)
            return 0

        rows = resp.body.get("stk_entr_prst") or []
        for row in rows:
            if row.get("crnc_cd") == "KRW":
                return _to_int(row.get("ord_alow_amt_entr") or row.get("pymn_alow_amt"))
        # KRW 행을 못 찾으면 첫 행이라도 시도
        if rows:
            return _to_int(rows[0].get("ord_alow_amt_entr") or rows[0].get("pymn_alow_amt"))
        return 0

    def get_holdings(self) -> list[Holding]:
        body = {"qry_tp": "2", "dmst_stex_tp": self.exchange}  # 2: 개별
        try:
            resp = self._client.fetch_page(api_id=_BALANCE_API_ID, path=_ACCOUNT_PATH, body=body)
        except KiwoomError as exc:
            logger.error("잔고 조회 실패: %s", exc)
            return []

        rows = resp.body.get("acnt_evlt_remn_indv_tot") or []
        holdings: list[Holding] = []
        for row in rows:
            qty = _to_int(row.get("rmnd_qty"))
            if qty <= 0:
                continue
            holdings.append(
                Holding(
                    code=str(row.get("stk_cd", "")).strip(),
                    name=str(row.get("stk_nm", "")).strip(),
                    qty=qty,
                    avg_price=_to_float(row.get("pur_pric")),
                    cur_price=_to_float(row.get("cur_prc")),
                )
            )
        return holdings

    # ---------------- 시세 ----------------
    def get_daily_candles(self, stock_code: str) -> list[Candle]:
        """일봉 OHLCV를 오래된 순으로 정렬해 반환."""
        body = {"stk_cd": stock_code}
        candles: dict[str, Candle] = {}
        next_cont_yn, next_key = None, None

        for _ in range(_MAX_CANDLE_PAGES):
            try:
                resp = self._client.fetch_page(
                    api_id=_DAILY_CANDLE_API_ID,
                    path=_MARKET_PATH,
                    body=body,
                    cont_yn=next_cont_yn,
                    next_key=next_key,
                )
            except KiwoomError as exc:
                logger.error("일봉 조회 실패(%s): %s", stock_code, exc)
                break

            rows = resp.body.get("stk_ddwkmm") or []
            for row in rows:
                date = str(row.get("date", "")).strip()
                if not date:
                    continue
                candles[date] = Candle(
                    date=date,
                    open=_to_float(row.get("open_pric")),
                    high=_to_float(row.get("high_pric")),
                    low=_to_float(row.get("low_pric")),
                    close=_to_float(row.get("close_pric")),
                    volume=_to_float(row.get("trde_qty")),
                )

            next_cont_yn = resp.continuation.cont_yn
            next_key = resp.continuation.next_key
            if next_cont_yn != "Y":
                break

        return [candles[d] for d in sorted(candles)]
