# Jetson Orin 실습 환경 (JetPack 6)
#
# 바탕 이미지: Ultralytics 공식 Jetson 이미지 (PyTorch GPU, torchvision, OpenCV, ultralytics 포함)
#   JetPack 6 (L4T R36.x) → ultralytics/ultralytics:latest-jetson-jetpack6  (기본값)
#   JetPack 5 (L4T R35.x) → ultralytics/ultralytics:latest-jetson-jetpack5  (run.sh가 자동으로 바꿈)
# PyTorch·OpenCV는 바탕 이미지 것을 그대로 쓰고 다시 설치하지 않습니다 (GPU 버전이 일반 버전으로 바뀌는 것을 막기 위해).
ARG BASE_IMAGE=ultralytics/ultralytics:latest-jetson-jetpack6
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# 한글 글꼴(화면 표시), 카메라·USB 점검 도구
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-nanum v4l-utils usbutils \
    && rm -rf /var/lib/apt/lists/*

# 시리얼(USB 동글)·블루투스(BLE) 통신, Jupyter와 버튼·키보드 위젯
# torch/opencv를 건드리지 않는 패키지만 설치합니다.
RUN python3 -m pip install \
        pyserial bleak \
        jupyterlab ipywidgets ipyevents matplotlib

# 환경 점검 스크립트
COPY check_env.py /opt/env/check_env.py

WORKDIR /workspace
EXPOSE 8888

# 접속 암호는 docker-compose.yml의 JUPYTER_TOKEN으로 정합니다.
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--port=8888", "--allow-root", "--no-browser", "--ServerApp.root_dir=/workspace"]
