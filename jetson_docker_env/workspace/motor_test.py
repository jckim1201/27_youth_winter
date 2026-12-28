"""
모터만 돌려 보기 – ⚠️ 반드시 프로펠러 4개를 모두 뺀 상태에서 실행하세요.

    python3 motor_test.py                 # 이륙 명령으로 모터 2초 회전
    python3 motor_test.py --spin 3        # 회전 시간 3초 (기본 2초, 최대 5초)
    python3 motor_test.py --step1         # (참고용) 1단계 '시동, 높이 0'부터
    python3 motor_test.py --port /dev/ttyACM0

이 드론에는 '모터만 돌리기' 전용 명령이 없어서, 스크래치와 같은 명령을 프로펠러 없이 보냅니다.

1단계 (--step1일 때만): 모드 0x2F + 목표 높이 0cm. → 실제 드론(V1.3)에서 모터가 돌지 않음을 확인했습니다.
2단계 (이륙 명령): 비행 준비 상태가 될 때까지(최대 10초) 기다린 뒤, 스크래치 '드론 이륙하기'와 같은 명령
       (목표 70cm)을 --spin 초 동안 보냅니다. 프로펠러가 없으니 뜨지 못하고 모터만 돕니다.
       이후 모터 정지(모드 0) 명령.

끝날 때는 항상 모터 정지 → 대기 신호를 보낸 뒤 연결을 끊습니다.
Ctrl+C: 즉시 모터 정지 (리눅스/맥. 바닥에서 프로펠러 없이 하는 시험이라 바로 정지가 안전합니다)
"""
import argparse
import asyncio
import signal
import sys
import threading
import time

from fdrone2 import FDrone2, say

ap = argparse.ArgumentParser()
ap.add_argument("--port", default=None, help="동글 포트 또는 BLE 주소. 없으면 자동")
ap.add_argument("--spin", type=float, default=2.0, help="2단계 회전 시간(초), 최대 5")
ap.add_argument("--step1", action="store_true", help="1단계(시동, 높이 0)도 실행")
args = ap.parse_args()
args.spin = max(0.5, min(5.0, args.spin))
stop = False


def start_key_reader(loop, queue):
    def run():
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line.strip())
    threading.Thread(target=run, daemon=True).start()


def motors_off(drone):
    drone.emergency()                         # 모드 0 = 모터 정지 (스크래치 '즉시 멈춤')


async def watch(drone, seconds, label):
    """seconds 동안 0.5초마다 상태 표시. 상태 비트가 바뀌면 따로 알림"""
    t0, last_bits = time.monotonic(), None
    while time.monotonic() - t0 < seconds and not stop:
        bits = drone.rx[0]
        note = f"   ← 상태 비트 변화 {last_bits:#04x} → {bits:#04x}" if last_bits is not None and bits != last_bits else ""
        print(f"    [{label} {time.monotonic() - t0:3.1f}초] 상태비트 {bits:#04x}  {drone.status_text()}{note}")
        last_bits = bits
        await asyncio.sleep(0.5)


async def ask(keys, prompt):
    print(prompt)
    while not stop:
        try:
            return (await asyncio.wait_for(keys.get(), timeout=0.5)).lower()
        except asyncio.TimeoutError:
            pass
    return "q"


async def main():
    global stop
    loop = asyncio.get_running_loop()
    drone = FDrone2(simulation=False)

    def on_sigint():
        global stop
        stop = True
        print("\n🛑 Ctrl+C → 모터 정지")
        motors_off(drone)
    try:
        loop.add_signal_handler(signal.SIGINT, on_sigint)
    except (NotImplementedError, RuntimeError):
        pass

    keys = asyncio.Queue()
    start_key_reader(loop, keys)
    print("⚠️  프로펠러 4개를 모두 뺐나요? 뺐으면 yes 를 입력하세요.")
    if await ask(keys, "") != "yes":
        print("중단합니다. 프로펠러를 뺀 뒤 다시 실행하세요.")
        return

    await drone.connect(args.port)
    await asyncio.sleep(0.5)
    try:
        print("\n지금 상태 (대기):")
        await watch(drone, 1.0, "대기")
        if not drone.is_ready():
            print("드론이 '준비 X'입니다. 평평한 곳에 두세요. (기울어져 있으면 드론이 명령을 받지 않을 수 있습니다)")
            if await ask(keys, "평평하게 둔 뒤 Enter, 그만두려면 q") == "q":
                return

        if args.step1:
            # ---------- 1단계: 시동, 목표 높이 0 ----------
            say("1단계: 시동 (모드 0x2F, 목표 높이 0cm) – 3초")
            drone.stop_all()
            drone.tx[3] = 0
            drone.tx[4] = 0x2F
            drone.is_flying = True
            await watch(drone, 3.0, "1단계")
            # 대기(0x01)로 돌려 놓기. 모터 정지(모드 0)는 드론이 한동안 이륙을 막는 상태가 될 수 있어 여기서는 쓰지 않음
            drone.stop_all()
            await watch(drone, 1.0, "대기")
            if stop:
                return
            spun = await ask(keys, "\n1단계에서 모터가 돌았나요? (y / n)")
            print(f"    → 1단계 결과: {'돌았음' if spun.startswith('y') else '안 돌았음'}")
            if await ask(keys, f"\n2단계(이륙 명령, {args.spin:.0f}초, 모터가 빠르게 돎)로 가려면 Enter, 그만두려면 q") == "q":
                return

        else:
            if await ask(keys, f"\nEnter를 누르면 모터가 {args.spin:.0f}초 동안 돕니다 (그만두려면 q). 손을 떼세요.") == "q":
                return

        # ---------- 2단계: 이륙 명령 ----------
        print("비행 준비 상태 확인 중 (최대 10초)...")
        t0, last = time.monotonic(), None
        while not drone.is_ready() and time.monotonic() - t0 < 10 and not stop:
            if drone.rx[0] != last:
                print(f"    [{time.monotonic() - t0:3.1f}초] 상태비트 {drone.rx[0]:#04x} → 준비 X  {drone.status_text()}")
                last = drone.rx[0]
            await asyncio.sleep(0.2)
        if stop:
            return
        if not drone.is_ready():
            print(f"10초 동안 준비 상태가 되지 않았습니다 (상태비트 {drone.rx[0]:#04x}). 이 출력을 그대로 알려 주세요.")
            return
        print(f"    준비 O (상태비트 {drone.rx[0]:#04x}, {time.monotonic() - t0:.1f}초 기다림)")
        say(f"2단계: 이륙 명령 (목표 70cm) – {args.spin:.0f}초 후 모터 정지")
        drone.takeoff()
        if not drone.is_flying:
            print("이륙 명령이 거부되었습니다 (준비 상태 아님). 평평하게 두고 다시 시도하세요.")
            return
        await watch(drone, args.spin, "2단계")
        say("모터 정지")
        motors_off(drone)
        await watch(drone, 1.0, "정지")
    finally:
        motors_off(drone)
        await asyncio.sleep(0.3)
        drone.stop_all()                       # 대기 신호(모드 0x01)로 돌려 놓기
        await asyncio.sleep(0.5)
        await drone.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
