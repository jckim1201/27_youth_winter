"""
컨테이너 안에서 환경 점검:  bash run.sh check   (= docker compose exec lab python3 /opt/env/check_env.py)
GPU, OpenCV, YOLO, USB 시리얼 장치, 웹캠, 블루투스, 한글 글꼴, 위젯이 준비됐는지 한 번에 확인합니다.
"""
import glob
import os
import platform
import re

ok_all = True


def report(name, ok, detail=""):
    global ok_all
    ok_all &= bool(ok)
    print(f"{'✅' if ok else '❌'} {name:14s} {detail}")


print(f"Python {platform.python_version()} / {platform.machine()}\n")

try:
    import torch
    cuda = torch.cuda.is_available()
    report("PyTorch GPU", cuda, f"torch {torch.__version__}, CUDA {'사용 가능 – ' + torch.cuda.get_device_name(0) if cuda else '사용 불가 (runtime: nvidia 확인)'}")
except Exception as e:
    report("PyTorch GPU", False, repr(e))

try:
    import torchvision
    report("torchvision", True, torchvision.__version__)
except Exception as e:
    report("torchvision", False, repr(e))

try:
    import cv2
    gst = re.search(r"GStreamer:\s+YES", cv2.getBuildInformation()) is not None
    report("OpenCV", True, f"{cv2.__version__} (GStreamer {'있음' if gst else '없음 – CSI 카메라는 못 씀, USB 웹캠은 OK'})")
except Exception as e:
    report("OpenCV", False, repr(e))

try:
    import ultralytics
    report("Ultralytics", True, ultralytics.__version__)
except Exception as e:
    report("Ultralytics", False, repr(e))

try:
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    usb = [p for p in ports if p.vid is not None]
    if usb:
        report("USB 시리얼", True, ", ".join(f"{p.device} ({p.description})" for p in usb))
    else:
        print("ℹ️ USB 시리얼    연결된 장치 없음 – 동글 등을 쓸 때 꽂았는지, 다른 프로그램이 쓰고 있지 않은지 확인")
except Exception as e:
    report("USB 시리얼", False, repr(e))

cams = sorted(glob.glob("/dev/video*"))
report("웹캠", bool(cams), ", ".join(cams) or "안 보임 – 웹캠 연결 확인")

if os.path.exists("/run/dbus/system_bus_socket"):
    report("블루투스(D-Bus)", True, "BLE 기기 연결 가능")
else:
    print("ℹ️ 블루투스(D-Bus)  없음 – BLE 기기를 쓸 때만 필요")

font = "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"
report("한글 글꼴", os.path.exists(font), font)

try:
    import ipywidgets
    import ipyevents  # noqa: F401
    report("위젯", True, f"ipywidgets {ipywidgets.__version__}, ipyevents")
except Exception as e:
    report("위젯", False, repr(e))

print("\n" + ("모두 준비됨" if ok_all else "❌ 표시된 항목을 확인하세요"))
