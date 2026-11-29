"""
Module xử lý tự động phát hiện và cắt bỏ viền đen (Auto-crop Black Borders),
điều chỉnh màu sắc (Sáng / Tương phản / Bão hòa / Tông ấm-lạnh),
và tăng sáng/tăng nét cho cả ảnh tĩnh và video.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple
import cv2
import numpy as np


@dataclass(frozen=True)
class CropBox:
    """Tọa độ vùng nội dung hợp lệ theo định dạng FFmpeg: crop=w:h:x:y."""

    x: int
    y: int
    width: int
    height: int
    orig_width: int
    orig_height: int

    @property
    def is_cropped(self) -> bool:
        """Trả về True nếu vùng cắt thực sự nhỏ hơn khung hình gốc."""
        return (
            self.x > 0
            or self.y > 0
            or self.width < self.orig_width
            or self.height < self.orig_height
        )

    def to_ffmpeg_filter(self) -> str:
        """Chuyển đổi sang chuỗi bộ lọc crop của FFmpeg."""
        return f"crop={self.width}:{self.height}:{self.x}:{self.y}"


@dataclass(frozen=True)
class ColorSettings:
    """Thông số điều chỉnh màu sắc do người dùng cấu hình trên thanh trượt."""

    brightness: float = 0.0     # -50 .. +50
    contrast: float = 1.0       # 0.50 .. 1.80
    saturation: float = 1.0     # 0.00 .. 2.00
    warmth: float = 0.0         # -30 .. +30 (dương: ấm/tăng đỏ, âm: lạnh/tăng xanh)

    @property
    def is_neutral(self) -> bool:
        return (
            abs(self.brightness) < 1e-3
            and abs(self.contrast - 1.0) < 1e-3
            and abs(self.saturation - 1.0) < 1e-3
            and abs(self.warmth) < 1e-3
        )


# Ma trận kernel 5x5 để ăn mòn (erode) lọc nhiễu & chữ nhỏ nằm ngoài vùng nội soi
ERODE_KERNEL = np.ones((5, 5), np.uint8)

# Ma trận tích chập 3x3 tăng độ nét
SHARPEN_KERNEL = np.array(
    [
        [0, -1, 0],
        [-1, 5, -1],
        [0, -1, 0],
    ],
    dtype=np.float32,
)


def _make_even_box(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    orig_w: int,
    orig_h: int,
) -> Tuple[int, int, int, int]:
    """
    Chuẩn hóa kích thước chiều rộng/chiều cao thành số chẵn.
    Codec H.264 (yuv420p) bắt buộc width và height phải chia hết cho 2.
    """
    x1 = max(0, min(x1, orig_w - 2))
    y1 = max(0, min(y1, orig_h - 2))
    x2 = max(x1 + 2, min(x2, orig_w))
    y2 = max(y1 + 2, min(y2, orig_h))

    w = x2 - x1
    h = y2 - y1

    if w % 2 != 0:
        if x2 < orig_w:
            w += 1
        elif x1 > 0:
            x1 -= 1
            w += 1
        else:
            w -= 1

    if h % 2 != 0:
        if y2 < orig_h:
            h += 1
        elif y1 > 0:
            y1 -= 1
            h += 1
        else:
            h -= 1

    return x1, y1, max(2, w), max(2, h)


def detect_frame_crop_box(
    frame: np.ndarray,
    threshold: int = 12,
    trim: int = 6,
    min_border_px: int = 4,
    ensure_even: bool = False,
) -> Optional[CropBox]:
    """
    Phát hiện vùng chứa nội dung chính (contour lớn nhất) trong một khung hình BGR,
    tự động bỏ qua chữ/thông số nhỏ trên dải viền đen của máy nội soi/siêu âm.
    """
    if frame is None or frame.size == 0:
        return None

    orig_h, orig_w = frame.shape[:2]

    if frame.ndim == 3:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    else:
        gray = frame

    _, mask = cv2.threshold(gray, int(threshold), 255, cv2.THRESH_BINARY)
    mask = cv2.erode(mask, ERODE_KERNEL, iterations=1)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    largest = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(largest)

    if w < 32 or h < 32:
        return None

    trim_px = max(0, int(trim))
    if trim_px > 0 and w > trim_px * 2 + 16 and h > trim_px * 2 + 16:
        x += trim_px
        y += trim_px
        w -= trim_px * 2
        h -= trim_px * 2

    x = max(0, min(x, orig_w - 2))
    y = max(0, min(y, orig_h - 2))
    w = max(2, min(w, orig_w - x))
    h = max(2, min(h, orig_h - y))

    if ensure_even:
        x, y, w, h = _make_even_box(x, y, x + w, y + h, orig_w, orig_h)

    if (orig_w - w) < min_border_px and (orig_h - h) < min_border_px:
        return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

    return CropBox(x=x, y=y, width=w, height=h, orig_width=orig_w, orig_height=orig_h)


def auto_crop_image(
    frame: np.ndarray,
    threshold: int = 12,
    trim: int = 6,
) -> Tuple[np.ndarray, CropBox]:
    """Tự động cắt bỏ viền đen cho ảnh tĩnh theo thuật toán Contour lớn nhất + Trim."""
    orig_h, orig_w = frame.shape[:2]
    box = detect_frame_crop_box(
        frame,
        threshold=threshold,
        trim=trim,
        ensure_even=False,
    )

    if box is None or not box.is_cropped:
        full_box = CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)
        return frame, full_box

    cropped = frame[box.y : box.y + box.height, box.x : box.x + box.width]
    return cropped, box


def apply_color_adjustments(
    frame: np.ndarray,
    color: Optional[ColorSettings],
) -> np.ndarray:
    """
    Áp dụng bộ chỉnh màu (Độ sáng, Tương phản, Bão hòa, Tông ấm/lạnh) cho khung hình BGR.
    Dùng cho cả Live Preview, Chụp ảnh và đồng bộ với FFmpeg Video.
    """
    if frame is None or frame.size == 0 or color is None or color.is_neutral:
        return frame

    out = frame

    # 1. Tương phản xoay quanh mức xám trung tính 128 + Độ sáng
    if abs(color.contrast - 1.0) > 1e-3 or abs(color.brightness) > 1e-3:
        alpha = float(color.contrast)
        beta = float(color.brightness) + 128.0 * (1.0 - alpha)
        out = cv2.convertScaleAbs(out, alpha=alpha, beta=beta)

    # 2. Độ bão hòa màu (Saturation) trong hệ HSV
    if abs(color.saturation - 1.0) > 1e-3:
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
        s_ch = hsv[:, :, 1].astype(np.float32) * float(color.saturation)
        hsv[:, :, 1] = np.clip(s_ch, 0, 255).astype(np.uint8)
        out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    # 3. Cân bằng tông màu Ấm / Lạnh (+Đỏ / -Xanh dương)
    if abs(color.warmth) > 1e-3:
        w = int(round(color.warmth))
        b, g, r = cv2.split(out)
        if w > 0:
            r = cv2.add(r, w)
            b = cv2.subtract(b, w)
        else:
            r = cv2.subtract(r, -w)
            b = cv2.add(b, -w)
        out = cv2.merge((b, g, r))

    return out


def build_ffmpeg_color_filters(color: Optional[ColorSettings]) -> List[str]:
    """Tạo chuỗi bộ lọc FFmpeg khớp chính xác với `apply_color_adjustments`."""
    if color is None or color.is_neutral:
        return []

    filters: List[str] = []

    if abs(color.contrast - 1.0) > 1e-3 or abs(color.brightness) > 1e-3:
        alpha = float(color.contrast)
        beta = float(color.brightness) + 128.0 * (1.0 - alpha)
        expr = f"clip(val*{alpha:.4f}+{beta:.4f},0,255)"
        filters.append(f"lutrgb=r='{expr}':g='{expr}':b='{expr}'")

    if abs(color.saturation - 1.0) > 1e-3:
        filters.append(f"eq=saturation={float(color.saturation):.4f}")

    if abs(color.warmth) > 1e-3:
        w = float(color.warmth)
        r_expr = f"clip(val+{w:.4f},0,255)"
        b_expr = f"clip(val-{w:.4f},0,255)"
        filters.append(f"lutrgb=r='{r_expr}':b='{b_expr}'")

    return filters


def enhance_image_frame(
    frame: np.ndarray,
    alpha: float = 1.08,
    beta: float = 8.0,
    sharpen: bool = True,
) -> np.ndarray:
    """Tăng sáng/tương phản và tăng độ nét cho khung hình BGR sau khi đã cắt viền đen."""
    if frame is None or frame.size == 0:
        return frame

    enhanced = cv2.convertScaleAbs(frame, alpha=float(alpha), beta=float(beta))
    if sharpen:
        enhanced = cv2.filter2D(enhanced, -1, SHARPEN_KERNEL)
    return enhanced


def build_ffmpeg_enhance_filters(
    alpha: float = 1.08,
    beta: float = 8.0,
    sharpen: bool = True,
) -> List[str]:
    """
    Tạo chuỗi bộ lọc FFmpeg tương đương chính xác với `enhance_image_frame`:
    - `lutrgb`: tính trực tiếp clip(val * alpha + beta, 0, 255) trên 3 kênh R/G/B
    - `convolution`: tích chập đúng ma trận tăng nét [[0,-1,0],[-1,5,-1],[0,-1,0]]
    """
    a = f"{float(alpha):.4f}"
    b = f"{float(beta):.4f}"
    expr = f"clip(val*{a}+{b},0,255)"
    filters = [f"lutrgb=r='{expr}':g='{expr}':b='{expr}'"]

    if sharpen:
        k = "0 -1 0 -1 5 -1 0 -1 0"
        filters.append(f"convolution={k}:{k}:{k}:0 0 0 0 1 0 0 0 0")

    return filters


def detect_video_crop_box(
    video_path: str,
    threshold: int = 12,
    trim: int = 6,
    sample_count: int = 24,
) -> Optional[CropBox]:
    """
    Lấy mẫu nhiều khung hình rải đều trong video, phát hiện vùng nội dung chính
    bằng thuật toán Contour lớn nhất + Trim và lấy vùng hợp (union) để cắt sạch viền đen.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None

    try:
        orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        if orig_w <= 0 or orig_h <= 0:
            return None

        if total_frames > 0:
            actual_samples = min(sample_count, total_frames)
            indices = np.unique(np.linspace(0, total_frames - 1, actual_samples, dtype=int))
        else:
            indices = None

        boxes: List[CropBox] = []

        if indices is not None:
            for idx in indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
                ret, frame = cap.read()
                if not ret or frame is None:
                    continue
                box = detect_frame_crop_box(
                    frame,
                    threshold=threshold,
                    trim=trim,
                    min_border_px=0,
                    ensure_even=False,
                )
                if box is not None:
                    boxes.append(box)
        else:
            step = 5
            idx = 0
            while len(boxes) < sample_count and idx < 300:
                ret, frame = cap.read()
                if not ret:
                    break
                if idx % step == 0:
                    box = detect_frame_crop_box(
                        frame,
                        threshold=threshold,
                        trim=trim,
                        min_border_px=0,
                        ensure_even=False,
                    )
                    if box is not None:
                        boxes.append(box)
                idx += 1

        if not boxes:
            return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

        min_x1 = min(b.x for b in boxes)
        min_y1 = min(b.y for b in boxes)
        max_x2 = max(b.x + b.width for b in boxes)
        max_y2 = max(b.y + b.height for b in boxes)

        x, y, w, h = _make_even_box(min_x1, min_y1, max_x2, max_y2, orig_w, orig_h)

        if (orig_w - w) < 4 and (orig_h - h) < 4:
            return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

        return CropBox(x=x, y=y, width=w, height=h, orig_width=orig_w, orig_height=orig_h)
    finally:
        cap.release()
