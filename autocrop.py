"""
Module xử lý tự động phát hiện và cắt bỏ viền đen (Auto-crop Black Borders),
điều chỉnh màu sắc (Sáng / Tương phản / Bão hòa / Tông ấm-lạnh),
tăng sáng/tăng nét và gắn lớp phủ thông tin bác sĩ/bệnh nhân cho cả ảnh tĩnh và video.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import List, Optional, Tuple
import math
import os
import re
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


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
    alpha: float = 1.12,
    beta: float = 16.0,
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
    alpha: float = 1.12,
    beta: float = 16.0,
    sharpen: bool = True,
) -> List[str]:
    """
    Tạo chuỗi bộ lọc FFmpeg tối ưu dung lượng & chất lượng cho video y khoa:
    - `hqdn3d`: khử nhiễu hạt nhẹ của Capture Card (giảm mạnh dung lượng MP4 mà không làm mờ chi tiết)
    - `lutrgb`: tăng sáng/tương phản clip(val * alpha + beta, 0, 255) trên 3 kênh R/G/B
    - `unsharp`: tăng nét kênh độ sáng (luma) gọn sạch, không khuếch đại nhiễu màu
    """
    a = f"{float(alpha):.4f}"
    b = f"{float(beta):.4f}"
    expr = f"clip(val*{a}+{b},0,255)"
    filters = [
        "hqdn3d=1.2:1.2:3:3",
        f"lutrgb=r='{expr}':g='{expr}':b='{expr}'",
    ]

    if sharpen:
        filters.append("unsharp=3:3:0.45:3:3:0.0")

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


# ----------------------------------------------------------------------
# THÔNG TIN BÁC SĨ / BỆNH NHÂN (LỚP PHỦ GÓC TRÊN TRÁI & TIỀN TỐ TÊN FILE)
# ----------------------------------------------------------------------
def sanitize_filename_part(text: str) -> str:
    """Làm sạch chuỗi để gắn vào tên file an toàn trên Windows/macOS/Linux (giữ nguyên tiếng Việt)."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "-", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = cleaned.strip(" .-")
    return cleaned


@dataclass(frozen=True)
class OverlayInfo:
    """Thông tin bác sĩ & bệnh nhân hiển thị nhỏ ở góc trên bên trái màn hình và gắn tiền tố file."""

    doctor: str = ""
    patient_name: str = ""
    patient_id: str = ""

    def normalized(self) -> "OverlayInfo":
        return OverlayInfo(
            doctor=(self.doctor or "").strip(),
            patient_name=(self.patient_name or "").strip(),
            patient_id=(self.patient_id or "").strip(),
        )

    @property
    def lines(self) -> Tuple[str, ...]:
        info = self.normalized()
        result: List[str] = []
        if info.doctor:
            result.append(f"BS: {info.doctor}")
        if info.patient_name:
            result.append(f"BN: {info.patient_name}")
        if info.patient_id:
            result.append(f"Mã BN: {info.patient_id}")
        return tuple(result)

    @property
    def is_empty(self) -> bool:
        return len(self.lines) == 0

    @property
    def file_prefix(self) -> str:
        """
        Tiền tố tên file cho ảnh chụp & video:
        - Nếu nhập cả mã và tên bệnh nhân: '<mã> - <tên bệnh nhân>'
        - Nếu chỉ nhập 1 trong 2: dùng phần đã nhập
        - Nếu không nhập cả 2: '' (giữ nguyên tên file mặc định)
        """
        pid = sanitize_filename_part(self.patient_id)
        pname = sanitize_filename_part(self.patient_name)
        parts = [p for p in (pid, pname) if p]
        return " - ".join(parts)


