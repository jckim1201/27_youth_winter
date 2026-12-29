"""
펌테크 USB 동글(nRF52) 통신 모듈

FirmtechLink.exe(2021-12 빌드)를 분석해서 FDrone2와 동글 사이의 통신을 똑같이 옮긴 것입니다.

프레임 형식 (보내기·받기 공통)
    26 A8 14 <종류> <길이> <체크섬> <내용...>
    - 길이   : 프레임 전체 바이트 수 (머리 6바이트 포함)
    - 체크섬 : 7번째 바이트부터 끝까지 더한 값의 하위 8비트
    - 종류   : B1 = 조종 명령(PC→드론), B2 = 시스템 명령(PC→드론), A2 = 드론→PC

FirmtechLink가 25ms마다 하는 일
    1) 기기 정보를 아직 못 받았으면    → 26 A8 14 B2 08 08 | 08 00   (정보 요청)
    2) 상태 값을 아직 못 받고 있으면   → 26 A8 14 B2 08 0A | 09 01   (상태 전송 시작)
    3) 자이로 보정 요청 중이면          → 26 A8 14 B2 07 06 | 06
    4) 그 외                           → 26 A8 14 B1 14 CK | 조종값 12바이트 + 00 00
       (스크래치가 보내는 14바이트 중 앞 12바이트 = X, Y, 회전, 높이, 모드, 이동속도.
        마지막 2바이트 회전속도는 FirmtechLink가 보내지 않음)
    1초(타이머 40번) 동안 아무 데이터도 안 오면 1)부터 다시 시작

받는 상태 프레임 (26 A8 14 A2, 11번째 바이트가 09)
    스크래치에 넘기는 값 = [8번째, 10번째, 12~18번째 바이트]
    → 0: 상태 비트, 1: 배터리, 4: 높이 … (스크래치 확장의 rxData와 같은 순서)

동글이 따로 보내는 'f0 64 00 64 …' 8바이트 프레임은 동글 종류를 알아보는 데만 쓰이고 무시됩니다.
"""
import struct
import time

HDR_CTRL = bytes.fromhex("26a814b1")
HDR_SYS = bytes.fromhex("26a814b2")
HDR_RX = bytes.fromhex("26a814a2")
BAUDRATE = 19200            # FirmtechLink 설정값 (nRF52 USB 동글은 속도와 상관없이 동작)
TICK = 0.025                # 25ms (FirmtechLink 타이머와 같음)
RESYNC_AFTER = 1.0          # 이 시간 동안 아무것도 안 오면 정보 요청부터 다시 (타이머 40번)


def make_frame(header, payload):
    payload = bytes(payload)
    return header + bytes([6 + len(payload), sum(payload) & 0xFF]) + payload


REQ_INFO = make_frame(HDR_SYS, b"\x08\x00")
REQ_STATUS = make_frame(HDR_SYS, b"\x09\x01")
REQ_CALIB = make_frame(HDR_SYS, b"\x06")


def control_frame(tx):
    """스크래치 확장의 tx 7개 값 → 동글로 보낼 20바이트 조종 프레임"""
    payload = struct.pack("<6H", *[int(v) & 0xFFFF for v in tx[:6]]) + b"\x00\x00"
    return make_frame(HDR_CTRL, payload)


class FrameParser:
    """받은 바이트를 쌓아 두었다가 체크섬이 맞는 26 A8 14 A2 프레임만 꺼낸다"""

    def __init__(self):
        self.buf = bytearray()
        self.other_bytes = 0          # f0 프레임 등 무시한 바이트 수

    def feed(self, data):
        self.buf += data
        frames = []
        while True:
            i = self.buf.find(HDR_RX)
            if i < 0:
                keep = 3                                  # 머리 일부가 걸쳐 있을 수 있음
                self.other_bytes += max(0, len(self.buf) - keep)
                del self.buf[:-keep or None]
                return frames
            self.other_bytes += i
            del self.buf[:i]
            if len(self.buf) < 6:
                return frames
            n = self.buf[4]
            if n < 6:
                del self.buf[:1]
                continue
            if len(self.buf) < n:
                return frames
            frame = bytes(self.buf[:n])
            if sum(frame[6:]) & 0xFF == frame[5]:
                frames.append(frame)
                del self.buf[:n]
            else:
                del self.buf[:1]                          # 체크섬 틀림 → 한 바이트 밀고 다시 찾기


