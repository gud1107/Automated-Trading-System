# 처음부터 끝까지 설치 가이드

이 문서 하나로 "계좌도 없고 API 키도 안 받아본" 상태에서 시작해서
① 키움 계좌/모의투자/API 키 발급 → ② 로컬에서 봇 실행 → ③ 텔레그램 알림 연결
→ ④ 클라우드 VM에 올려 24시간 무인 구동까지 진행합니다.

---

## 1단계: 키움증권 계좌 + REST API 앱키 발급

### 1-1. 증권 계좌가 없다면
키움증권 앱(영웅문S# 등)이나 홈페이지에서 비대면 계좌 개설을 먼저 진행하세요.
이미 계좌가 있다면 이 단계는 건너뜁니다.

### 1-2. REST API 사용 신청
1. https://openapi.kiwoom.com 접속 후 보유 계좌로 로그인
2. "OpenAPI 사용 신청" 진행 (최초 1회)
3. 앱(App) 등록 — 앱 이름은 자유롭게, 용도는 "개인 자동매매/조회" 정도로 기재
4. 등록한 앱에서 **App Key / App Secret** 확인

> **운영(real)과 모의투자(demo)는 키가 다릅니다.** 처음에는 모의투자용만
> 발급받아도 충분합니다. 실전용은 모의투자 검증이 끝난 뒤에 발급받으세요.

### 1-3. 상시모의투자 참가 신청
1. 키움 홈페이지 로그인 상태에서 하단 메뉴 [트레이딩채널] → [모의투자] →
   [상시모의투자] → [주식/선물옵션] → 안내 페이지로 이동
2. 참가 신청 (가상의 모의투자 계좌가 발급됨)
3. 앱 등록 화면에서 이 모의투자 계좌에 연결되는 **모의투자용 App Key/Secret**을
   별도로 발급 (1-2와 별개 키)

> 메뉴 이름/위치는 키움 포털 개편에 따라 달라질 수 있습니다. "모의투자",
> "Open API", "REST API" 키워드로 검색하면 쉽게 찾을 수 있습니다.

### 1-4. 키 보관
발급받은 App Key/Secret은 문자·메일·공유 문서에 남기지 말고, 이 프로젝트의
`.env` 파일(로컬 전용, git에 커밋되지 않음) 또는 `kiwoomcli setup`(OS 자격
증명 저장소)에만 저장하세요.

---

## 2단계: 로컬 개발 환경 준비

### 2-1. Python 3.13+ 설치 (Windows)
```powershell
winget install Python.Python.3.13
```
설치 후 새 터미널에서 확인:
```powershell
python --version
```

### 2-2. 프로젝트 의존성 설치
프로젝트 폴더(`c:\project\Automated Trading System`)에서:
```powershell
pip install -r requirements.txt
```
`kwcli`(키움 REST API 공식 파이썬 패키지)를 포함해 필요한 라이브러리가 설치됩니다.

### 2-3. 인증 설정
두 가지 방법 중 하나를 선택하세요. **둘 다 동시에 설정하지 마세요** (충돌).

**방법 A. `kiwoomcli setup` (권장, 로컬 PC용)**
```powershell
kiwoomcli setup
```
- 별칭(예: `모의계좌`) 입력 → 서버 `[1] demo` 선택 → 1단계에서 받은
  모의투자용 App Key/Secret 입력
- Windows 자격 증명 관리자에 안전하게 저장됨

**방법 B. `.env` 파일 (헤드리스 서버/클라우드 VM용)**
```powershell
Copy-Item .env.example .env
notepad .env
```
`KIWOOM_MODE=demo`, `APP_KEY_MOCK`, `APP_SECRET_MOCK`을 채웁니다.

### 2-4. 동작 확인
```powershell
kiwoomcli auth status
kiwoomcli domestic stocks info --code 005930
```
삼성전자 종목 정보가 조회되면 인증이 정상입니다.

### 2-5. DB 초기화 및 백테스트
```powershell
python scripts\init_db.py
python scripts\run_backtest.py
```
`config/settings.yaml`의 워치리스트 5종목에 대해 과거 일봉 기준 간단한
백테스트 결과가 출력됩니다. (수수료/슬리피지 미반영 — 대략적인 감만 잡는 용도)

### 2-6. 모의투자 실행
```powershell
python scripts\run_live.py
```
`.env`의 `KIWOOM_MODE=demo`인지 반드시 확인하세요. 장중(09:00~15:20)에만
동작하며, `config/settings.yaml`의 `schedule.poll_interval_sec`마다 신호를
점검합니다.

---

## 3단계: 텔레그램 알림/원격제어 연결

1. 텔레그램에서 **@BotFather** 검색 → `/newbot` → 봇 이름 설정 →
   발급된 **토큰**을 `.env`의 `TELEGRAM_BOT_TOKEN`에 입력
2. 본인 챗 ID 확인: 텔레그램에서 **@userinfobot** 검색 → 대화 시작하면
   본인의 숫자 ID가 표시됨 → `.env`의 `TELEGRAM_CHAT_ID`에 입력
3. 만든 봇과 먼저 대화를 한 번 시작해 두세요 (`/start` 등 아무 메시지나).
   텔레그램 정책상 봇이 먼저 사용자에게 말을 걸 수 없기 때문입니다.
4. 봇 실행 후 사용 가능한 명령:
   - `/자동전환` — 자동매매 ON
   - `/수동전환` — 신호만 알림, 주문은 나가지 않음
   - `/일시정지` / `/재개`
   - `/상태` — 현재 자동/수동, 일시정지 여부 확인

---

## 4단계: 클라우드 VM 배포 (오라클 클라우드 무료 티어 예시)

로컬 PC 상시 구동은 정전/인터넷 장애 시 매매가 끊기는 리스크가 있으므로,
상시 자동화가 목적이면 클라우드 VM을 권장합니다.

### 4-1. 오라클 클라우드 무료 인스턴스 생성
1. https://www.oracle.com/cloud/free/ 에서 가입 (신용카드 등록 필요하나
   Always Free 한도 내에서는 과금되지 않음)
