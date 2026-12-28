"""
펌테크 FDrone2 드론 제어 모듈

펌테크 스크래치 확장(FDrone2)과 FirmtechLink.exe를 분석해 똑같이 옮긴 것입니다.
연결 방법 두 가지 (명령·센서 값은 같음):
- USB 동글 (기본): 펌테크 nRF52 동글을 꽂으면 자동으로 찾음. firmtech_dongle.py 사용. 필요 패키지: pyserial
- BLE 직접 연결: 서비스 0x2261 / 특성 0x0227. 필요 패키지: bleak
25ms마다 조종 값(16비트 정수 7개)을 계속 보냅니다.

    drone = FDrone2(simulation=False)
    await drone.connect()                  # 동글 자동 → 없으면 BLE 검색
    await drone.connect("/dev/ttyACM0")    # 동글 포트 지정 (Windows: "COM5")
    await drone.connect("AA:BB:CC:DD:EE:FF")  # BLE 주소 지정
"""
import asyncio, re, struct, time

SERVICE_UUID = "00002261-0000-1000-8000-00805f9b34fb"
CHAR_UUID    = "00000227-0000-1000-8000-00805f9b34fb"
SEND_INTERVAL = 0.025         # 25ms마다 전송 (확장 코드와 동일)
RX_TIMEOUT = 4.5              # 이 시간 동안 응답 없으면 경고
WRITE_WITH_RESPONSE = True    # 확장 코드와 동일. 반응이 느리면 False로 바꿔 보기

def clamp(v, lo, hi):
    return max(lo, min(hi, int(v)))

