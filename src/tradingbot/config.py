"""환경변수(.env)와 config/settings.yaml을 읽어 하나의 Settings 객체로 합칩니다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS_PATH = ROOT_DIR / "config" / "settings.yaml"


@dataclass
class WatchlistItem:
    code: str
    name: str


@dataclass
class StrategyConfig:
    name: str
    short_ma: int
    long_ma: int
    rsi_period: int
    rsi_buy_lower: float
    rsi_buy_upper: float


@dataclass
class RiskConfig:
    max_positions: int
    capital_per_trade_pct: float
    stop_loss_pct: float
    take_profit_pct: float
    daily_loss_limit_pct: float
    order_type: str


@dataclass
class ScheduleConfig:
    poll_interval_sec: int
    market_open: str
    market_close: str
    holidays: list[str] = field(default_factory=list)  # "YYYY-MM-DD" 휴장일


@dataclass
class Settings:
    kiwoom_mode: str
    telegram_bot_token: str | None
    telegram_chat_id: str | None
    db_path: Path
    log_dir: Path
    watchlist: list[WatchlistItem]
    strategy: StrategyConfig
    risk: RiskConfig
    schedule: ScheduleConfig


def load_settings(settings_path: Path | None = None) -> Settings:
    load_dotenv(ROOT_DIR / ".env")

    path = settings_path or DEFAULT_SETTINGS_PATH
    with open(path, "r", encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f)

    watchlist = [WatchlistItem(**item) for item in raw["watchlist"]]
    strategy = StrategyConfig(**raw["strategy"])
    risk = RiskConfig(**raw["risk"])
    schedule_raw = dict(raw["schedule"])
    schedule_raw["holidays"] = [str(d) for d in (schedule_raw.get("holidays") or [])]
    schedule = ScheduleConfig(**schedule_raw)

    return Settings(
        kiwoom_mode=os.getenv("KIWOOM_MODE", "demo"),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or None,
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID") or None,
        db_path=Path(os.getenv("DB_PATH", "./data/trading.db")),
        log_dir=Path(os.getenv("LOG_DIR", "./logs")),
        watchlist=watchlist,
        strategy=strategy,
        risk=risk,
        schedule=schedule,
    )
