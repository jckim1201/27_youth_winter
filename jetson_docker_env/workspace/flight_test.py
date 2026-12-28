"""
첫 비행 테스트: 이륙 → 제자리 비행 → 착륙 (펌테크 동글 또는 BLE)

    python3 flight_test.py                  # 이륙(70cm) → 3초 → 착륙
    python3 flight_test.py --hover 5        # 제자리 5초
    python3 flight_test.py --alt 50         # 이륙 후 50cm로 (0~150)
    python3 flight_test.py --port /dev/ttyACM0

순서
  1) 연결 후 1초에 한 번 상태(배터리·높이·기울기·준비)를 보여줍니다.
  2) 드론을 평평한 바닥에 두면 '준비 O'가 됩니다. Enter를 누르면 이륙합니다.
  3) 정해진 시간 제자리 비행 후 착륙. 착륙(높이 5cm 이하)을 확인한 뒤 연결을 끊습니다.

비상 시 (Jetson/리눅스/맥)
  - Ctrl+C          : 즉시 '착륙' 명령으로 바꾸고, 내려앉을 때까지 기다립니다.
  - Ctrl+C 한 번 더  : 모터 정지(비상 정지). 공중이면 떨어집니다.
  어느 경우든 드론으로 가는 신호(25ms)는 끊기지 않습니다.

안전: 프로펠러 가드, 사람·물건 없는 넓은 공간(최소 3m x 3m), 처음엔 낮은 높이로.
"""
import argparse
import asyncio
import signal
import sys
import threading
import time

from fdrone2 import FDrone2, say

ap = argparse.ArgumentParser()
ap.add_argument("--port", default=None, help="동글 포트(/dev/ttyACM0, COM5) 또는 BLE 주소. 없으면 자동")
ap.add_argument("--alt", type=int, default=None, help="이륙 후 높이 cm (기본: 이륙 블록 그대로 70cm)")
ap.add_argument("--hover", type=float, default=3.0, help="제자리 비행 시간(초)")
args = ap.parse_args()

interrupts = 0          # Ctrl+C 누른 횟수


def start_key_reader(loop, queue):
    """Enter 입력을 백그라운드에서 받기 (프로그램이 끝날 때 기다리지 않도록 daemon 스레드)"""
    def run():
        for line in sys.stdin:
            loop.call_soon_threadsafe(queue.put_nowait, line.strip())
    threading.Thread(target=run, daemon=True).start()


async def wait_landed(drone, timeout=10.0, min_time=2.0, need=3):
    """착륙 확인. 모터가 도는 동안 높이 값이 튀는 경우가 있어서(실측: 8→0→39cm)
    착륙 명령 후 최소 min_time초가 지나고, 높이 5cm 이하가 need번(0.5초 간격) 연속일 때만 착륙으로 본다.
    그동안 착륙 명령(목표 높이 0)은 계속 전송된다."""
    t0, low = time.monotonic(), 0
    while time.monotonic() - t0 < timeout:
        await asyncio.sleep(0.5)
        print("   ", drone.status_text())
        low = low + 1 if drone.height <= 5 else 0
        if low >= need and time.monotonic() - t0 >= min_time:
            return True
    return False


async def main():
    global interrupts
    loop = asyncio.get_running_loop()
    drone = FDrone2(simulation=False)

    def on_sigint():
        global interrupts
        interrupts += 1
        if interrupts == 1:
            print("\n⚠️ Ctrl+C → 착륙 명령. (모터를 바로 멈추려면 Ctrl+C를 한 번 더)")
            drone.landing()
        else:
            print("\n🚨 비상 정지 (모터 정지)")
            drone.emergency()
    try:
        loop.add_signal_handler(signal.SIGINT, on_sigint)
    except (NotImplementedError, RuntimeError):
        print("(이 운영체제에서는 Ctrl+C가 프로그램을 바로 끝냅니다. 비상 시 착륙은 프로그램 종료 처리로 보냅니다.)")

    await drone.connect(args.port)
    await asyncio.sleep(0.5)
    keys = asyncio.Queue()
    start_key_reader(loop, keys)
    try:
        if drone.battery < 30:
            print(f"⚠️ 배터리가 {drone.battery}%입니다. 충전 후 비행하세요.")
            return
        print("\n드론을 평평한 바닥에 두세요. 상태가 '준비 O'가 되면 Enter를 누르세요. (그만두려면 q + Enter 또는 Ctrl+C)")
        while True:
            if interrupts:
                return
            print("   ", drone.status_text())
            try:
                line = await asyncio.wait_for(keys.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            if line.lower() == "q":
                return
            if drone.is_ready():
                break
            print("    아직 준비 X입니다 (기울어져 있음). 평평하게 두고 다시 Enter.")

        say("이륙!")
        drone.takeoff()
        if not drone.is_flying:
            print("이륙 명령이 거부되었습니다 (준비 상태 아님).")
            return
        if args.alt is not None:
            drone.altitude(args.alt)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 3.0 + args.hover and not interrupts:   # 상승 약 3초 + 제자리 비행
            await asyncio.sleep(0.5)
            print("   ", drone.status_text())
            if interrupts:
                break
            if not drone.is_flying:
                print("⚠️ 드론이 비행을 멈췄다고 알려 왔습니다.")
                break

        if not interrupts:
            say("착륙!")
            drone.landing()
        if await wait_landed(drone):
            print("✅ 착륙 확인")
        else:
            print("⚠️ 착륙 확인이 안 됩니다. 착륙 명령은 계속 보내는 중입니다.")
            print("   드론이 바닥에 내려앉은 것을 눈으로 확인한 뒤 Enter를 누르면 연결을 끊습니다. (모터 정지: Ctrl+C 두 번)")
            while True:
                try:
                    await asyncio.wait_for(keys.get(), timeout=1.0)
                    break
                except asyncio.TimeoutError:
                    print("   ", drone.status_text())
    finally:
        if drone.is_flying:              # 예상치 못한 오류로 빠져나온 경우에도 착륙부터
            drone.landing()
            await wait_landed(drone)
        await asyncio.sleep(0.5)
        await drone.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