@lru_cache(maxsize=16)
def _load_overlay_font(font_size: int) -> ImageFont.ImageFont:
    """Tải font TrueType hỗ trợ đầy đủ dấu tiếng Việt trên Windows, macOS và Linux."""
    candidates: List[str] = []
    if sys.platform.startswith("win"):
        win_fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        candidates.extend([
            os.path.join(win_fonts, "segoeui.ttf"),
            os.path.join(win_fonts, "arial.ttf"),
            os.path.join(win_fonts, "tahoma.ttf"),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/SFNS.ttf",
        ])
    else:
        candidates.extend([
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        ])

    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=font_size)
            except Exception:
                continue

    try:
        return ImageFont.load_default(size=font_size)
    except TypeError:
        return ImageFont.load_default()


def _truncate_line_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_text_w: int,
) -> str:
    """Cắt gọn chuỗi có dấu '…' nếu vượt quá chiều rộng cho phép."""
    if max_text_w <= 20:
        return text
    l, _, r, _ = draw.textbbox((0, 0), text, font=font)
    if (r - l) <= max_text_w:
        return text

    trimmed = text
    while len(trimmed) > 3:
        trimmed = trimmed[:-1]
        candidate = trimmed.rstrip() + "…"
        l, _, r, _ = draw.textbbox((0, 0), candidate, font=font)
        if (r - l) <= max_text_w:
            return candidate
    return trimmed + "…"


CLOCK_WIDTH_REF = "88/88/8888 88:88:88"


def _compute_overlay_font_size(frame_height: int) -> int:
    """Cỡ chữ nhỏ gọn, tỉ lệ theo chiều cao khung hình (~14px ở 720p, ~11px trên khung preview)."""
    return max(11, min(15, int(round(max(240, frame_height) * 0.019))))


def _render_lines_rgba(
    lines: Tuple[str, ...],
    font_size: int,
    max_width: Optional[int],
    has_clock_first: bool = False,
) -> Optional[Image.Image]:
    if not lines:
        return None

    font = _load_overlay_font(font_size)
    pad_x = 7
    pad_y = 4
    line_gap = 3

    dummy = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy)

    max_text_w = (max(24, max_width - pad_x * 2)) if max_width is not None else None
    fitted_lines: List[str] = []
    metrics: List[Tuple[int, int, int, int]] = []
    max_line_w = 0
    total_text_h = 0

    for idx, raw_line in enumerate(lines):
        line = (
            _truncate_line_to_width(dummy_draw, raw_line, font, max_text_w)
            if max_text_w is not None
            else raw_line
        )
        fitted_lines.append(line)
        l, t, r, b = dummy_draw.textbbox((0, 0), line, font=font)
        lw = max(1, r - l)
        lh = max(1, b - t)
        if idx == 0 and has_clock_first:
            rl, rt, rr, rb = dummy_draw.textbbox((0, 0), CLOCK_WIDTH_REF, font=font)
            lw = max(lw, rr - rl)
            lh = max(lh, rb - rt)
        metrics.append((l, t, lw, lh))
        if lw > max_line_w:
            max_line_w = lw
        total_text_h += lh
        if idx > 0:
            total_text_h += line_gap

    badge_w = max(2, max_line_w + pad_x * 2)
    badge_h = max(2, total_text_h + pad_y * 2)

    img = Image.new("RGBA", (badge_w, badge_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        [(0, 0), (badge_w - 1, badge_h - 1)],
        radius=5,
        fill=(0, 0, 0, 130),
    )

    y_cursor = pad_y
    for line, (l, t, _lw, lh) in zip(fitted_lines, metrics):
        tx = pad_x - l
        ty = y_cursor - t
        # Bóng đổ mảnh 1px giúp chữ trắng luôn sắc nét trên mọi nền sáng/tối
        draw.text((tx + 1, ty + 1), line, font=font, fill=(0, 0, 0, 190))
        draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 245))
        y_cursor += lh + line_gap

    return img


