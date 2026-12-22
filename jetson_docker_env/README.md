# Jetson Docker 실습 환경

Jetson에서 GPU·카메라·USB 장치를 쓰는 파이썬 실습 환경을 Docker 컨테이너 하나로 구성합니다.
브라우저로 JupyterLab에 접속해서 씁니다.

**들어 있는 것**

| 구분 | 내용 |
|---|---|
| 바탕 이미지 | `ultralytics/ultralytics:latest-jetson-jetpack6` (Ultralytics 공식 Jetson 이미지) |
| AI | PyTorch(GPU), torchvision, Ultralytics YOLO (바탕 이미지에 포함) |
| 카메라·영상 | OpenCV (바탕 이미지에 포함), v4l-utils |
| 장치 통신 | pyserial (USB 시리얼·동글), bleak (블루투스 BLE), usbutils |
| 노트북 | JupyterLab, ipywidgets(버튼·슬라이더), ipyevents(키보드 입력) |
| 기타 | 한글 글꼴(NanumGothic) |

- 대상: **Jetson Orin Nano / Orin NX / AGX Orin + JetPack 6.x (L4T R36)**. JetPack 5는 바탕 이미지만 자동으로 바꿔서 됩니다.
  JetPack 버전 확인: `cat /etc/nv_tegra_release` → `R36`이면 JetPack 6
- 작업 폴더(기본 `./workspace`)가 컨테이너의 `/workspace`에 그대로 연결됩니다. 노트북, 코드, 데이터, 모델이 모두 Jetson 폴더에 남고, 컨테이너를 지워도 사라지지 않습니다.
- 컨테이너가 GPU, USB 시리얼(`/dev/ttyACM*`, `/dev/ttyUSB*`), 웹캠(`/dev/video*`)을 직접 씁니다.

## 1. Docker 준비 (처음 한 번)

```bash
sudo bash setup_docker.sh
```
끝나면 **로그아웃 후 다시 로그인**하세요 (docker 그룹 적용). 실행 전에 할 일만 보려면 `sudo bash setup_docker.sh --dry-run`.

스크립트가 하는 일 (NVIDIA Orin Nano 개발자 키트 사용자 가이드의 Docker 설정 순서와 같음, 이미 된 단계는 건너뜀):

1. Docker와 NVIDIA Container Toolkit 설치 (`nvidia-container`, Docker 공식 설치 스크립트), Docker에 nvidia 런타임 등록
2. 기본 런타임을 nvidia로 설정 (`/etc/docker/daemon.json`의 다른 설정은 유지)
3. 사용자를 `docker` 그룹(sudo 없이 docker 사용)과 `dialout` 그룹(USB 시리얼 장치 사용)에 추가
4. `docker info`에 nvidia 런타임이 보이는지 확인

옵션 `--stop-modemmanager`: `/dev/ttyACM*` USB 동글을 쓸 때, 장치를 모뎀으로 착각해 건드리는 ModemManager를 끕니다.

바탕 이미지가 수 GB라 저장 공간이 넉넉해야 합니다 (스크립트가 20GB 미만이면 알려줌). NVMe SSD를 권장합니다.

## 2. 시작

```bash
cd jetson_docker_env
export JUPYTER_TOKEN=원하는암호     # 접속 암호. 안 정하면 'jetson'
bash run.sh up                     # 처음엔 이미지를 받고 빌드하느라 오래 걸림
```
끝나면 주소가 나옵니다. 다른 PC 브라우저에서 `http://<Jetson IP>:8888/lab?token=<암호>`로 접속하세요.

이미 있는 프로젝트 폴더를 그대로 쓰려면 작업 폴더를 지정합니다.
```bash
WORKSPACE_DIR=~/my_project bash run.sh up
```

환경 점검:
```bash
bash run.sh check
```
`PyTorch GPU`가 ✅이면 GPU를 쓸 수 있습니다. 웹캠·USB 장치는 꽂혀 있을 때 표시됩니다.

| 명령 | 하는 일 |
|---|---|
| `bash run.sh up` | 빌드(처음 한 번) 후 시작 |
| `bash run.sh check` | GPU·카메라·USB 장치·글꼴 점검 |
| `bash run.sh shell` | 컨테이너 안 터미널 |
| `bash run.sh logs` | Jupyter 로그 |
| `bash run.sh down` | 정지 |

