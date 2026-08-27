"""DB 스키마 초기화. 사용법: python scripts/init_db.py"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tradingbot.config import load_settings  # noqa: E402
from tradingbot.db.models import init_db  # noqa: E402


def main() -> None:
    settings = load_settings()
    init_db(settings.db_path)
    print(f"DB 초기화 완료: {settings.db_path}")


if __name__ == "__main__":
    main()
