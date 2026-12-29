#!/usr/bin/env bash
# Jetson 실습 컨테이너 관리
#   bash run.sh up      시작 → Jupyter 주소 표시 (이미지가 없을 때만 다운로드·빌드)
#                       다른 폴더를 쓰려면: WORKSPACE_DIR=~/my_project bash run.sh up
#   bash run.sh check   컨테이너 안에서 GPU·동글·웹캠 점검
#   bash run.sh shell   컨테이너 안 터미널 (python3 스크립트 실행 등)
#   bash run.sh logs    Jupyter 로그 보기
#   bash run.sh down    정지 (이미지는 남음)
#   bash run.sh build   이미지 다시 만들기 (Dockerfile을 고쳤을 때만, 인터넷 필요)
set -euo pipefail
cd "$(dirname "$0")"               # docker-compose.yml이 있는 폴더
IMAGE="jetson-lab:latest"          # docker-compose.yml의 image와 같아야 함

compose() {
    if docker compose version >/dev/null 2>&1; then docker compose "$@"; else docker-compose "$@"; fi
}

check_host() {
    local rel
    rel=$(head -n1 /etc/nv_tegra_release 2>/dev/null || true)
    echo "Jetson: ${rel:-알 수 없음 (/etc/nv_tegra_release 없음)}"
    case "$rel" in
        *R36*) ;;                                                     # JetPack 6: 기본 설정 그대로
        *R35*) export BASE_IMAGE="${BASE_IMAGE:-ultralytics/ultralytics:latest-jetson-jetpack5}"
               echo "JetPack 5 → 바탕 이미지 $BASE_IMAGE" ;;
        *R38*|*R39*)
               echo "⚠️ JetPack 7입니다. Orin용 JetPack 7 공개 이미지는 아직 검증되지 않아 이 설정은 JetPack 6 전용입니다."
               echo "   README.md의 'JetPack 7' 항목을 보세요."; exit 1 ;;
        *)     echo "⚠️ JetPack 버전을 확인하지 못했습니다. JetPack 6 설정으로 계속합니다." ;;
    esac
    if ! docker info 2>/dev/null | grep -qi "runtimes:.*nvidia"; then
        echo "❌ Docker에 nvidia 런타임이 없습니다. 먼저  sudo bash setup_docker.sh  를 실행하세요."; exit 1
    fi
    if pgrep -f "jupyter.*8888" >/dev/null 2>&1 && ! compose ps -q lab 2>/dev/null | grep -q .; then
        echo "⚠️ Jetson에서 이미 Jupyter가 8888 포트로 실행 중일 수 있습니다. 끄지 않으면 컨테이너 Jupyter가 시작되지 않습니다."
    fi
}

cmd="${1:-up}"
case "$cmd" in
    up)
        check_host
        ws="${WORKSPACE_DIR:-./workspace}"
        mkdir -p "$ws"                 # 없으면 만들기 (Docker가 root 소유로 만드는 것 방지)
        echo "작업 폴더: $(cd "$ws" && pwd)  →  컨테이너 /workspace"
        if [ -n "${DISPLAY:-}" ] && command -v xhost >/dev/null; then xhost +local:root >/dev/null 2>&1 || true; fi
        if docker image inspect "$IMAGE" >/dev/null 2>&1; then
            echo "이미 만든 이미지를 사용합니다 (다운로드 없음)."
        else
            echo "이미지가 없어 처음 한 번 다운로드하고 만듭니다. 오래 걸립니다."
            compose build
        fi
        compose up -d
        ip=$(hostname -I 2>/dev/null | awk '{print $1}')
        echo
        echo "✅ 시작됨. 브라우저에서 접속하세요:"
        echo "   http://${ip:-<Jetson IP>}:8888/lab?token=${JUPYTER_TOKEN:-jetson}"
        echo "   (Jetson 화면에서 직접: http://localhost:8888/lab?token=${JUPYTER_TOKEN:-jetson})"
        ;;
    check) compose exec lab python3 /opt/env/check_env.py ;;
    shell) compose exec lab bash ;;
    logs)  compose logs -f lab ;;
    down)  compose down ;;
    build) check_host; compose build; echo "✅ 완료. 적용하려면  bash run.sh up" ;;
    *)     sed -n '2,9p' run.sh; exit 1 ;;
esac