class FDrone2:
    def __init__(self, simulation=True):
        self.simulation = simulation
        self.client = None
        self.link = None            # USB 동글 연결 (firmtech_dongle.DongleLink)
        self.rx = [0] * 11
        self.arm_disable_cnt = 0
        self._task = None
        self._last_rx = time.monotonic()
        self._timeout_warned = False
        self._last_shown = None
        self.quiet = False          # True면 '무시했습니다' 같은 안내를 출력하지 않음
        self.show_packets = True    # False면 보내는 값이 바뀔 때마다 📡 줄을 출력하지 않음
        self.stop_all()

    # ---------- 패킷 ----------
    def stop_all(self):
        self.tx = [0, 0, 0, 0, 0x01, 100, 100]
        self.move_x = self.move_y = self.rotation_deg = 0
        self.is_flying = False

    def packet(self) -> bytes:
        # 16비트 정수 7개 → 리틀 엔디언 14바이트 (음수는 2의 보수)
        return struct.pack("<7H", *[v & 0xFFFF for v in self.tx])

    def _show(self, pkt):
        t = self.tx
        print(f"    📡 X={t[0]:5d} Y={t[1]:5d} 회전={t[2]:4d} 높이={t[3]:3d} "
              f"모드=0x{t[4] & 0xFFFF:02X} 이동속도={t[5]:3d} 회전속도={t[6]:3d} | {pkt.hex(' ')}")

    # ---------- 연결 ----------
    @staticmethod
    def _is_serial_port(address):
        return bool(address) and (address.startswith("/dev/") or re.fullmatch(r"COM\d+", address, re.I) is not None)

    async def connect(self, address=None):
        if self.simulation:
            print("[시뮬레이션 모드] 실제 드론에는 아무것도 보내지 않습니다.")
            self._task = asyncio.create_task(self._sender())
            return
        port = address if self._is_serial_port(address) else None
        if address is None:
            from firmtech_dongle import find_dongle_port
            port = find_dongle_port()
        if port:
            await self._connect_dongle(port)
        else:
            await self._connect_ble(address)
        self._task = asyncio.create_task(self._sender())

    async def _connect_dongle(self, port):
        from firmtech_dongle import DongleLink
        self.link = DongleLink(port, log=print)
        print(f"[동글] {port} 열림. 드론 응답 기다리는 중...")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 5:          # 정보 요청 → 상태 수신까지 (FirmtechLink 절차)
            events, _ = self.link.tick(None)
            for ev in events:
                if ev["kind"] == "status":
                    self._apply_rx(ev["values"])
            if self.link.status_ok:
                self._last_rx = time.monotonic()
                print(f"[연결됨] 동글 {port}  배터리 {self.battery}")
                return
            await asyncio.sleep(0.025)
        self.link.close()
        self.link = None
        raise RuntimeError("동글은 열렸지만 드론이 응답하지 않습니다. 드론 전원을 확인하고 dongle_probe.py로 점검하세요.")

    async def _connect_ble(self, address):
        from bleak import BleakScanner, BleakClient
        if address is None:
            print("드론 검색 중...")
            found = await BleakScanner.discover(timeout=5, return_adv=True)
            cands = [d for d, adv in found.values()
                     if SERVICE_UUID in [u.lower() for u in adv.service_uuids]]
            if not cands:
                raise RuntimeError("드론을 찾지 못했습니다. 2번 셀로 확인해 보세요.")
            address = cands[0].address
        self.client = BleakClient(address)
        await self.client.connect()
        await self.client.start_notify(CHAR_UUID, self._on_rx)
        self._last_rx = time.monotonic()
        print(f"[연결됨] {address}")

    async def disconnect(self):
        if self._task:
            self._task.cancel()
            self._task = None
        if self.link:
            self.link.close()
            self.link = None
        if self.client and self.client.is_connected:
            try:
                await self.client.stop_notify(CHAR_UUID)
            except Exception:
                pass
            await self.client.disconnect()
        print("[연결 종료]")

    def calibrate_gyro(self):
        """자이로센서 보정 (동글 연결에서만, FirmtechLink의 보정 버튼과 같음). 드론을 평평한 곳에 두고 실행"""
        if self.link:
            self.link.request_calibration()
            print("자이로센서 보정 요청을 보냈습니다. 드론을 움직이지 마세요.")
        else:
            print("동글 연결에서만 쓸 수 있습니다.")

    async def _sender(self):
        while True:
            if self.arm_disable_cnt > 0:
                self.arm_disable_cnt -= 1
                if self.arm_disable_cnt == 0:
                    self.tx[4] = 0x01
            pkt = self.packet()
            if pkt != self._last_shown:     # 값이 바뀔 때만 화면에 표시
                if self.show_packets:
                    self._show(pkt)
                self._last_shown = pkt
            if self.link:
                try:
                    events, _ = await asyncio.to_thread(self.link.tick, self.tx)
                except Exception as e:
                    print("⚠️ 동글 통신 오류:", e)
                    return
                for ev in events:
                    if ev["kind"] == "status":
                        self._apply_rx(ev["values"])
                if time.monotonic() - self._last_rx > RX_TIMEOUT and not self._timeout_warned:
                    print("⚠️ 드론에서 4.5초 넘게 응답이 없습니다.")
                    self._timeout_warned = True
            elif not self.simulation:
                if not self.client.is_connected:
                    print("⚠️ 드론과 연결이 끊어졌습니다.")
                    return
                try:
                    await self.client.write_gatt_char(CHAR_UUID, pkt, response=WRITE_WITH_RESPONSE)
                except Exception as e:
                    print("⚠️ 전송 오류:", e)
                if time.monotonic() - self._last_rx > RX_TIMEOUT and not self._timeout_warned:
                    print("⚠️ 드론에서 4.5초 넘게 응답이 없습니다.")
                    self._timeout_warned = True
            await asyncio.sleep(SEND_INTERVAL)

    def _on_rx(self, _sender, data: bytearray):
        # 확장 코드는 '1,85,0,...' 처럼 쉼표로 구분된 값을 받습니다.
        # 드론이 원시 바이트를 보내는 경우도 함께 처리합니다.
        try:
            text = bytes(data).decode("ascii")
            values = [int(x) for x in text.split(",")] if "," in text else list(data)
        except ValueError:
            values = list(data)
        self._apply_rx(values)

    def _apply_rx(self, values):
        self.rx = (list(values) + [0] * 11)[:11]
        self._last_rx = time.monotonic()
        self._timeout_warned = False
        # 비행 중 드론이 스스로 멈춘 경우 (확장 코드와 동일한 처리)
        if self.is_flying and self.rx[0] & 0x01:
            print("⚠️ 드론이 비행을 멈췄다고 알려 왔습니다.")
            self.stop_all()
            self.tx[4] = 0
            self.arm_disable_cnt = 5

    # ---------- 블록 ----------
    def is_ready(self):
        '''드론 비행 준비 상태'''
        return True if self.simulation else (self.rx[0] & 0x03) == 0

    def takeoff(self):
        '''드론 이륙하기 (70cm까지 상승)'''
        if not self.is_ready():
            if not self.quiet:
                print("⚠️ 드론이 비행 준비 상태가 아니라서 이륙하지 않았습니다.")
            return
        self.stop_all()
        self.tx[3] = 70
        self.tx[4] = 0x2F
        self.is_flying = True

    def landing(self):
        '''드론 착륙하기'''
        self.tx[3] = 0
        self.is_flying = False

    def altitude(self, cm):
        '''[cm] cm 높이로 비행 (0~150)'''
        if not self._check_flying(): return
        self.tx[3] = clamp(cm, 0, 150)

    def move(self, direction, distance, speed):
        '''[앞/뒤/왼쪽/오른쪽](으)로 [distance]cm 거리를 [speed] 속도(cm/s)로 비행'''
        if not self._check_flying(): return
        dist = clamp(distance, 0, 2000)
        vel = clamp(speed, 0, 200)
        if direction == "앞":      self.move_y += dist
        elif direction == "뒤":    self.move_y -= dist
        elif direction == "오른쪽": self.move_x += dist
        elif direction == "왼쪽":  self.move_x -= dist
        else: raise ValueError("방향은 앞/뒤/왼쪽/오른쪽 중 하나")
        self.tx[0] = self.move_x
        self.tx[1] = self.move_y
        self.tx[4] |= 0x20
        self.tx[5] = vel

    def velocity(self, direction, speed):
        '''[방향](으)로 [speed] 속도(cm/s)로 계속 비행'''
        if not self._check_flying(): return
        vel = clamp(speed, 0, 200)
        if direction == "앞":      self.tx[1] = vel
        elif direction == "뒤":    self.tx[1] = -vel
        elif direction == "오른쪽": self.tx[0] = vel
        elif direction == "왼쪽":  self.tx[0] = -vel
        self.tx[4] &= ~0x20

    def rotate(self, clockwise, degree, speed):
        '''시계/반시계 방향으로 [degree]도를 [speed] 각속도(deg/s)로 회전'''
        if not self._check_flying(): return
        deg = clamp(degree, 0, 179)
        self.rotation_deg += deg if clockwise else -deg
        self.tx[2] = self.rotation_deg
        self.tx[6] = clamp(speed, 0, 200)

    def emergency(self):
        '''드론비행을 즉시 멈춤 (모터 정지 – 공중에서 쓰면 떨어집니다!)'''
        self.is_flying = False
        self.move_x = self.move_y = self.rotation_deg = 0
        self.tx = [0, 0, 0, 0, 0, 100, 100]

    def _check_flying(self):
        if not self.is_flying and not self.quiet:
            print("    (비행 중이 아니라서 명령을 무시했습니다 – 스크래치와 동일)")
        return self.is_flying

    # ---------- 센서 (스크래치 확장의 getbattery/getalt/gettilt/getmove와 같음) ----------
    @staticmethod
    def _s8(v):  return v - 256 if v > 127 else v
    @staticmethod
    def _s16(lo, hi):
        v = (hi << 8) | lo
        return v - 0x10000 if v > 0x7FFF else v

    @property
    def battery(self):  return self.rx[1]
    @property
    def height(self):   return self.rx[4]
    @property
    def tilt_lr(self):  return self._s8(self.rx[2])         # 좌우 기울기(도)
    @property
    def tilt_fb(self):  return self._s8(self.rx[3])         # 앞뒤 기울기(도)
    @property
    def moved_lr(self): return self._s16(self.rx[5], self.rx[6])   # 좌우 이동 거리(cm)
    @property
    def moved_fb(self): return self._s16(self.rx[7], self.rx[8])   # 앞뒤 이동 거리(cm)

    def status_text(self):
        return (f"배터리 {self.battery}%  높이 {self.height}cm  기울기 좌우 {self.tilt_lr:+d}° 앞뒤 {self.tilt_fb:+d}°  "
                f"이동 좌우 {self.moved_lr:+d} 앞뒤 {self.moved_fb:+d}  준비 {'O' if self.is_ready() else 'X'}")


def say(message):
    """스크래치의 '말하기' 블록 대신 화면에 출력"""
    print(f"[{time.strftime('%H:%M:%S')}] 💬 {message}")
