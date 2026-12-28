"""
제스처 인식 공용 코드 (데이터 수집 · 학습 · 드론 제어 노트북이 함께 씁니다)

- 카메라 열기: USB 웹캠(번호) 또는 Jetson CSI 카메라("csi")
- 전처리: 가운데 정사각형 자르기 → 224x224 → ImageNet 정규화
- 모델: ImageNet으로 미리 학습된 MobileNetV2 + 마지막 분류층만 새로 학습
- 화면 표시: 한글 글자 그리기
"""
import os
import sys

import cv2
import numpy as np

IMG_SIZE = 224
SAVE_SIZE = 256            # 데이터는 조금 크게 저장해 두고, 학습할 때 224로 잘라 씀
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)


# ---------------------------------------------------------------- 카메라
def csi_pipeline(width=1280, height=720, fps=30, flip=0):
    """Jetson CSI 카메라(IMX219 등)용 GStreamer 파이프라인"""
    return (
        f"nvarguscamerasrc ! video/x-raw(memory:NVMM), width={width}, height={height}, "
        f"framerate={fps}/1 ! nvvidconv flip-method={flip} ! "
        f"video/x-raw, format=BGRx ! videoconvert ! video/x-raw, format=BGR ! appsink drop=true max-buffers=1"
    )


def open_camera(source=0, width=640, height=480):
    """source: 0, 1 ... (USB 웹캠 번호) 또는 "csi" (Jetson CSI 카메라)"""
    if source == "csi":
        cap = cv2.VideoCapture(csi_pipeline(), cv2.CAP_GSTREAMER)
        if not cap.isOpened():
            raise RuntimeError(
                "CSI 카메라를 열 수 없습니다. pip로 설치한 OpenCV에는 GStreamer가 없어서 생기는 경우가 많습니다.\n"
                "  pip uninstall opencv-python  후  JetPack 기본 OpenCV(sudo apt install python3-opencv)를 쓰세요."
            )
        return cap
    if os.name == "nt":
        cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
    elif sys.platform.startswith("linux"):
        cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
    else:
        cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(
            f"{source}번 카메라를 열 수 없습니다. 번호를 바꾸거나(0, 1, 2...), 카메라를 쓰는 다른 프로그램을 닫으세요."
        )
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


def read_frame(cap, mirror=True):
    """한 장 읽기. mirror=True면 거울처럼 좌우 반전 (스크래치 비디오와 같음)"""
    ok, frame = cap.read()
    if not ok:
        return None
    return cv2.flip(frame, 1) if mirror else frame


def center_square(frame, size=None):
    """가운데를 정사각형으로 자르고, size를 주면 그 크기로 줄인다"""
    h, w = frame.shape[:2]
    s = min(h, w)
    y, x = (h - s) // 2, (w - s) // 2
    sq = frame[y:y + s, x:x + s]
    if size:
        sq = cv2.resize(sq, (size, size), interpolation=cv2.INTER_AREA)
    return sq


# ---------------------------------------------------------------- 모델
def build_model(num_classes, pretrained=True):
    """MobileNetV2 (티처블 머신과 같은 계열). 특징 추출 부분은 고정하고 분류층만 새로 만든다."""
    import torch.nn as nn
    from torchvision import models

    weights = models.MobileNet_V2_Weights.DEFAULT if pretrained else None
    model = models.mobilenet_v2(weights=weights)
    for p in model.features.parameters():
        p.requires_grad = False
    model.classifier = nn.Sequential(nn.Dropout(0.2), nn.Linear(model.last_channel, num_classes))
    return model


def pick_device():
    import torch
    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def frame_to_tensor(frame_bgr):
    """카메라 한 장 → 모델 입력 (1, 3, 224, 224). 학습 때 검증 데이터와 같은 처리"""
    import torch
    img = center_square(frame_bgr, IMG_SIZE)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype("float32") / 255.0
    img = (img - np.array(MEAN, "float32")) / np.array(STD, "float32")
    return torch.from_numpy(img.transpose(2, 0, 1).copy()).unsqueeze(0)


def load_trained(path="gesture_model.pt", device=None):
    """2단계 노트북에서 저장한 모델 불러오기 → (model, labels, device)"""
    import torch
    device = device or pick_device()
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    model = build_model(len(ckpt["labels"]), pretrained=False)
    model.load_state_dict(ckpt["state_dict"])
    model.eval().to(device)
    return model, ckpt["labels"], device


# ---------------------------------------------------------------- 화면 글자 (한글)
_FONT = None
_FONT_SEARCHED = False
_FONT_PATHS = [
    "C:/Windows/Fonts/malgun.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",          # sudo apt install fonts-nanum
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
]


def _font():
    global _FONT, _FONT_SEARCHED
    if not _FONT_SEARCHED:
        _FONT_SEARCHED = True
        try:
            from PIL import ImageFont
            for f in _FONT_PATHS:
                if os.path.exists(f):
                    _FONT = ImageFont.truetype(f, 22)
                    break
        except ImportError:
            pass
    return _FONT


def draw_lines(frame, lines, highlight=None):
    """화면 왼쪽 위에 여러 줄 글자 쓰기. highlight가 들어간 줄은 노란색"""
    font = _font()
    if font is None:  # 한글 글꼴이 없으면 영어/숫자만
        for i, t in enumerate(lines):
            t = t.encode("ascii", "replace").decode()
            cv2.putText(frame, t, (10, 30 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        return frame
    from PIL import Image, ImageDraw
    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    width = max(d.textlength(t, font=font) for t in lines) + 20
    d.rectangle([0, 0, width, 12 + 28 * len(lines)], fill=(0, 0, 0))
    for i, t in enumerate(lines):
        color = (255, 230, 0) if highlight and highlight in t else (255, 255, 255)
        d.text((10, 8 + 28 * i), t, font=font, fill=color)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def draw_square_guide(frame):
    """모델이 실제로 보는 가운데 정사각형 영역 표시"""
    h, w = frame.shape[:2]
    s = min(h, w)
    y, x = (h - s) // 2, (w - s) // 2
    cv2.rectangle(frame, (x, y), (x + s - 1, y + s - 1), (0, 200, 255), 2)
    return frame
