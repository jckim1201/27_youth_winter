"""
손동작 데이터셋 도우미 (5번 사진 모으기 · 6번 라벨 확인 · 7번 추가학습 노트북이 함께 씁니다)

폴더 구조 (YOLO 형식)
    hand_dataset/
        images/victory_20270115_101530_123.jpg   사진
        labels/victory_20270115_101530_123.txt   라벨: "클래스번호 중심x 중심y 너비 높이" (모두 0~1)
        checked.txt                              사람이 확인을 마친 사진 이름
        train.txt, val.txt, data.yaml            7번 노트북에서 자동으로 만듦

'배경' 사진(손이 없는 사진)은 라벨 파일이 없는 것이 정상입니다.
"""
import io
import random
import time
from pathlib import Path

# 클래스 이름은 영어로 씁니다 (YOLO 화면 표시에서 한글이 깨질 수 있음). 순서 = 클래스 번호
CLASSES = ["victory", "palm", "fist"]
KOREAN = {"victory": "브이", "palm": "손바닥", "fist": "주먹", "background": "배경(손 없음)"}
BACKGROUND = "background"

DATA = Path("hand_dataset")
IMAGES = DATA / "images"
LABELS = DATA / "labels"
CHECKED = DATA / "checked.txt"
COLORS = ["#ff9f1c", "#2ec4b6", "#e71d36", "#8338ec", "#3a86ff", "#8ac926"]


def korean(name):
    return KOREAN.get(name, name)


def prepare():
    IMAGES.mkdir(parents=True, exist_ok=True)
    LABELS.mkdir(parents=True, exist_ok=True)


def image_files():
    """모든 사진 (이름순 = 동작별, 찍은 순서대로)"""
    return sorted(IMAGES.glob("*.jpg")) if IMAGES.exists() else []


def group_of(path):
    """파일 이름 앞부분 = 찍을 때 고른 동작 이름"""
    return Path(path).stem.rsplit("_", 3)[0]


def label_path(image):
    return LABELS / (Path(image).stem + ".txt")


# ---------------------------------------------------------------- 라벨 읽기·쓰기
def box_to_yolo(box, width, height):
    """픽셀 상자 (x1, y1, x2, y2) → YOLO (중심x, 중심y, 너비, 높이), 0~1"""
    x1, x2 = sorted((min(max(box[0], 0), width), min(max(box[2], 0), width)))
    y1, y2 = sorted((min(max(box[1], 0), height), min(max(box[3], 0), height)))
    return (x1 + x2) / 2 / width, (y1 + y2) / 2 / height, (x2 - x1) / width, (y2 - y1) / height


def yolo_to_box(values, width, height):
    cx, cy, w, h = values
    return ((cx - w / 2) * width, (cy - h / 2) * height, (cx + w / 2) * width, (cy + h / 2) * height)


def write_label(image, class_id, box, width, height):
    prepare()
    values = box_to_yolo(box, width, height)
    label_path(image).write_text(f"{class_id} " + " ".join(f"{v:.6f}" for v in values) + "\n", encoding="utf-8")


def read_label(image, width, height):
    """→ (클래스 번호, 픽셀 상자) 또는 None"""
    p = label_path(image)
    if not p.exists():
        return None
    parts = p.read_text(encoding="utf-8").split()
    if len(parts) < 5:
        return None
    return int(parts[0]), yolo_to_box([float(v) for v in parts[1:5]], width, height)


def remove_label(image):
    if label_path(image).exists():
        label_path(image).unlink()


def delete_image(image):
    remove_label(image)
    Path(image).unlink()


# ---------------------------------------------------------------- 사진 저장
def new_image_path(name):
    prepare()
    now = time.time()
    return IMAGES / f"{name}_{time.strftime('%Y%m%d_%H%M%S', time.localtime(now))}_{int(now * 1000) % 1000:03d}.jpg"


def random_guide(width, height, rng=random):
    """손을 넣을 안내 상자. 위치와 크기를 매번 바꿔서 다양한 사진이 모이게 한다"""
    side = int(height * rng.uniform(0.38, 0.62))
    x = rng.randint(10, max(10, width - side - 10))
    y = rng.randint(10, max(10, height - side - 10))
    return x, y, x + side, y + side


# ---------------------------------------------------------------- 확인 표시
def load_checked():
    return set(CHECKED.read_text(encoding="utf-8").split()) if CHECKED.exists() else set()


def save_checked(names):
    prepare()
    CHECKED.write_text("\n".join(sorted(names)), encoding="utf-8")


def counts():
    """동작별 사진 수"""
    out = {c: 0 for c in CLASSES + [BACKGROUND]}
    for f in image_files():
        g = group_of(f)
        out[g] = out.get(g, 0) + 1
    return out


# ---------------------------------------------------------------- 그리기
def draw(image, label=None):
    """사진 + 상자 → JPEG 바이트"""
    from PIL import Image, ImageDraw
    img = Image.open(image).convert("RGB")
    if label:
        cid, box = label
        color = COLORS[cid % len(COLORS)]
        d = ImageDraw.Draw(img)
        d.rectangle([int(v) for v in box], outline=color, width=4)
        name = CLASSES[cid] if cid < len(CLASSES) else str(cid)
        x, y = int(box[0]), max(0, int(box[1]) - 14)
        d.rectangle([x, y, x + 8 * len(name) + 8, y + 14], fill=color)
        d.text((x + 4, y + 1), name, fill="white")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


# ---------------------------------------------------------------- 학습 준비
def make_split(val_ratio=0.2):
    """
    학습용/시험용 나누기 → (train, val, 라벨이 없어서 뺀 사진)
    동작마다 '나중에 찍은' 사진을 시험용으로 둔다. 연속으로 찍은 비슷한 사진이
    양쪽에 섞이면 시험 점수가 실제보다 높게 나오기 때문이다.
    """
    groups, skipped = {}, []
    for f in image_files():
        g = group_of(f)
        if g != BACKGROUND and not label_path(f).exists():
            skipped.append(f)
            continue
        groups.setdefault(g, []).append(f)
    train, val = [], []
    for files in groups.values():
        n_val = max(1, round(len(files) * val_ratio)) if len(files) >= 2 else 0
        cut = len(files) - n_val
        train += files[:cut]
        val += files[cut:]
    return train, val, skipped


def write_yaml(train, val):
    """train.txt, val.txt, data.yaml 만들기 → data.yaml 경로"""
    root = DATA.resolve()
    for name, files in (("train", train), ("val", val)):
        (DATA / f"{name}.txt").write_text("\n".join(str(Path(f).resolve()) for f in files) + "\n", encoding="utf-8")
    lines = [f"path: {root.as_posix()}", "train: train.txt", "val: val.txt", "names:"]
    lines += [f"  {i}: {c}" for i, c in enumerate(CLASSES)]
    p = DATA / "data.yaml"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p.resolve()
