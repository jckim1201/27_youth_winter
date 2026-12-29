<img src="./images/kisti_logo.jpg" width="100"> <img src="./images/unist_logo.jpg" width="100"> <img src="./images/kisti_mas.png" width="90"> <img src="./images/unist_mas.jpg" width="70">

# **2027년 겨울슈퍼컴퓨팅 청소년 캠프 AI 실습 강의 자료**

본 자료는 2027년도 KISTI-UNIST 겨울 청소년캠프 AI 실습 강의 자료 입니다.

## Jetson 연결

1. Jetson 전원 ON
2. Jetson 과 PC, usb-c to usb-c 로 연결
3. PC terminal 환경에서 jetson 접속
- ID: jetson, password: jetson
```bash
ssh jetson@192.168.55.1
```

## Jetson 환경 설정 (처음 한 번)

Jetson이 인터넷에 연결되어 있어야 함.

### 1. docker 환경 설정 파일 및 강의자료 다운
```bash
git clone https://github.com/jckim1201/27_youth_winter.git
```

### 2. docker 환경 설정
```bash
cd ~/27_youth_winter/jetson_docker_env
sudo bash setup_docker.sh
```
- docker 활용 환경 설정 진행
- 끝나면 **로그아웃 후 다시 접속** (docker 사용 권한 적용)

### 3. 실습 환경 다운로드 및 실행
```bash
cd ~/27_youth_winter/jetson_docker_env
bash run.sh up
```
- **처음 한 번만** 실습용 docker 이미지를 다운로드하고 build. 수 GB라 시간이 오래 걸림.
- 끝나면 Jupyter 접속 주소가 나옴.

## 실습 시작 (두 번째부터)

```bash
cd ~/27_youth_winter/jetson_docker_env
bash run.sh up
```
- 이미 만든 이미지를 그대로 쓰므로 다운로드 없이 바로 시작. 인터넷이 없어도 됨.
- PC 브라우저에서 접속: http://192.168.55.1:8888/lab?token=jetson (usb-c 로 연결했을 때)

## 명령 모음

`jetson_docker_env` 폴더에서 실행.

| 명령 | 하는 일 |
|---|---|
| `bash run.sh up` | 시작 (이미지가 없을 때만 다운로드) |
| `bash run.sh check` | GPU·동글·웹캠 점검 |
| `bash run.sh shell` | 컨테이너 안 터미널 |
| `bash run.sh logs` | Jupyter 로그 보기 |
| `bash run.sh down` | 정지 (이미지는 지워지지 않음) |
| `bash run.sh build` | 이미지 다시 만들기 (인터넷 필요) |

- `Dockerfile`이나 `check_env.py`를 고쳤을 때만 `bash run.sh build` 후 `bash run.sh up`을 실행.
- 노트북(`workspace` 폴더)은 고쳐도 이미지를 다시 만들 필요가 없음.
- `docker system prune -a`나 `docker rmi`로 이미지를 지우면 다음에 다시 다운로드.

자세한 설명과 문제 해결: [jetson_docker_env/README.md](jetson_docker_env/README.md)
