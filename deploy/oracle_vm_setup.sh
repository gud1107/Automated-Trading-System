#!/usr/bin/env bash
# ============================================================
# 오라클 클라우드(또는 유사 Ubuntu VM)에서 트레이딩 봇을 상시 구동하기 위한
# 초기 셋업 스크립트. VM에 SSH 접속한 뒤 이 스크립트를 실행하세요.
#
# 전제:
#   - 이 저장소를 본인 GitHub 등에 push해 두었거나, scp로 VM에 복사해 둘 것.
#   - REPO_URL 환경변수로 git 저장소 주소를 넘기거나, 아래 변수를 직접 수정.
#
# 사용법:
#   REPO_URL=https://github.com/<you>/<repo>.git bash oracle_vm_setup.sh
# ============================================================
set -euo pipefail

REPO_URL="${REPO_URL:-}"
APP_DIR="${APP_DIR:-$HOME/auto-trading-system}"

echo "== 1) 시스템 패키지 업데이트 =="
sudo apt-get update -y
sudo apt-get install -y git curl build-essential

echo "== 2) uv (Python 패키지/버전 관리자) 설치 =="
if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv --version

echo "== 3) Python 3.13 설치 (uv가 관리) =="
uv python install 3.13

echo "== 4) 프로젝트 코드 준비 =="
if [ -n "$REPO_URL" ]; then
  if [ -d "$APP_DIR/.git" ]; then
    echo "이미 클론됨: $APP_DIR (git pull로 갱신)"
    git -C "$APP_DIR" pull
  else
    git clone "$REPO_URL" "$APP_DIR"
  fi
else
  echo "REPO_URL이 지정되지 않았습니다. $APP_DIR 에 코드를 scp로 직접 복사한 뒤 다시 실행하세요."
  mkdir -p "$APP_DIR"
fi

cd "$APP_DIR"

echo "== 5) 가상환경 + 의존성 설치 =="
uv venv --python 3.13
# shellcheck disable=SC1091
source .venv/bin/activate
uv pip install -r requirements.txt

echo "== 6) .env 준비 =="
if [ ! -f .env ]; then
  cp .env.example .env
  echo ">>> .env 파일을 생성했습니다. nano .env 로 열어 APP_KEY_MOCK/APP_SECRET_MOCK,"
  echo ">>> TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID를 채워 넣으세요."
fi

echo "== 7) DB 초기화 =="
python scripts/init_db.py

echo "== 8) systemd 서비스 등록 (선택) =="
echo "deploy/tradingbot.service 를 참고해 /etc/systemd/system/tradingbot.service 로 설치하면"
echo "재부팅 후에도 자동으로 봇이 재시작됩니다. 아래 명령을 참고하세요:"
echo ""
echo "  sudo cp deploy/tradingbot.service /etc/systemd/system/tradingbot.service"
echo "  sudo sed -i \"s|__APP_DIR__|$APP_DIR|g\" /etc/systemd/system/tradingbot.service"
echo "  sudo sed -i \"s|__USER__|$USER|g\" /etc/systemd/system/tradingbot.service"
echo "  sudo systemctl daemon-reload"
echo "  sudo systemctl enable --now tradingbot"
echo ""
echo "== 셋업 완료 =="
echo ".env를 채운 뒤, 먼저 수동으로 실행해 정상 동작을 확인하세요:"
echo "  cd $APP_DIR && source .venv/bin/activate && python scripts/run_live.py"
