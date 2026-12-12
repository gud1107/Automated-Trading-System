# 주식 자동매매 봇 (키움 REST API · 모의투자)

키움증권 공식 REST API(PyPI `kwcli` 패키지)를 사용해 영웅문 모의투자 계좌와
연동하는 완전자동 단일전략 매매 봇입니다. 규칙 기반(이동평균 골든크로스 +
RSI) 전략으로 시작하며, 손절/익절/포지션 사이징/일일 손실 한도를 갖춘
리스크 관리 계층과 텔레그램 알림·원격제어를 포함합니다.

> **처음 실행 전 반드시 [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)를 순서대로 따라가세요.**
> 앱키 발급, 모의투자 신청, 로컬 실행, 클라우드 VM 배포까지 단계별로 안내합니다.

## 왜 이렇게 만들었는가 (설계 원칙)

- **급등주 스캘핑이 아니라 저평가 우량주 단타부터.** 슬리피지/유동성 리스크가
  낮은 일봉 기준 전략으로 시작하고, 워치리스트는 대형 우량주 위주입니다.
- **전략과 리스크 관리를 분리.** `strategy/`는 "진입 신호"만 내고, 손절/익절/
  포지션 크기/동시보유 제한/일일 손실 한도는 전부 `risk/risk_manager.py`가
  전담합니다. 전략이 아무리 좋아도 리스크 관리 없이는 자동매매를 하지 않는다는
  원칙을 코드 구조로 강제한 것입니다.
- **자동/수동 전환과 예산(금액설정)은 하나의 흐름.** 텔레그램 명령으로 자동↔수동을
  실시간 전환할 수 있고, 수동 모드에서는 신호만 알림으로 오고 주문은 나가지 않습니다.
- **"매수각이었지만 못 산 종목"을 기록.** 신호는 났지만 리스크 한도에 걸려
  실제 주문으로 못 이어진 경우를 `missed_opportunities` 테이블에 남겨 전략
  튜닝에 씁니다.
- **키움 REST API를 벤더링(코드 복사)하지 않고 공식 PyPI 패키지(`kwcli`)에
  의존합니다.** 인증/토큰 캐싱/재발급은 그 패키지가 처리하고, 이 프로젝트는
  필요한 몇 개 엔드포인트만 얇게 감쌉니다. ([src/tradingbot/broker/kiwoom_broker.py](src/tradingbot/broker/kiwoom_broker.py))

## 구조

```
config/settings.yaml         워치리스트, 전략/리스크 파라미터
src/tradingbot/
  broker/kiwoom_broker.py    키움 REST API 어댑터 (주문/잔고/시세)
  strategy/ma_rsi.py         기본 전략: MA 골든크로스 + RSI
  risk/risk_manager.py       손절/익절/포지션 사이징/일일 손실 한도
  core/engine.py             메인 루프 (신호 → 리스크 체크 → 주문 → 로그)
  db/models.py               SQLite 로그 (거래/신호/놓친 기회)
  notify/telegram_bot.py     알림 + 원격제어(/자동전환 /수동전환 /일시정지 /재개 /상태)
  backtest/engine.py         과거 데이터 단순 백테스트
scripts/                     실행 진입점 (run_live.py, run_backtest.py, init_db.py)
deploy/                      오라클 클라우드 등 VM 배포용 스크립트/systemd 유닛
tests/                       전략·리스크 매니저 단위 테스트 (API 호출 없이 검증)
```

## 빠른 시작 (로컬)

```bash
# 1) Python 3.13+ 설치 확인
python --version

# 2) 의존성 설치
pip install -r requirements.txt

# 3) 인증 설정 — kiwoomcli setup (대화형, OS 자격 증명 저장소에 저장) 권장
kiwoomcli setup

# 4) 설정 파일 확인/수정
#    config/settings.yaml (워치리스트/전략/리스크)
#    .env (텔레그램 등 — kiwoomcli setup을 썼다면 APP_KEY류는 비워둬도 됨)
cp .env.example .env

# 5) DB 초기화
python scripts/init_db.py

# 6) 백테스트로 먼저 감 잡기
python scripts/run_backtest.py

# 7) 모의투자 실행 (.env의 KIWOOM_MODE=demo 확인)
python scripts/run_live.py
```

## 안전장치 요약

- `KIWOOM_MODE=demo`가 기본값입니다. `real`로 바꾸면 대화형 터미널에서는
  `YES` 입력을, 비대화형(systemd 등)에서는 `CONFIRM_REAL=YES` 환경변수를
  요구합니다.
- 일일 누적 실현손실이 당일 시작 계좌 평가금액 대비 `daily_loss_limit_pct`를 넘으면 당일 자동매매가 자동
  중지됩니다.
- 텔레그램에서 `/일시정지`로 즉시 멈추고 `/수동전환`으로 신호만 받아볼 수
  있습니다.

## 클라우드 배포

`deploy/oracle_vm_setup.sh` 와 `deploy/tradingbot.service`를 참고하세요.
자세한 절차는 [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)의 "4단계: 클라우드 VM 배포"에 있습니다.

## 면책 및 주의

- 이 코드는 교육/연구 목적의 출발점이며, 투자 손익에 대한 책임은 전적으로
  사용자 본인에게 있습니다. 반드시 모의투자에서 충분히(최소 수개월) 검증한
  뒤에만 실전 전환을 고려하세요.
- 키움 REST API의 정확한 필드/응답 스펙은 버전에 따라 바뀔 수 있습니다.
  `src/tradingbot/broker/kiwoom_broker.py` 상단 주석에 확인 시점(2026-08)과
  참고한 api_id를 남겨두었으니, 실전 연동 전 공식 문서로 재검증하세요.
