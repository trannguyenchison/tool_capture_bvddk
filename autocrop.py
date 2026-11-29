"""
Module xử lý tự động phát hiện và cắt bỏ viền đen (Auto-crop Black Borders)
chuyên dụng cho ảnh/video nội soi, siêu âm, capture card và webcam.
Thuật toán chuẩn từ AutoCropNoiSoi:
  Grayscale -> Threshold -> Erode 5x5 -> Largest External Contour -> BoundingRect -> Trim 4 cạnh
Kết hợp tăng sáng/tương phản (alpha=1.08, beta=+8) và tăng độ nét 3x3 cho cả ảnh và video.
"""

from dataclasses import dataclass
from typing import Optional, Tuple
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

    Args:
        frame: Ảnh đầu vào dạng NumPy array (H, W, 3) hệ màu BGR của OpenCV.
        threshold: Ngưỡng độ sáng (mặc định 12).
        trim: Số pixel gọt thêm vào trong ở cả 4 cạnh để loại sạch viền mờ (mặc định 6).
        min_border_px: Chỉ cắt nếu tổng viền loại bỏ >= giá trị này.
        ensure_even: Ép kích thước width/height thành số chẵn (cần thiết cho video H.264).
    """
    if frame is None or frame.size == 0:
        return None

    orig_h, orig_w = frame.shape[:2]

    # 1. Chuyển ảnh xám & nhị phân hóa theo ngưỡng đen
    if frame.ndim == 3:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    else:
        gray = frame

    _, mask = cv2.threshold(gray, int(threshold), 255, cv2.THRESH_BINARY)

    # 2. Ăn mòn (erode 5x5) để loại bỏ nhiễu hạt & chữ nhỏ trên phần viền đen
    mask = cv2.erode(mask, ERODE_KERNEL, iterations=1)

    # 3. Tìm tất cả đường viền ngoài và chọn vùng nội dung có diện tích lớn nhất
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    largest = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(largest)

    # Bỏ qua nếu vùng phát hiện quá nhỏ (ảnh tối đen hoàn toàn)
    if w < 32 or h < 32:
        return None

    # 4. Gọt thêm `trim` pixel ở 4 cạnh để sát hoàn toàn mép vùng hình ảnh thực
    trim_px = max(0, int(trim))
    if trim_px > 0 and w > trim_px * 2 + 16 and h > trim_px * 2 + 16:
        x += trim_px
        y += trim_px
        w -= trim_px * 2
        h -= trim_px * 2

    # Kẹp tọa độ an toàn trong phạm vi ảnh gốc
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
    """
    Tự động cắt bỏ viền đen cho ảnh tĩnh theo thuật toán Contour lớn nhất + Trim.
    """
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


def enhance_image_frame(
    frame: np.ndarray,
    alpha: float = 1.08,
    beta: float = 8.0,
    sharpen: bool = True,
) -> np.ndarray:
    """
    Tăng sáng/tương phản và tăng độ nét cho khung hình BGR sau khi đã cắt viền đen.
    """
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
) -> list[str]:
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

        boxes: list[CropBox] = []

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
