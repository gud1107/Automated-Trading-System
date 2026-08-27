"""실전/모의 매매 봇 실행 진입점. 사용법: python scripts/run_live.py

real 모드 확인 절차:
  - 대화형 터미널(TTY)에서는 'YES' 입력을 요구해 실수로 실전 자금이 움직이는 것을 막는다.
  - systemd 등 비대화형 환경(TTY 없음)에서는 입력을 받을 수 없으므로, 대신 환경변수
    CONFIRM_REAL=YES 가 명시적으로 설정된 경우에만 시작한다. 이 환경변수를 무심코
    항상 켜두지 말 것 — 실전 배포를 의도할 때만 EnvironmentFile(.env)에 추가하세요.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.config import load_settings  # noqa: E402
from tradingbot.core.engine import TradingEngine  # noqa: E402
from tradingbot.logging_setup import setup_logging  # noqa: E402


def _confirm_real_mode() -> bool:
    if sys.stdin.isatty():
        confirm = input("[WARNING] 실전투자(real) 모드입니다. 계속하려면 'YES'를 입력하세요: ")
        return confirm == "YES"
    return os.getenv("CONFIRM_REAL") == "YES"


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_dir)

    if settings.kiwoom_mode == "real" and not _confirm_real_mode():
        print("취소되었습니다 (real 모드 확인 실패).")
        return

    engine = TradingEngine(settings)
    engine.start()


if __name__ == "__main__":
    main()
