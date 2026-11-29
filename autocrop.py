"""
Module xử lý tự động phát hiện và cắt bỏ viền đen (Auto-crop Black Borders)
cho cả ảnh tĩnh và video bằng OpenCV & NumPy.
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
    threshold: int = 15,
    noise_ratio: float = 0.01,
    min_border_px: int = 4,
    ensure_even: bool = False,
) -> Optional[CropBox]:
    """
    Phát hiện vùng chứa nội dung thực tế trong một khung hình BGR (loại bỏ viền đen 4 cạnh).

    Args:
        frame: Ảnh đầu vào dạng NumPy array (H, W, 3) theo hệ màu BGR của OpenCV.
        threshold: Ngưỡng độ sáng tối thiểu (0-255) để phân biệt nội dung với viền đen.
        noise_ratio: Tỷ lệ pixel sáng tối thiểu trên mỗi hàng/cột để chống nhiễu hạt
                     từ webcam hoặc capture card (mặc định 1%).
        min_border_px: Chỉ cắt nếu tổng viền bị loại bỏ >= giá trị này để tránh cắt vô ích.
        ensure_even: Ép kích thước width/height thành số chẵn (cần thiết cho video H.264).

    Returns:
        CropBox nếu tìm thấy nội dung hợp lệ, hoặc None nếu toàn bộ khung hình tối đen.
    """
    if frame is None or frame.size == 0:
        return None

    orig_h, orig_w = frame.shape[:2]

    # Chuyển sang ảnh xám để đo độ sáng pixel
    if frame.ndim == 3:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    else:
        gray = frame

    # Mặt nạ nhị phân các pixel có độ sáng vượt ngưỡng đen
    bright_mask = gray > threshold

    # Đếm tỷ lệ pixel sáng trên từng hàng và từng cột để bỏ qua nhiễu đơn điểm (hot pixel)
    row_bright_ratio = np.mean(bright_mask, axis=1)
    col_bright_ratio = np.mean(bright_mask, axis=0)

    active_rows = np.where(row_bright_ratio >= noise_ratio)[0]
    active_cols = np.where(col_bright_ratio >= noise_ratio)[0]

    # Dự phòng: nếu vật thể sáng rất nhỏ (< noise_ratio), dùng ngưỡng lỏng hơn (> 0 pixel)
    if active_rows.size == 0 or active_cols.size == 0:
        active_rows = np.where(np.any(bright_mask, axis=1))[0]
        active_cols = np.where(np.any(bright_mask, axis=0))[0]

    # Nếu toàn bộ khung hình đều đen (ví dụ đang đóng nắp camera)
    if active_rows.size == 0 or active_cols.size == 0:
        return None

    y1 = int(active_rows[0])
    y2 = int(active_rows[-1]) + 1
    x1 = int(active_cols[0])
    x2 = int(active_cols[-1]) + 1

    w = x2 - x1
    h = y2 - y1

    # Bỏ qua nếu vùng nội dung phát hiện quá nhỏ (có thể chỉ là nhiễu)
    if w < 16 or h < 16:
        return None

    if ensure_even:
        x1, y1, w, h = _make_even_box(x1, y1, x2, y2, orig_w, orig_h)

    # Nếu viền đen phát hiện quá nhỏ (< min_border_px), giữ nguyên khung hình gốc
    removed_w = orig_w - w
    removed_h = orig_h - h
    if removed_w < min_border_px and removed_h < min_border_px:
        return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

    return CropBox(x=x1, y=y1, width=w, height=h, orig_width=orig_w, orig_height=orig_h)


def auto_crop_image(
    frame: np.ndarray,
    threshold: int = 15,
    noise_ratio: float = 0.01,
) -> Tuple[np.ndarray, CropBox]:
    """
    Tự động cắt bỏ viền đen cho ảnh tĩnh trước khi lưu.

    Returns:
        Tuple (ảnh_đã_cắt, CropBox). Nếu không tìm thấy viền đen hoặc ảnh tối hoàn toàn,
        trả về ảnh gốc nguyên vẹn.
    """
    orig_h, orig_w = frame.shape[:2]
    box = detect_frame_crop_box(
        frame,
        threshold=threshold,
        noise_ratio=noise_ratio,
        ensure_even=False,
    )

    if box is None or not box.is_cropped:
        full_box = CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)
        return frame, full_box

    cropped = frame[box.y : box.y + box.height, box.x : box.x + box.width]
    return cropped, box


# Nhân chập 3x3 tăng độ nét tiêu chuẩn cho ảnh y khoa & chụp từ thiết bị
SHARPEN_KERNEL = np.array(
    [
        [0, -1, 0],
        [-1, 5, -1],
        [0, -1, 0],
    ],
    dtype=np.float32,
)


def enhance_image_frame(
    frame: np.ndarray,
    alpha: float = 1.08,
    beta: float = 8.0,
    sharpen: bool = True,
) -> np.ndarray:
    """
    Tăng sáng/tương phản và tăng độ nét cho khung hình BGR sau khi đã cắt viền đen.
    Luôn gọi SAU bước cắt viền đen để việc cộng beta không làm sai lệch ngưỡng đen.

    Args:
        frame: Khung hình BGR đầu vào.
        alpha: Hệ số tương phản (mặc định 1.08).
        beta: Độ tăng sáng cộng thêm (mặc định +8).
        sharpen: Bật bộ lọc tăng độ nét 3x3 (kernel [[0,-1,0],[-1,5,-1],[0,-1,0]]).
    """
    if frame is None or frame.size == 0:
        return frame

    # 1. Tăng sáng & độ tương phản
    enhanced = cv2.convertScaleAbs(frame, alpha=float(alpha), beta=float(beta))

    # 2. Tăng độ nét bằng tích chập 3x3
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
    threshold: int = 15,
    sample_count: int = 24,
    noise_ratio: float = 0.01,
) -> Optional[CropBox]:
    """
    Lấy mẫu nhiều khung hình rải đều trong video để tìm vùng nội dung tổng hợp (union)
    nhằm cắt sạch viền đen (letterbox/pillarbox) mà không cắt mất nội dung thật.

    Args:
        video_path: Đường dẫn file video tạm cần phân tích.
        threshold: Ngưỡng độ sáng phân biệt viền đen.
        sample_count: Số khung hình mẫu tối đa cần kiểm tra.
        noise_ratio: Ngưỡng lọc nhiễu pixel trên mỗi hàng/cột.

    Returns:
        CropBox chuẩn kích thước chẵn cho FFmpeg, hoặc None nếu không cần cắt.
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

        # Xác định các chỉ số khung hình cần lấy mẫu rải đều trên toàn video
        if total_frames > 0:
            actual_samples = min(sample_count, total_frames)
            indices = np.linspace(0, total_frames - 1, actual_samples, dtype=int)
            indices = np.unique(indices)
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
                    noise_ratio=noise_ratio,
                    min_border_px=0,
                    ensure_even=False,
                )
                if box is not None:
                    boxes.append(box)
        else:
            # Dự phòng nếu container không báo tổng số frame: đọc tuần tự tối đa 150 frame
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
                        noise_ratio=noise_ratio,
                        min_border_px=0,
                        ensure_even=False,
                    )
                    if box is not None:
                        boxes.append(box)
                idx += 1

        if not boxes:
            # Video tối đen hoàn toàn -> không cắt
            return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

        # Lấy hợp (union) của tất cả các khung nội dung phát hiện được
        # để đảm bảo không cắt lẹm vào các cảnh tối cục bộ ở một vài khung hình.
        min_x1 = min(b.x for b in boxes)
        min_y1 = min(b.y for b in boxes)
        max_x2 = max(b.x + b.width for b in boxes)
        max_y2 = max(b.y + b.height for b in boxes)

        x, y, w, h = _make_even_box(min_x1, min_y1, max_x2, max_y2, orig_w, orig_h)

        # Chỉ áp dụng cắt nếu loại bỏ được ít nhất 4 pixel viền đen
        if (orig_w - w) < 4 and (orig_h - h) < 4:
            return CropBox(0, 0, orig_w, orig_h, orig_w, orig_h)

        return CropBox(x=x, y=y, width=w, height=h, orig_width=orig_w, orig_height=orig_h)
    finally:
        cap.release()