def _build_overlay_lines(
    info: Optional[OverlayInfo],
    clock_text: Optional[str] = None,
) -> Tuple[Tuple[str, ...], bool]:
    """Ghép dòng đồng hồ lên phía trên dòng tên bác sĩ/bệnh nhân."""
    clk = (clock_text or "").strip()
    info_lines = info.lines if info is not None else ()
    if clk:
        return (clk,) + info_lines, True
    return info_lines, False


def render_info_overlay_rgba(
    info: Optional[OverlayInfo],
    frame_height: int,
    max_width: Optional[int] = None,
    clock_text: Optional[str] = None,
) -> Optional[Image.Image]:
    """
    Kết xuất nhãn đồng hồ + thông tin bác sĩ/bệnh nhân nhỏ gọn (RGBA) để dán lên góc trên bên trái
    của Live Preview, ảnh chụp JPG và video MP4.
    """
    lines, has_clock = _build_overlay_lines(info, clock_text=clock_text)
    if not lines:
        return None

    font_size = _compute_overlay_font_size(frame_height)
    return _render_lines_rgba(
        lines,
        font_size=font_size,
        max_width=max_width,
        has_clock_first=has_clock,
    )


@lru_cache(maxsize=32)
def _render_cached_overlay_arrays(
    lines: Tuple[str, ...],
    font_size: int,
    max_width: int,
    has_clock_first: bool,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """Cache mảng BGR & alpha cho Live Preview 30 FPS mà không phải vẽ lại PIL mỗi khung hình."""
    img = _render_lines_rgba(
        lines,
        font_size=font_size,
        max_width=max_width,
        has_clock_first=has_clock_first,
    )
    if img is None:
        return None

    rgba = np.asarray(img, dtype=np.uint8)
    bgr = rgba[:, :, [2, 1, 0]].astype(np.float32)
    alpha = (rgba[:, :, 3:4].astype(np.float32)) / 255.0
    bgr.setflags(write=False)
    alpha.setflags(write=False)
    return bgr, alpha


def draw_info_overlay_bgr(
    frame: np.ndarray,
    info: Optional[OverlayInfo],
    margin: int = 8,
    clock_text: Optional[str] = None,
) -> np.ndarray:
    """Dán lớp phủ đồng hồ + thông tin bác sĩ/bệnh nhân lên góc trên bên trái khung hình BGR."""
    if frame is None or frame.size == 0:
        return frame

    lines, has_clock = _build_overlay_lines(info, clock_text=clock_text)
    if not lines:
        return frame

    fh, fw = frame.shape[:2]
    if fw <= margin * 2 + 20 or fh <= margin * 2 + 20:
        return frame

    font_size = _compute_overlay_font_size(fh)
    # Làm tròn max_width về bội số 16 để tái sử dụng cache hiệu quả khi cửa sổ đổi kích thước
    max_width = max(48, ((fw - margin * 2) // 16) * 16)
    cached = _render_cached_overlay_arrays(lines, font_size, max_width, has_clock)
    if cached is None:
        return frame

    overlay_bgr, alpha = cached
    oh, ow = overlay_bgr.shape[:2]

    y1 = margin
    x1 = margin
    y2 = min(fh, y1 + oh)
    x2 = min(fw, x1 + ow)
    rh = y2 - y1
    rw = x2 - x1
    if rh <= 0 or rw <= 0:
        return frame

    out = frame.copy()
    roi = out[y1:y2, x1:x2].astype(np.float32)
    ov = overlay_bgr[:rh, :rw]
    al = alpha[:rh, :rw]
    blended = roi * (1.0 - al) + ov * al
    out[y1:y2, x1:x2] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def save_info_overlay_png(
    info: Optional[OverlayInfo],
    output_path: str,
    frame_height: int,
    max_width: Optional[int] = None,
    clock_text: Optional[str] = None,
) -> bool:
    """Lưu nhãn thông tin thành ảnh PNG trong suốt (RGBA) để FFmpeg ghép lên góc trên bên trái video."""
    img = render_info_overlay_rgba(
        info,
        frame_height=frame_height,
        max_width=max_width,
        clock_text=clock_text,
    )
    if img is None:
        return False
    img.save(output_path, format="PNG")
    return True


def write_clock_overlay_rawvideo(
    info: Optional[OverlayInfo],
    output_path: str,
    start_wall_time: datetime,
    duration_sec: float,
    frame_height: int,
    max_width: Optional[int] = None,
) -> Optional[Tuple[int, int]]:
    """
    Tạo 1 file rawvideo RGBA tốc độ 1 FPS chứa đồng hồ chạy theo từng giây (phía trên tên bác sĩ)
    + thông tin bác sĩ/bệnh nhân cố định để FFmpeg ghép lên góc trên trái video MP4 cực nhanh,
    không phụ thuộc libfreetype/fontconfig.
    Trả về kích thước (width, height) của lớp phủ.
    """
    font_size = _compute_overlay_font_size(frame_height)
    font = _load_overlay_font(font_size)
    pad_x = 7
    pad_y = 4
    line_gap = 3

    dummy = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy)
    max_text_w = (max(24, max_width - pad_x * 2)) if max_width is not None else None

    # Đo kích thước dòng đồng hồ theo chuỗi rộng nhất để khung không bị rung giữa các giây
    cl, ct, cr, cb = dummy_draw.textbbox((0, 0), CLOCK_WIDTH_REF, font=font)
    clock_w = max(1, cr - cl)
    clock_h = max(1, cb - ct)

    static_lines_raw = info.lines if info is not None else ()
    static_fitted: List[str] = []
    static_metrics: List[Tuple[int, int, int, int]] = []
    max_line_w = clock_w
    total_text_h = clock_h

    for raw_line in static_lines_raw:
        line = (
            _truncate_line_to_width(dummy_draw, raw_line, font, max_text_w)
            if max_text_w is not None
            else raw_line
        )
        static_fitted.append(line)
        l, t, r, b = dummy_draw.textbbox((0, 0), line, font=font)
        lw = max(1, r - l)
        lh = max(1, b - t)
        static_metrics.append((l, t, lw, lh))
        if lw > max_line_w:
            max_line_w = lw
        total_text_h += line_gap + lh

    badge_w = max(2, max_line_w + pad_x * 2)
    badge_h = max(2, total_text_h + pad_y * 2)

    # Vẽ sẵn nền + các dòng BS / BN / Mã BN đúng 1 lần duy nhất
    base_img = Image.new("RGBA", (badge_w, badge_h), (0, 0, 0, 0))
    base_draw = ImageDraw.Draw(base_img)
    base_draw.rounded_rectangle(
        [(0, 0), (badge_w - 1, badge_h - 1)],
        radius=5,
        fill=(0, 0, 0, 130),
    )

    y_cursor = pad_y + clock_h + line_gap
    for line, (l, t, _lw, lh) in zip(static_fitted, static_metrics):
        tx = pad_x - l
        ty = y_cursor - t
        base_draw.text((tx + 1, ty + 1), line, font=font, fill=(0, 0, 0, 190))
        base_draw.text((tx, ty), line, font=font, fill=(255, 255, 255, 245))
        y_cursor += lh + line_gap

    total_seconds = max(1, int(math.ceil(max(0.0, duration_sec))) + 1)
    with open(output_path, "wb") as f:
        for sec_idx in range(total_seconds):
            ts_str = (start_wall_time + timedelta(seconds=sec_idx)).strftime("%d/%m/%Y %H:%M:%S")
            frame_img = base_img.copy()
            d = ImageDraw.Draw(frame_img)
            sl, st, _, _ = d.textbbox((0, 0), ts_str, font=font)
            tx = pad_x - sl
            ty = pad_y - st
            d.text((tx + 1, ty + 1), ts_str, font=font, fill=(0, 0, 0, 190))
            d.text((tx, ty), ts_str, font=font, fill=(255, 255, 255, 245))
            f.write(frame_img.tobytes())

    return badge_w, badge_h