2. Compute → Instance 생성
   - Image: **Canonical Ubuntu 24.04** (또는 최신 LTS)
   - Shape: **VM.Standard.A1.Flex** (ARM, Always Free 한도 내 무료)
   - SSH 키 페어 생성/등록 (다운로드한 개인키 보관)
3. 생성 후 공인 IP 확인, 보안 목록(Security List)에서 필요시 포트 개방
   (이 봇은 인바운드 포트가 필요 없음 — 아웃바운드로 키움 API/텔레그램에
   접속하는 구조이므로 기본 설정으로 충분)

### 4-2. VM 접속 및 코드 배치
```bash
ssh -i <다운로드한_개인키> ubuntu@<공인IP>
```
코드를 올리는 방법 두 가지:
- **GitHub 경유(권장)**: 로컬에서 `git init` → `git remote add origin ...` →
  `git push` 후, VM에서 `git clone`
- **scp 직접 복사**: `scp -i <키> -r "c:\project\Automated Trading System" ubuntu@<IP>:~/auto-trading-system`

> `.env`는 `.gitignore`에 포함되어 있어 git에는 올라가지 않습니다.
> VM에서 별도로 `.env`를 만들어야 합니다 (아래 스크립트가 템플릿을 복사해 둡니다).

### 4-3. 셋업 스크립트 실행
```bash
cd ~/auto-trading-system   # scp/clone한 경로
bash deploy/oracle_vm_setup.sh
```
Python 3.13 설치, 가상환경 생성, 의존성 설치, DB 초기화까지 자동으로
진행됩니다. 완료 후 안내에 따라 `.env`를 채우세요:
```bash
nano .env
```

### 4-4. 수동 실행으로 먼저 검증
```bash
source .venv/bin/activate
python scripts/run_live.py
```
텔레그램으로 "트레이딩 봇 시작" 메시지가 오는지, 에러 없이 몇 분간 도는지
확인한 뒤 `Ctrl+C`로 중지합니다.

### 4-5. systemd로 상시 서비스 등록
```bash
sudo cp deploy/tradingbot.service /etc/systemd/system/tradingbot.service
sudo sed -i "s|__APP_DIR__|$HOME/auto-trading-system|g" /etc/systemd/system/tradingbot.service
sudo sed -i "s|__USER__|$USER|g" /etc/systemd/system/tradingbot.service
sudo systemctl daemon-reload
sudo systemctl enable --now tradingbot
```
상태 확인 및 로그:
```bash
sudo systemctl status tradingbot
journalctl -u tradingbot -f
```
이제 VM이 재부팅되어도 봇이 자동으로 다시 시작됩니다.

---

## 5단계: 모바일에서 확인/제어

- **실시간 확인**: 텔레그램 알림만으로 충분합니다 (매수/매도/손절/익절/오류
  모두 메시지로 전송됨).
- **옵션 변경**: 텔레그램 명령(`/자동전환`, `/수동전환`, `/일시정지`, `/재개`)으로
  폰에서 바로 제어 가능합니다.
- **상세 통계 웹 대시보드**는 이 저장소에 아직 없습니다 — `data/trading.db`
  (SQLite)에 거래/신호/놓친기회가 누적되므로, 필요해지면 이 DB를 읽는 간단한
  웹 페이지를 추가로 요청하세요.

---

## 6단계: 모의투자 → 실전 전환 체크리스트

아래를 모두 만족하기 전에는 `KIWOOM_MODE=real`로 바꾸지 마세요.

- [ ] 모의투자로 최소 수개월, 다양한 시장 상황(상승/하락/횡보)을 거치며 운용
- [ ] `missed_opportunities`, `signals`, `trades` 테이블을 검토해 전략
      파라미터(단기/장기 이동평균, RSI 구간, 손절/익절 폭)를 실측 데이터로 조정
- [ ] 일일 손실 한도(`daily_loss_limit_pct`)가 실제로 발동해 정상적으로
      당일 매매를 멈추는지 확인
- [ ] 텔레그램 `/일시정지`, `/수동전환` 이 즉시 반영되는지 확인
- [ ] 실전용 App Key/Secret을 별도 발급받아 `.env`에 설정 (모의투자 키와
      절대 혼동하지 말 것)
- [ ] 처음에는 `capital_per_trade_pct`를 매우 작게 설정해 소액으로 시작