def decode(frame):
    """A2 프레임 해석 → dict"""
    out = {"raw": frame, "kind": None, "flags": frame[7] if len(frame) > 7 else None,
           "link": frame[6] if len(frame) > 6 else None}
    if len(frame) < 11:
        return out
    if frame[10] == 9:
        values = [frame[7], frame[9]] + list(frame[11:18])
        out.update(kind="status", values=(values + [0] * 11)[:11])
    elif frame[10] == 8:
        mac = frame[21:24][::-1] + frame[25:28][::-1] if len(frame) >= 28 else b""
        out.update(kind="info", version=(frame[11], frame[12]), mac=mac.hex(":").upper())
    return out


def find_dongle_port():
    """연결된 펌테크 동글(nRF52) 포트 찾기. 없으면 None"""
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    for p in list_ports.comports():
        text = f"{p.description} {p.manufacturer or ''} {p.product or ''}".lower()
        if "nrf52" in text or "nordic" in text:
            return p.device
    return None


class DongleLink:
    """FirmtechLink의 타이머 + 받기 처리와 같은 동작. tick()을 25ms마다 부르면 된다."""

    def __init__(self, port, log=None):
        import serial
        self.ser = serial.Serial(port, BAUDRATE, timeout=0, write_timeout=0.2)
        self.ser.reset_input_buffer()
        self.port = port
        self.parser = FrameParser()
        self.info = None
        self.status_ok = False
        self.calib = 0                # 0: 없음, 1: 요청 중, 2: 드론이 보정 중
        self._prev_flags = 0
        self._last_bytes = time.monotonic()
        self.last_status = None
        self.log = log or (lambda msg: None)
        # 진단용 숫자: 보낸 프레임 수(종류별), 받은 드론 프레임 수, 마지막으로 보낸 조종 프레임
        self.sent = {"정보 요청": 0, "상태 시작": 0, "자이로 보정": 0, "조종": 0}
        self.received = 0
        self.last_control = None

    def close(self):
        if self.ser and self.ser.is_open:
            self.ser.close()

    def request_calibration(self):
        self.calib = 1

    def tick(self, tx=None):
        """받은 것 처리 → 보낼 것 한 프레임 전송. 해석한 프레임 목록을 돌려준다.
        tx=None이면 조종 프레임은 보내지 않는다 (연결 확인용)."""
        events = []
        data = self.ser.read(4096)
        now = time.monotonic()
        if data:
            self._last_bytes = now
            for f in self.parser.feed(data):
                ev = decode(f)
                events.append(ev)
                self.received += 1
                self._handle(ev)
        elif now - self._last_bytes > RESYNC_AFTER and (self.info or self.status_ok):
            self.log("⚠️ 동글에서 1초 넘게 데이터가 없어 처음부터 다시 연결합니다.")
            self.info, self.status_ok = None, False
            self._last_bytes = now

        if self.info is None:
            frame, kind = REQ_INFO, "정보 요청"
        elif not self.status_ok:
            frame, kind = REQ_STATUS, "상태 시작"
        elif self.calib == 1:
            frame, kind = REQ_CALIB, "자이로 보정"
        elif tx is not None:
            frame, kind = control_frame(tx), "조종"
            self.last_control = frame
        else:
            frame, kind = None, None
        if frame:
            self.ser.write(frame)
            self.sent[kind] += 1
        return events, frame

    def _handle(self, ev):
        if ev["link"] == 1 and ev["flags"] is not None:      # 자이로 보정 진행 상태 (FirmtechLink와 같은 처리)
            busy = ev["flags"] & 0x08
            if busy and not (self._prev_flags & 0x08):
                self.calib = 2
            if self.calib == 2 and not busy:
                self.calib = 0
                self.log("자이로센서 보정이 완료되었습니다.")
            self._prev_flags = ev["flags"]
        if ev["kind"] == "info" and self.info is None:
            self.info = ev
            self.log(f"[동글] 드론 정보: 펌웨어 V{ev['version'][0]}.{ev['version'][1]}  MAC {ev['mac']}")
        elif ev["kind"] == "status":
            if not self.status_ok:
                self.log("[동글] 드론 상태 값 수신 시작")
            self.status_ok = True
            self.last_status = ev["values"]
