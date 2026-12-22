#!/usr/bin/env bash
# Jetson Docker 준비 (처음 한 번)
#   sudo bash setup_docker.sh                     설치·설정
#   sudo bash setup_docker.sh --dry-run           실행하지 않고 할 일만 보기
#   sudo bash setup_docker.sh --stop-modemmanager USB 동글(/dev/ttyACM*)을 건드리는 ModemManager도 끄기
#
# NVIDIA Jetson Orin Nano 개발자 키트 사용자 가이드의 Docker 설정 순서를 따릅니다.
#   1) Docker + NVIDIA Container Toolkit 설치   2) 기본 런타임을 nvidia로
#   3) 사용자를 docker 그룹에 추가               4) 확인
# 이미 된 단계는 건너뛰므로 여러 번 실행해도 됩니다.
set -euo pipefail

DRY_RUN=0
STOP_MM=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --stop-modemmanager) STOP_MM=1 ;;
        *) sed -n '2,5p' "$0"; exit 1 ;;
    esac
done

DAEMON_JSON="${DAEMON_JSON:-/etc/docker/daemon.json}"
TARGET_USER="${SUDO_USER:-${USER:-}}"

step() { echo; echo "=== $* ==="; }
run()  { echo "+ $*"; [ "$DRY_RUN" -eq 1 ] || bash -c "$*"; }

if [ "$DRY_RUN" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
    echo "관리자 권한이 필요합니다:  sudo bash setup_docker.sh"; exit 1
fi
[ "$DRY_RUN" -eq 1 ] && echo "(--dry-run: 명령을 보여주기만 하고 실행하지 않습니다)"

# ---------------------------------------------------------------- 0. 기기 확인
step "0. Jetson / JetPack 확인"
rel=$(head -n1 /etc/nv_tegra_release 2>/dev/null || true)
echo "${rel:-/etc/nv_tegra_release 없음 – Jetson이 아닌 것 같습니다}"
case "$rel" in
    *R36*|*R35*) ;;
    *R38*|*R39*) echo "⚠️ JetPack 7입니다. Docker 자체는 설치되지만, 이 실습 이미지는 JetPack 6용입니다 (README의 'JetPack 7' 참고)." ;;
    *) if [ "$DRY_RUN" -eq 0 ]; then echo "❌ Jetson(L4T)에서만 실행하세요."; exit 1; fi ;;
esac
avail_gb=$(df -BG --output=avail /var/lib 2>/dev/null | tail -n1 | tr -dc '0-9' || echo 0)
echo "남은 저장 공간(/var/lib): ${avail_gb}GB"
if [ "${avail_gb:-0}" -lt 20 ]; then
    echo "⚠️ 20GB보다 적습니다. 실습 이미지가 수 GB라 공간이 부족할 수 있습니다 (NVMe SSD 권장)."
fi

# ---------------------------------------------------------------- 1. 설치
step "1. Docker + NVIDIA Container Toolkit 설치"
run "apt-get update"
run "apt-get install -y nvidia-container curl jq"
if command -v docker >/dev/null 2>&1; then
    echo "Docker 이미 설치됨: $(docker --version)"
else
    run "curl -fsSL https://get.docker.com | sh"
fi
run "nvidia-ctk runtime configure --runtime=docker"

# ---------------------------------------------------------------- 2. 기본 런타임
step "2. 기본 런타임을 nvidia로 설정"
if [ "$DRY_RUN" -eq 0 ] && [ -f "$DAEMON_JSON" ] && \
   [ "$(jq -r '."default-runtime" // empty' "$DAEMON_JSON")" = "nvidia" ]; then
    echo "이미 설정됨 ($DAEMON_JSON)"
else
    run "[ -s '$DAEMON_JSON' ] || echo '{}' > '$DAEMON_JSON'"
    run "jq '. + {\"default-runtime\": \"nvidia\"}' '$DAEMON_JSON' > '$DAEMON_JSON.tmp' && mv '$DAEMON_JSON.tmp' '$DAEMON_JSON'"
fi
run "systemctl daemon-reload"
run "systemctl restart docker"

# ---------------------------------------------------------------- 3. docker 그룹
step "3. 사용자를 docker 그룹에 추가"
NEED_RELOGIN=0
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
    echo "일반 사용자를 알 수 없어 건너뜁니다 (sudo로 실행하면 자동으로 정해집니다)."
elif id -nG "$TARGET_USER" 2>/dev/null | tr ' ' '\n' | grep -qx docker; then
    echo "$TARGET_USER 은(는) 이미 docker 그룹입니다."
else
    run "usermod -aG docker '$TARGET_USER'"
    NEED_RELOGIN=1
fi
if [ -n "$TARGET_USER" ] && [ "$TARGET_USER" != "root" ] && \
   ! id -nG "$TARGET_USER" 2>/dev/null | tr ' ' '\n' | grep -qx dialout; then
    run "usermod -aG dialout '$TARGET_USER'"      # Jetson에서 직접 USB 동글을 쓸 때 필요
    NEED_RELOGIN=1
fi

# ---------------------------------------------------------------- (선택) ModemManager
if [ "$STOP_MM" -eq 1 ]; then
    step "(선택) ModemManager 끄기"
    if systemctl list-unit-files 2>/dev/null | grep -q '^ModemManager'; then
        run "systemctl disable --now ModemManager"
    else
        echo "ModemManager가 없습니다."
    fi
fi

# ---------------------------------------------------------------- 4. 확인
step "4. 확인"
if [ "$DRY_RUN" -eq 1 ]; then
    echo "+ docker info | grep -i runtimes"
else
    runtimes=$(docker info 2>/dev/null | grep -i -E "runtimes|default runtime" || true)
    echo "$runtimes"
    if echo "$runtimes" | grep -qi nvidia; then
        echo "✅ Docker에서 nvidia 런타임을 쓸 수 있습니다."
    else
        echo "❌ nvidia 런타임이 보이지 않습니다. 위 출력 내용을 확인하세요."; exit 1
    fi
fi

echo
echo "완료."
if [ "$NEED_RELOGIN" -eq 1 ]; then
    echo "👉 그룹 변경을 적용하려면 로그아웃 후 다시 로그인하세요 (또는 재부팅)."
fi
echo "다음: bash run.sh up"
