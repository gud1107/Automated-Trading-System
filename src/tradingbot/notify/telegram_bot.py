"""
텔레그램 알림 + 원격 제어(자동/수동 전환, 일시정지)를 위한 가벼운 클라이언트.
python-telegram-bot 같은 무거운 프레임워크 대신 requests 기반 롱폴링으로 구현
(의존성 최소화, 동작 방식을 투명하게 유지).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

import requests

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org/bot{token}"


@dataclass
class BotState:
    """메인 트레이딩 루프 스레드와 공유하는 제어 상태."""

    auto_trading_enabled: bool = True
    paused: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def toggle_auto(self, value: bool) -> None:
        with self.lock:
            self.auto_trading_enabled = value

    def toggle_pause(self, value: bool) -> None:
        with self.lock:
            self.paused = value


class TelegramBot:
    def __init__(self, token: str, chat_id: str, state: BotState):
        self.token = token
        self.chat_id = str(chat_id)
        self.state = state
        self._base = API_BASE.format(token=token)
        self._offset = 0
        self._stop = threading.Event()

    def send(self, text: str) -> None:
        try:
            requests.post(
                f"{self._base}/sendMessage",
                json={"chat_id": self.chat_id, "text": text},
                timeout=10,
            )
        except requests.RequestException as exc:
            logger.warning("텔레그램 전송 실패: %s", exc)

    def start_polling(self) -> None:
        thread = threading.Thread(target=self._poll_loop, daemon=True, name="telegram-poll")
        thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            try:
                resp = requests.get(
                    f"{self._base}/getUpdates",
                    params={"offset": self._offset + 1, "timeout": 20},
                    timeout=25,
                )
                data = resp.json()
                for update in data.get("result", []):
                    self._offset = update["update_id"]
                    self._handle_update(update)
            except requests.RequestException as exc:
                logger.warning("텔레그램 polling 오류: %s", exc)
                time.sleep(5)

    def _handle_update(self, update: dict) -> None:
        message = update.get("message") or {}
        text = (message.get("text") or "").strip()
        chat_id = str(message.get("chat", {}).get("id", ""))
        if chat_id != self.chat_id:
            return  # 등록된 chat_id 외 명령은 무시 (제3자 원격제어 방지)

        commands = {
            "/자동전환": self._cmd_auto_on,
            "/수동전환": self._cmd_auto_off,
            "/일시정지": self._cmd_pause,
            "/재개": self._cmd_resume,
            "/상태": self._cmd_status,
        }
        handler = commands.get(text)
        if handler:
            handler()

    def _cmd_auto_on(self) -> None:
        self.state.toggle_auto(True)
        self.send("자동매매 모드로 전환했습니다.")

    def _cmd_auto_off(self) -> None:
        self.state.toggle_auto(False)
        self.send("수동(신호 알림만) 모드로 전환했습니다.")

    def _cmd_pause(self) -> None:
        self.state.toggle_pause(True)
        self.send("일시정지했습니다. /재개 로 다시 시작하세요.")

    def _cmd_resume(self) -> None:
        self.state.toggle_pause(False)
        self.send("재개했습니다.")

    def _cmd_status(self) -> None:
        with self.state.lock:
            auto = self.state.auto_trading_enabled
            paused = self.state.paused
        self.send(f"자동매매: {'ON' if auto else 'OFF'} / 일시정지: {'예' if paused else '아니오'}")
