"""
펌테크 동글로 드론 연결 확인 (FirmtechLink와 같은 연결 절차)

    python3 dongle_probe.py                    # 동글 자동 찾기, 10초
    python3 dongle_probe.py /dev/ttyACM0 20    # 포트·시간 지정
    python3 dongle_probe.py /dev/ttyACM0 10 --idle

기본: FirmtechLink가 연결할 때 보내는 '정보 요청'과 '상태 전송 시작'만 보내고, 드론이 보내는 값을 읽습니다.
      조종 명령은 보내지 않습니다.
--idle: 상태 수신이 시작된 뒤 스크래치가 연결 직후 보내는 것과 같은 '대기' 조종 프레임(모드 0x01, 높이 0)을
        25ms마다 보냅니다. 프로펠러는 돌지 않는 값이지만, 처음엔 프로펠러를 빼거나 가드를 끼우고 하세요.

결과는 dongle_probe_log.txt에도 저장됩니다.
"""
import sys
import time

from firmtech_dongle import DongleLink, find_dongle_port, TICK

args = [a for a in sys.argv[1:] if not a.startswith("--")]
idle = "--idle" in sys.argv
port = args[0] if args else find_dongle_port()
seconds = float(args[1]) if len(args) > 1 else 10
log_file = open("dongle_probe_log.txt", "w", encoding="utf-8")


def out(msg):
    print(msg, flush=True)
    log_file.write(msg + "\n")
    log_file.flush()


if not port:
    sys.exit("동글(nRF52)을 찾지 못했습니다. 포트를 직접 지정하세요: python3 dongle_probe.py /dev/ttyACM0")

out(f"포트 {port}, {seconds:.0f}초" + ("  (--idle: 대기 조종 프레임 전송)" if idle else "  (조종 명령은 보내지 않음)"))
out("드론 전원을 켜 두세요. FirmtechLink/스크래치가 이 동글을 쓰고 있으면 안 됩니다.\n")

link = DongleLink(port, log=out)
IDLE_TX = [0, 0, 0, 0, 0x01, 100, 100]
sent = {}
last_raw, n_frames, n_status = None, 0, 0
t0 = time.monotonic()
try:
    while time.monotonic() - t0 < seconds:
        now = time.monotonic() - t0
        events, frame = link.tick(IDLE_TX if (idle and link.status_ok) else None)
        if frame:
            key = frame[:4].hex() + frame[6:7].hex()
            if key not in sent:
                out(f"[{now:5.2f}초] 보냄: {frame.hex(' ')}")
            sent[key] = sent.get(key, 0) + 1
        for ev in events:
            n_frames += 1
            if ev["kind"] == "status":
                n_status += 1
            if ev["raw"] != last_raw:
                desc = ""
                if ev["kind"] == "status":
                    v = ev["values"]
                    s8 = lambda x: x - 256 if x > 127 else x
                    s16 = lambda lo, hi: ((hi << 8) | lo) - 0x10000 if ((hi << 8) | lo) > 0x7FFF else (hi << 8) | lo
                    desc = (f"  → 상태비트={v[0]:#04x} 배터리={v[1]} 기울기(좌우,앞뒤)=({s8(v[2]):+d},{s8(v[3]):+d}) "
                            f"높이={v[4]} 이동=({s16(v[5], v[6]):+d},{s16(v[7], v[8]):+d})")
                out(f"[{now:5.2f}초] 받음({len(ev['raw'])}바이트): {ev['raw'].hex(' ')}{desc}")
                last_raw = ev["raw"]
        time.sleep(TICK)
finally:
    link.close()

out("\n========== 결과 ==========")
names = {"b208": "정보 요청", "b209": "상태 전송 시작", "b206": "자이로 보정"}
counts = {}
for k, v in sent.items():
    label = names.get(k[6:10], "기타 시스템 명령") if k[6:8] == "b2" else "조종(대기)"
    counts[label] = counts.get(label, 0) + v
out("보낸 프레임: " + ", ".join(f"{label}: {v}번" for label, v in counts.items()))
out(f"받은 드론 프레임(26 a8 14 a2): {n_frames}개, 그중 상태 값 {n_status}개 / 무시한 바이트(f0 프레임 등): {link.parser.other_bytes}")
if link.info:
    out(f"✅ 드론 정보 수신: 펌웨어 V{link.info['version'][0]}.{link.info['version'][1]}, MAC {link.info['mac']}")
else:
    out("❌ 드론 정보 응답이 없었습니다.")
if link.status_ok:
    v = link.last_status
    ready = (v[0] & 0x03) == 0
    out(f"✅ 상태 값 수신: 배터리 {v[1]}, 비행 준비 {'됨' if ready else '안 됨'} (상태비트 {v[0]:#04x})")
    if not ready:
        out("   (드론이 기울어져 있으면 '준비 안 됨'으로 나옵니다. 평평한 바닥에 내려놓고 다시 확인하세요.)")
    out("→ 동글로 파이썬 제어가 가능합니다. 이 로그(dongle_probe_log.txt)를 보내 주세요.")
else:
    out("→ 이 로그(dongle_probe_log.txt)를 그대로 보내 주세요.")
