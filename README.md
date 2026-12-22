# 27_youth_winter
2027년 슈퍼컴퓨팅 청소년 캠프 자료


## Jetson 연결

1. Jetson 전원 ON
2. Jetson 과 PC, usb-c to usb-c 로 연결
3. PC terminal 환경에서 jetson 접속
- ID: jetson, password: jetson
```bash
$ ssh jetson@192.168.55.1
```

## Jetson 환경 설정

### docker 환경 설정 파일  및 강의자료 다운
```bash
$git clone https://github.com/jckim1201/27_youth_winter.git
```

### docker 환경 설정
```bash
$cd jetson_docker_env/
$sudo bash setup_docker.sh
```
- docker 활용 환경 설정 진행

```bash
$./run.sh
```
- 실습용 환경 파일 다운로드 및 docker 실행