컨테이너는 `restart: unless-stopped`로 설정되어 있어, 한 번 시작하면 Jetson을 재부팅해도 자동으로 다시 켜집니다. 끄려면 `down`.

## 3. 사용할 때 알아 둘 것

- **컨테이너 안에서 `pip install torch`나 `pip install opencv-python`은 하지 마세요.** GPU 버전이 일반 버전으로 바뀔 수 있습니다. 다른 패키지는 노트북에서 `%pip install 패키지`로 추가할 수 있습니다(컨테이너를 다시 만들면 사라지므로, 계속 쓸 것은 `Dockerfile`에 추가).
- **화면 창(`cv2.imshow`)** 은 Jetson에 모니터가 연결되어 있어야 보입니다. `run.sh up`이 창 표시를 허용(`xhost`)해 줍니다. 다른 PC 브라우저로만 쓸 때는 노트북 안에 이미지를 표시하세요.
- **USB 장치·웹캠·8888 포트는 한 번에 한 프로그램만** 쓸 수 있습니다. Jetson에서 직접 띄운 Jupyter나 다른 프로그램이 쓰고 있으면 먼저 끄세요.
- 컨테이너가 만든 파일은 root 소유가 됩니다. Jetson에서 지우거나 고칠 때 권한 오류가 나면 `sudo chown -R $USER workspace`

## 4. 문제 해결

| 증상 | 확인할 것 |
|---|---|
| PyTorch GPU ❌ | `sudo bash setup_docker.sh`를 다시 실행해 4단계에서 nvidia 런타임이 ✅인지, JetPack 6(R36)인지 |
| USB 시리얼 장치가 안 보임 | Jetson에서 `ls /dev/ttyACM* /dev/ttyUSB*`로 보이는지. 다른 프로그램이 쓰고 있지 않은지. `ttyACM` 장치가 이상하게 동작하면 `sudo systemctl stop ModemManager` |
| 웹캠 ❌ | Jetson에서 `ls /dev/video*`. 다른 프로그램이 웹캠을 잡고 있지 않은지 |
| 접속이 안 됨 | `bash run.sh logs`로 Jupyter가 떴는지. Jetson에서 이미 8888 포트를 쓰는 Jupyter가 있으면 끄기 |
| 장치 권한 오류가 계속 남 | `docker-compose.yml`의 `device_cgroup_rules` 대신 `privileged: true`를 넣어 보기 (모든 장치를 허용하므로 마지막 수단) |
| 이미지를 처음부터 다시 만들기 | `docker compose build --no-cache` |

## 5. JetPack 버전별

| JetPack | 방법 |
|---|---|
| 6.x (R36) | 그대로 사용 |
| 5.x (R35) | `run.sh`가 자동으로 `latest-jetson-jetpack5`로 바꿔서 빌드 |
| 7.x (R38/R39) | 아래 참고 |

**JetPack 7:** Orin용 JetPack 7 컨테이너는 아직 검증된 공개 이미지가 없습니다. Ultralytics는 JetPack 7.2의 Orin에는 따로 컨테이너 검증이 필요하다고 안내합니다. 최근 NGC PyTorch 컨테이너에는 Orin Nano GPU(Compute Capability 8.7)용 코드가 빠졌다는 보고도 있습니다.
그래서 JetPack 7에서는 Jetson에 직접 설치해서 쓰는 쪽을 권장하며, `run.sh`도 JetPack 7을 감지하면 멈춥니다.

## 파일

| 파일 | 역할 |
|---|---|
| `Dockerfile` | 이미지 만들기 (바탕 이미지 + 추가 패키지 + 한글 글꼴) |
| `docker-compose.yml` | GPU·USB 장치·웹캠·블루투스·화면 연결, Jupyter 실행 설정 |
| `setup_docker.sh` | Docker 준비 (처음 한 번, `sudo`) |
| `run.sh` | 시작·점검·정지 |
| `check_env.py` | 컨테이너 안 환경 점검 (이미지에 함께 들어감) |
| `.dockerignore` | 빌드할 때 작업 폴더를 보내지 않도록 제외 |
| `workspace/` | 기본 작업 폴더 (컨테이너의 `/workspace`) |
