"""
Phần mềm Chụp ảnh & Quay video Y khoa (Tự động cắt viền đen)
Đơn vị: Phòng khám Đa khoa Trung Cang
Phụ trách IT: Sơn Trần IT - 0973003173

Tính năng:
- Giao diện nhận diện thương hiệu Xanh dương (#293585) & Xanh lá (#80C141) theo logo Trung Cang
- Chọn Camera laptop / Capture Card & Micro thu âm mượt mà (Inline Selector không bị đứng trên macOS)
- Cấu hình phím tắt chụp ảnh (tự lưu vào settings.json) & chụp ảnh ngay trong lúc đang quay video
- Tự động cắt viền đen cho cả ảnh và video bằng OpenCV/NumPy + FFmpeg
- Tương thích sẵn để đóng gói thành file .exe chạy độc lập trên Windows (PyInstaller)
"""

from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple
import json
import os
import re
import sys
import threading
import time
import tkinter as tk

import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image, ImageTk

from autocrop import auto_crop_image, enhance_image_frame
from recorder import (
    AVRecorder,
    AudioDevice,
    CameraDevice,
    RecordingResult,
    check_ffmpeg_available,
    list_cameras,
    list_microphones,
    open_camera_capture,
)

# ----------------------------------------------------------------------
# BẢNG MÀU THƯƠNG HIỆU PHÒNG KHÁM ĐA KHOA TRUNG CANG (Lấy chuẩn từ Logo)
# ----------------------------------------------------------------------
BRAND_BLUE = "#293585"          # Xanh dương đậm logo TRUNG CANG
BRAND_BLUE_HOVER = "#1E2868"    # Xanh dương đậm khi rê chuột
BRAND_BLUE_MID = "#5E71A8"      # Xanh dương trung tính cho nút phụ
BRAND_BLUE_MID_HOVER = "#495B91"
BRAND_BLUE_SOFT = "#EEF3FB"     # Nền xanh dương rất nhạt
BRAND_BLUE_BORDER = "#C7D6EE"   # Viền xanh dương nhẹ

BRAND_GREEN = "#80C141"         # Xanh lá chủ đạo logo TRUNG CANG
BRAND_GREEN_BTN = "#6EB332"     # Xanh lá đậm hơn 1 tông cho nút chữ trắng rõ nét
BRAND_GREEN_HOVER = "#5A9826"   # Xanh lá khi rê chuột
BRAND_GREEN_DARK = "#4A821C"    # Chữ xanh lá đậm dễ đọc trên nền sáng
BRAND_GREEN_SOFT = "#F2FAE9"    # Nền xanh lá rất nhạt
BRAND_GREEN_BORDER = "#BFE29C"  # Viền xanh lá nhẹ

APP_BG = "#EBF2FA"              # Nền tổng thể sạch sẽ kiểu y khoa
CARD_BG = "#FFFFFF"             # Nền thẻ bảng điều khiển
TEXT_DARK = "#1E293B"
TEXT_MUTED = "#64748B"

CLINIC_NAME = "Phòng khám Đa khoa Trung Cang"
IT_CONTACT = "Mr. Sơn: 0973 003 173 - Mr. Thành: 0907 87 2255"

ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")


def get_app_dir() -> Path:
    """Thư mục lưu file cấu hình (cạnh file .exe khi đóng gói hoặc cạnh main.py)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(relative_path: str) -> Path:
    """Tìm tài nguyên (logo, icon) tương thích cả lúc chạy Python và khi đóng gói PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = base / relative_path
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / relative_path


SETTINGS_FILE = get_app_dir() / "settings.json"

RESOLUTION_PRESETS: Dict[str, Optional[Tuple[int, int]]] = {
    "Auto": None,
    "1080p": (1920, 1080),
    "720p": (1280, 720),
    "480p": (640, 480),
}

MODIFIER_KEYSYMS = {
    "Shift_L", "Shift_R", "Control_L", "Control_R",
    "Alt_L", "Alt_R", "Meta_L", "Meta_R", "Super_L", "Super_R",
    "Caps_Lock", "Num_Lock",
}


def format_hotkey_display(tk_sequence: str) -> str:
    """Chuyển chuỗi phím tắt Tkinter (vd: '<Command-s>', '<F2>', '<space>') sang tên dễ đọc."""
    seq = tk_sequence.strip("<>")
    parts = seq.split("-")
    name_map = {
        "Command": "Cmd",
        "Control": "Ctrl",
        "Option": "Opt",
        "space": "Space",
        "Return": "Enter",
        "BackSpace": "Backspace",
    }
    pretty = [name_map.get(p, p.upper() if len(p) == 1 else p) for p in parts]
    return "+".join(pretty)


def event_to_tk_sequence(event: Any) -> Optional[str]:
    """
    Chuyển sự kiện bàn phím Tkinter thành chuỗi bind chuẩn (vd: '<F2>', '<space>', '<Control-s>').
    Lưu ý: Trên Windows Tkinter, bit 0x0008 là NumLock chứ không phải Alt — bỏ hoàn toàn Alt/Option
    để đổi phím tắt (kể cả khi bật NumLock hoặc dùng bàn đạp USB) luôn nhận đúng 1 phím sạch.
    """
    keysym = getattr(event, "keysym", "")
    if not keysym or keysym in MODIFIER_KEYSYMS:
        return None

    state = int(getattr(event, "state", 0))
    mods: List[str] = []

    if state & 0x0004:
        mods.append("Control")
    if sys.platform == "darwin" and (state & 0x0008):
        mods.append("Command")
    if (state & 0x0001) and len(keysym) > 1:
        mods.append("Shift")

    key_part = keysym.lower() if len(keysym) == 1 else keysym
    if mods:
        return f"<{'-'.join(mods)}-{key_part}>"
    return f"<{key_part}>"


class InlineSelector(ctk.CTkFrame):
    """
    Bộ chọn danh sách thả xuống ngay trong cửa sổ (Inline Dropdown).
    Khắc phục triệt để lỗi treo/đứng giao diện của `tk.Menu` / `CTkOptionMenu` trên macOS.
    """

    def __init__(
        self,
        master: Any,
        values: List[str],
        command: Optional[Callable[[str], None]] = None,
        on_expand: Optional[Callable[[], None]] = None,
        placeholder: str = "Đang quét...",
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)

        self._values: List[str] = list(values)
        self._selected: str = values[0] if values else placeholder
        self._command = command
        self._on_expand = on_expand
        self._expanded = False
        self._disabled = False

        self._header_btn = ctk.CTkButton(
            self,
            text=self._format_header(self._selected, expanded=False),
            anchor="w",
            height=34,
            fg_color=BRAND_BLUE_SOFT,
            hover_color="#DFEAFA",
            text_color=TEXT_DARK,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
            font=ctk.CTkFont(size=12),
            command=self._toggle_list,
        )
        self._header_btn.grid(row=0, column=0, sticky="ew")

        self._list_frame = ctk.CTkFrame(
            self,
            fg_color=CARD_BG,
            corner_radius=8,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        self._list_frame.grid_columnconfigure(0, weight=1)

    @staticmethod
    def _truncate(text: str, max_len: int = 34) -> str:
        return text if len(text) <= max_len else text[: max_len - 1] + "…"

    def _format_header(self, text: str, expanded: bool) -> str:
        arrow = "▲" if expanded else "▼"
        return f"{arrow}  {self._truncate(text)}"

    def get(self) -> str:
        return self._selected

    def set(self, value: str) -> None:
        self._selected = value
        self._header_btn.configure(text=self._format_header(value, self._expanded))
        if self._expanded:
            self._rebuild_items()

    def set_values(self, values: List[str], selected: Optional[str] = None) -> None:
        self._values = list(values)
        if selected is not None:
            self._selected = selected
        elif self._values:
            self._selected = self._values[0]
        self.collapse()
        self._header_btn.configure(text=self._format_header(self._selected, False))

    def set_state(self, state: str) -> None:
        self._disabled = state == "disabled"
        if self._disabled:
            self.collapse()
        self._header_btn.configure(state=state)

    def collapse(self) -> None:
        if self._expanded:
            self._expanded = False
            self._list_frame.grid_forget()
            self._header_btn.configure(text=self._format_header(self._selected, False))

    def _toggle_list(self) -> None:
        if self._disabled or not self._values:
            return
        if self._expanded:
            self.collapse()
        else:
            if self._on_expand is not None:
                self._on_expand()
            self._expanded = True
            self._header_btn.configure(text=self._format_header(self._selected, True))
            self._rebuild_items()
            self._list_frame.grid(row=1, column=0, sticky="ew", pady=(4, 0))

    def _rebuild_items(self) -> None:
        for child in self._list_frame.winfo_children():
            child.destroy()

        for row_idx, val in enumerate(self._values):
            is_active = val == self._selected
            prefix = "✓ " if is_active else "   "
            btn = ctk.CTkButton(
                self._list_frame,
                text=f"{prefix}{self._truncate(val, 36)}",
                anchor="w",
                height=30,
                corner_radius=6,
                fg_color=BRAND_BLUE if is_active else "transparent",
                hover_color=BRAND_BLUE_HOVER if is_active else BRAND_GREEN_SOFT,
                text_color="#FFFFFF" if is_active else TEXT_DARK,
                font=ctk.CTkFont(size=12, weight="bold" if is_active else "normal"),
                command=lambda v=val: self._choose(v),
            )
            btn.grid(row=row_idx, column=0, sticky="ew", padx=4, pady=2)

    def _choose(self, value: str) -> None:
        changed = value != self._selected
        self._selected = value
        self.collapse()
        if changed and self._command is not None:
            self._command(value)


class AutoCropStudioApp(ctk.CTk):
    """Cửa sổ chính của phần mềm Chụp ảnh & Quay video - Phòng khám Đa khoa Trung Cang."""

    def __init__(self) -> None:
        super().__init__()

        self.title(f"{CLINIC_NAME} — Auto-Crop Capture Studio")
        self.geometry("1260x810")
        self.minsize(1000, 700)
        self.configure(fg_color=APP_BG)

        self._closing: bool = False
        self._logo_ctk_image: Optional[ctk.CTkImage] = None
        self._icon_photo: Optional[ImageTk.PhotoImage] = None
        self._setup_window_icon()

        self._settings = self._load_settings()

        default_dir = Path.home() / "Videos" / "TrungCang_Capture"
        self.output_dir = str(self._settings.get("output_dir") or default_dir)
        Path(self.output_dir).mkdir(parents=True, exist_ok=True)

        self._crop_trim: int = int(self._settings.get("crop_trim", 6))
        self._enhance_alpha: float = float(self._settings.get("enhance_alpha", 1.08))
        self._enhance_beta: float = float(self._settings.get("enhance_beta", 8.0))

        raw_hotkey = str(self._settings.get("snapshot_hotkey") or "<F2>")
        # Tự động gỡ tiền tố Alt- nếu file settings.json cũ từng bị dính do NumLock trên Windows
        self._snapshot_hotkey: str = raw_hotkey.replace("Alt-", "").replace("Option-", "")
        if not self._snapshot_hotkey.startswith("<") or not self._snapshot_hotkey.endswith(">"):
            self._snapshot_hotkey = "<F2>"
        self._bound_hotkey: Optional[str] = None
        self._capturing_hotkey: bool = False
        self._capture_bind_id: Optional[str] = None

        # Đồng bộ hóa luồng camera & chuyển đổi camera bất đồng bộ
        self._camera_session_id: int = 0
        self._camera_switch_lock = threading.Lock()
        self._camera_thread: Optional[threading.Thread] = None
        self._camera_stop_event = threading.Event()
        self._cap: Optional[cv2.VideoCapture] = None

        # Bộ đệm khung hình gốc & khung hình preview đã resize sẵn ở luồng nền
        self._frame_lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_preview_rgb: Optional[np.ndarray] = None
        self._preview_dirty: bool = False
        self._preview_box_size: Tuple[int, int] = (840, 580)
        self._preview_photo: Optional[ImageTk.PhotoImage] = None
        self._current_fps: float = 30.0

        # Danh sách thiết bị
        self._camera_devices: List[CameraDevice] = []
        self._camera_label_to_index: Dict[str, int] = {}
        self._audio_devices: List[AudioDevice] = []
        self._selected_camera_idx: Optional[int] = None

        # Trạng thái quay video, hậu kỳ & bộ đếm ảnh chụp
        self._recorder: Optional[AVRecorder] = None
        self._is_processing: bool = False
        self._rec_snapshot_count: int = 0
        self._snapshot_seq_lock = threading.Lock()
        self._snapshot_last_seq: Dict[Tuple[str, str], int] = {}

        self._preview_after_id: Optional[str] = None
        self._toast_clear_after_id: Optional[str] = None
        self._flash_after_id: Optional[str] = None

        self._build_ui()
        self._apply_snapshot_hotkey(self._snapshot_hotkey)
        self._refresh_devices_async()

        self._preview_after_id = self.after(45, self._update_preview_loop)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_window_icon(self) -> None:
        """Đặt biểu tượng cửa sổ bằng icon ứng dụng (app_icon.ico / app_icon.png)."""
        try:
            ico_path = resource_path("assets/app_icon.ico")
            png_path = resource_path("assets/app_icon.png")
            if sys.platform.startswith("win") and ico_path.is_file():
                self.iconbitmap(str(ico_path))
            elif png_path.is_file():
                icon_img = Image.open(png_path).convert("RGBA").resize((64, 64), Image.LANCZOS)
                self._icon_photo = ImageTk.PhotoImage(icon_img)
                self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # LƯU / NẠP CẤU HÌNH (SETTINGS)
    # ------------------------------------------------------------------
    def _load_settings(self) -> Dict[str, Any]:
        if SETTINGS_FILE.is_file():
            try:
                return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_settings(self) -> None:
        data = {
            "output_dir": self.output_dir,
            "snapshot_hotkey": self._snapshot_hotkey,
            "auto_crop": bool(self.autocrop_var.get()),
            "black_threshold": int(round(self.threshold_slider.get())),
            "crop_trim": self._crop_trim,
            "enhance_enabled": bool(self.enhance_var.get()),
            "enhance_alpha": self._enhance_alpha,
            "enhance_beta": self._enhance_beta,
            "img_format": self.img_format_var.get(),
        }
        try:
            SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # XÂY DỰNG GIAO DIỆN THƯƠNG HIỆU TRUNG CANG (XANH DƯƠNG & XANH LÁ)
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=0)  # Header thương hiệu
        self.grid_rowconfigure(1, weight=1)  # Live Preview + Bảng điều khiển
        self.grid_rowconfigure(2, weight=0)  # Thanh trạng thái & thông tin liên hệ

        # === HÀNG 0: THANH TIÊU ĐỀ THƯƠNG HIỆU & LOGO TRUNG CANG ===
        header_wrapper = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        header_wrapper.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(12, 8))
        header_wrapper.grid_columnconfigure(1, weight=1)

        # Logo Trung Cang bên trái
        logo_path = resource_path("assets/logo.png")
        if logo_path.is_file():
            try:
                pil_logo = Image.open(logo_path).convert("RGBA")
                self._logo_ctk_image = ctk.CTkImage(
                    light_image=pil_logo, dark_image=pil_logo, size=(58, 58)
                )
                logo_lbl = ctk.CTkLabel(header_wrapper, image=self._logo_ctk_image, text="")
                logo_lbl.grid(row=0, column=0, padx=(14, 12), pady=(8, 6))
            except Exception:
                pass

        # Tên phòng khám & tên hệ thống
        brand_text_frame = ctk.CTkFrame(header_wrapper, fg_color="transparent")
        brand_text_frame.grid(row=0, column=1, sticky="w", pady=(8, 6))

        ctk.CTkLabel(
            brand_text_frame,
            text="PHÒNG KHÁM ĐA KHOA TRUNG CANG",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            brand_text_frame,
            text="  Hệ thống Chụp ảnh & Quay video • Tự động cắt viền đen  ",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#FFFFFF",
            fg_color=BRAND_GREEN,
            corner_radius=6,
            height=22,
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

        # Khối thông tin hỗ trợ kỹ thuật bên phải
        it_card = ctk.CTkFrame(
            header_wrapper,
            corner_radius=10,
            fg_color=BRAND_BLUE_SOFT,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        it_card.grid(row=0, column=2, sticky="e", padx=14, pady=(8, 6))

        ctk.CTkLabel(
            it_card,
            text="Hỗ trợ kỹ thuật",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="e", padx=12, pady=(5, 0))

        ctk.CTkLabel(
            it_card,
            text="Mr. Sơn: 0973 003 173  -  Mr. Thành: 0907 87 2255",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_GREEN_DARK,
        ).grid(row=1, column=0, sticky="e", padx=12, pady=(1, 6))

        # Đường kẻ điểm nhấn xanh lá phía dưới header
        accent_bar = ctk.CTkFrame(header_wrapper, height=3, fg_color=BRAND_GREEN, corner_radius=2)
        accent_bar.grid(row=1, column=0, columnspan=3, sticky="ew", padx=10, pady=(0, 4))

        # === HÀNG 1 - TRÁI: KHUNG LIVE PREVIEW ===
        self.preview_container = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color="#141C3A",
            border_width=2,
            border_color=BRAND_BLUE,
        )
        self.preview_container.grid(row=1, column=0, sticky="nsew", padx=(14, 8), pady=(0, 8))
        self.preview_container.grid_rowconfigure(1, weight=1)
        self.preview_container.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(self.preview_container, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        top_bar.grid_columnconfigure(1, weight=1)

        self.live_badge = ctk.CTkLabel(
            top_bar,
            text="● LIVE PREVIEW",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=BRAND_GREEN,
        )
        self.live_badge.grid(row=0, column=0, sticky="w")

        self.snapshot_toast_label = ctk.CTkLabel(
            top_bar,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#B7F37C",
        )
        self.snapshot_toast_label.grid(row=0, column=1, padx=12)

        self.stream_info_label = ctk.CTkLabel(
            top_bar,
            text="Chưa kết nối camera",
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
        )
        self.stream_info_label.grid(row=0, column=2, sticky="e")

        self.preview_host = ctk.CTkFrame(self.preview_container, fg_color="#090E1E", corner_radius=10)
        self.preview_host.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self.preview_host.grid_rowconfigure(0, weight=1)
        self.preview_host.grid_columnconfigure(0, weight=1)
        self.preview_host.bind("<Configure>", self._on_preview_resize)

        self.preview_label = tk.Label(
            self.preview_host,
            text="Đang dò tìm thiết bị Camera / Capture Card...",
            fg="#CBD5E1",
            bg="#090E1E",
            font=("Helvetica", 14),
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        # === HÀNG 1 - PHẢI: BẢNG ĐIỀU KHIỂN ===
        self.sidebar = ctk.CTkFrame(
            self,
            width=344,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        self.sidebar.grid(row=1, column=1, sticky="nsew", padx=(6, 14), pady=(0, 8))
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        header_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header_row,
            text="Bảng Điều Khiển",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w")

        self.refresh_btn = ctk.CTkButton(
            header_row,
            text="↻ Quét lại",
            width=84,
            height=28,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BRAND_BLUE_SOFT,
            hover_color="#D9E5F8",
            text_color=BRAND_BLUE,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
            command=self._refresh_devices_async,
        )
        self.refresh_btn.grid(row=0, column=1, sticky="e")

        # 1. Nguồn Camera
        ctk.CTkLabel(
            self.sidebar,
            text="Camera / Capture Card",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(4, 3))

        self.camera_selector = InlineSelector(
            self.sidebar,
            values=["Đang quét..."],
            command=self._on_camera_selected,
            on_expand=lambda: self.mic_selector.collapse(),
        )
        self.camera_selector.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 8))

        # 2. Độ phân giải (1 chạm)
        ctk.CTkLabel(
            self.sidebar,
            text="Độ phân giải",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=3, column=0, sticky="w", padx=12, pady=(2, 3))

        self.resolution_var = ctk.StringVar(value="Auto")
        self.resolution_seg = ctk.CTkSegmentedButton(
            self.sidebar,
            values=list(RESOLUTION_PRESETS.keys()),
            variable=self.resolution_var,
            fg_color=BRAND_BLUE_SOFT,
            selected_color=BRAND_BLUE,
            selected_hover_color=BRAND_BLUE_HOVER,
            unselected_color=BRAND_BLUE_MID,
            unselected_hover_color=BRAND_BLUE_MID_HOVER,
            text_color="#FFFFFF",
            command=self._on_resolution_selected,
        )
        self.resolution_seg.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 8))

        # 3. Micro thu âm
        ctk.CTkLabel(
            self.sidebar,
            text="Micro thu âm",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=5, column=0, sticky="w", padx=12, pady=(2, 3))

        self.mic_selector = InlineSelector(
            self.sidebar,
            values=["Đang quét..."],
            command=self._on_mic_selected,
            on_expand=lambda: self.camera_selector.collapse(),
        )
        self.mic_selector.grid(row=6, column=0, sticky="ew", padx=12, pady=(0, 10))

        # 4. Cài đặt Tự động cắt viền đen (Tông xanh lá nhẹ)
        crop_frame = ctk.CTkFrame(
            self.sidebar,
            corner_radius=10,
            fg_color=BRAND_GREEN_SOFT,
            border_width=1,
            border_color=BRAND_GREEN_BORDER,
        )
        crop_frame.grid(row=7, column=0, sticky="ew", padx=12, pady=(0, 10))
        crop_frame.grid_columnconfigure(0, weight=1)

        init_autocrop = bool(self._settings.get("auto_crop", True))
        init_threshold = max(5, min(50, int(self._settings.get("black_threshold", 12))))

        self.autocrop_var = ctk.BooleanVar(value=init_autocrop)
        self.autocrop_switch = ctk.CTkSwitch(
            crop_frame,
            text="Tự động cắt viền đen",
            variable=self.autocrop_var,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_GREEN_DARK,
            progress_color=BRAND_GREEN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._save_settings,
        )
        self.autocrop_switch.grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self.threshold_label = ctk.CTkLabel(
            crop_frame,
            text=f"Ngưỡng đen (Threshold): {init_threshold}",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_DARK,
        )
        self.threshold_label.grid(row=1, column=0, sticky="w", padx=10, pady=(0, 2))

        self.threshold_slider = ctk.CTkSlider(
            crop_frame,
            from_=5,
            to=50,
            number_of_steps=45,
            fg_color="#D7E6CA",
            progress_color=BRAND_GREEN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._on_threshold_changed,
        )
        self.threshold_slider.set(init_threshold)
        self.threshold_slider.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 6))

        init_enhance = bool(self._settings.get("enhance_enabled", True))
        self.enhance_var = ctk.BooleanVar(value=init_enhance)
        self.enhance_switch = ctk.CTkSwitch(
            crop_frame,
            text=f"Tăng sáng & Tăng nét (α={self._enhance_alpha:g}, β=+{self._enhance_beta:g})",
            variable=self.enhance_var,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
            progress_color=BRAND_GREEN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._save_settings,
        )
        self.enhance_switch.grid(row=3, column=0, sticky="w", padx=10, pady=(0, 8))

        # 5. Phím tắt chụp ảnh (Tông xanh dương nhẹ)
        hotkey_frame = ctk.CTkFrame(
            self.sidebar,
            corner_radius=10,
            fg_color=BRAND_BLUE_SOFT,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        hotkey_frame.grid(row=8, column=0, sticky="ew", padx=12, pady=(0, 10))
        hotkey_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            hotkey_frame,
            text="Phím tắt chụp (dùng cả khi đang quay)",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        hotkey_row = ctk.CTkFrame(hotkey_frame, fg_color="transparent")
        hotkey_row.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))
        hotkey_row.grid_columnconfigure(0, weight=1)

        self.hotkey_badge = ctk.CTkLabel(
            hotkey_row,
            text=format_hotkey_display(self._snapshot_hotkey),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
            fg_color=CARD_BG,
            corner_radius=6,
            height=30,
        )
        self.hotkey_badge.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.hotkey_btn = ctk.CTkButton(
            hotkey_row,
            text="⌨ Đổi phím",
            width=96,
            height=30,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
            text_color="#FFFFFF",
            command=self._start_hotkey_capture,
        )
        self.hotkey_btn.grid(row=0, column=1)

        # Định dạng ảnh & Thư mục lưu
        fmt_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        fmt_row.grid(row=9, column=0, sticky="ew", padx=12, pady=(0, 8))
        fmt_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            fmt_row,
            text="Định dạng ảnh:",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))

        init_fmt = str(self._settings.get("img_format") or "JPG").upper()
        if init_fmt not in ("JPG", "PNG"):
            init_fmt = "JPG"
        self.img_format_var = ctk.StringVar(value=init_fmt)
        self.img_format_seg = ctk.CTkSegmentedButton(
            fmt_row,
            values=["JPG", "PNG"],
            variable=self.img_format_var,
            fg_color=BRAND_BLUE_SOFT,
            selected_color=BRAND_BLUE,
            selected_hover_color=BRAND_BLUE_HOVER,
            unselected_color=BRAND_BLUE_MID,
            unselected_hover_color=BRAND_BLUE_MID_HOVER,
            text_color="#FFFFFF",
            command=lambda _v: self._save_settings(),
        )
        self.img_format_seg.grid(row=0, column=1, sticky="ew")

        dir_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        dir_row.grid(row=10, column=0, sticky="ew", padx=12, pady=(0, 12))
        dir_row.grid_columnconfigure(0, weight=1)

        self.dir_label = ctk.CTkLabel(
            dir_row,
            text=self._short_path(self.output_dir),
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.dir_label.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.choose_dir_btn = ctk.CTkButton(
            dir_row,
            text="📁 Thư mục",
            width=96,
            height=30,
            font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=BRAND_BLUE_SOFT,
            hover_color="#D9E5F8",
            text_color=BRAND_BLUE,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
            command=self._choose_output_dir,
        )
        self.choose_dir_btn.grid(row=0, column=1)

        # 6. Nút Chụp ảnh (Xanh lá Trung Cang) & Nút Quay video (Xanh dương Trung Cang -> Đỏ khi đang quay)
        self.snapshot_btn = ctk.CTkButton(
            self.sidebar,
            text=f"📷 Chụp ảnh [{format_hotkey_display(self._snapshot_hotkey)}]",
            height=44,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=BRAND_GREEN_BTN,
            hover_color=BRAND_GREEN_HOVER,
            text_color="#FFFFFF",
            command=self._take_snapshot,
        )
        self.snapshot_btn.grid(row=11, column=0, sticky="ew", padx=12, pady=(0, 8))

        self.record_btn = ctk.CTkButton(
            self.sidebar,
            text="⏺ Bắt đầu quay (Record)",
            height=46,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
            text_color="#FFFFFF",
            command=self._toggle_recording,
        )
        self.record_btn.grid(row=12, column=0, sticky="ew", padx=12, pady=(0, 10))

        if not check_ffmpeg_available():
            ctk.CTkLabel(
                self.sidebar,
                text="⚠ Thiếu FFmpeg (chạy `pip install imageio-ffmpeg`).",
                font=ctk.CTkFont(size=11),
                text_color="#D97706",
                wraplength=300,
                justify="left",
            ).grid(row=13, column=0, sticky="ew", padx=12, pady=(0, 8))

        # === HÀNG 2: THANH TRẠNG THÁI + THÔNG TIN ĐƠN VỊ ===
        status_bar = ctk.CTkFrame(self, height=36, corner_radius=8, fg_color=BRAND_BLUE)
        status_bar.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 12))
        status_bar.grid_columnconfigure(0, weight=1)

        self.status_label = ctk.CTkLabel(
            status_bar,
            text="Sẵn sàng",
            font=ctk.CTkFont(size=12),
            text_color="#FFFFFF",
            anchor="w",
        )
        self.status_label.grid(row=0, column=0, sticky="ew", padx=(14, 10), pady=6)

        ctk.CTkLabel(
            status_bar,
            text=f"{CLINIC_NAME}  •  {IT_CONTACT}",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#C6F39B",
            anchor="e",
        ).grid(row=0, column=1, sticky="e", padx=(10, 14), pady=6)

    @staticmethod
    def _short_path(path: str, max_len: int = 32) -> str:
        if len(path) <= max_len:
            return path
        return "…" + path[-(max_len - 1) :]

    def _on_preview_resize(self, event: Any) -> None:
        w = max(320, int(getattr(event, "width", 840)) - 12)
        h = max(240, int(getattr(event, "height", 580)) - 12)
        self._preview_box_size = (w, h)

    # ------------------------------------------------------------------
    # CẤU HÌNH PHÍM TẮT CHỤP ẢNH
    # ------------------------------------------------------------------
    def _apply_snapshot_hotkey(self, tk_sequence: str) -> None:
        if self._bound_hotkey:
            try:
                self.unbind_all(self._bound_hotkey)
            except Exception:
                pass
            self._bound_hotkey = None

        self._snapshot_hotkey = tk_sequence
        try:
            self.bind_all(tk_sequence, self._on_snapshot_hotkey_pressed)
            self._bound_hotkey = tk_sequence
        except Exception:
            self._snapshot_hotkey = "<F2>"
            self.bind_all("<F2>", self._on_snapshot_hotkey_pressed)
            self._bound_hotkey = "<F2>"

        pretty = format_hotkey_display(self._snapshot_hotkey)
        self.hotkey_badge.configure(text=pretty)
        self.snapshot_btn.configure(text=f"📷 Chụp ảnh [{pretty}]")

    def _on_snapshot_hotkey_pressed(self, _event: Any = None) -> str:
        if self._capturing_hotkey or self._closing:
            return "break"
        self._take_snapshot()
        return "break"

    def _start_hotkey_capture(self) -> None:
        if self._capturing_hotkey:
            self._cancel_hotkey_capture()
            return

        self._capturing_hotkey = True
        self.hotkey_btn.configure(text="Nhấn phím...", fg_color="#D97706", hover_color="#B45309")
        self.hotkey_badge.configure(text="Esc để hủy")
        self._set_status("Nhấn phím bất kỳ để đặt làm phím tắt chụp ảnh (Esc để hủy).")
        self.focus_force()
        self._capture_bind_id = self.bind_all("<KeyPress>", self._on_capture_key_event)

    def _cancel_hotkey_capture(self) -> None:
        self._capturing_hotkey = False
        if self._capture_bind_id is not None:
            try:
                self.unbind_all("<KeyPress>")
            except Exception:
                pass
            self._capture_bind_id = None

        self.hotkey_btn.configure(text="⌨ Đổi phím", fg_color=BRAND_BLUE, hover_color=BRAND_BLUE_HOVER)
        self.hotkey_badge.configure(text=format_hotkey_display(self._snapshot_hotkey))

    def _on_capture_key_event(self, event: Any) -> str:
        if not self._capturing_hotkey:
            return "break"

        if getattr(event, "keysym", "") == "Escape":
            self._cancel_hotkey_capture()
            self._set_status("Đã hủy đổi phím tắt.")
            return "break"

        seq = event_to_tk_sequence(event)
        if not seq:
            return "break"

        self._cancel_hotkey_capture()
        self._apply_snapshot_hotkey(seq)
        self._save_settings()
        self._set_status(f"Đã lưu phím tắt chụp ảnh mới: {format_hotkey_display(seq)}")
        return "break"

    # ------------------------------------------------------------------
    # QUẢN LÝ THIẾT BỊ & LUỒNG CAMERA (HOÀN TOÀN BẤT ĐỒNG BỘ)
    # ------------------------------------------------------------------
    def _set_status(self, message: str) -> None:
        if self._closing:
            return
        try:
            self.after(0, lambda m=message: None if self._closing else self.status_label.configure(text=m))
        except Exception:
            pass

    def _show_snapshot_feedback(self, message: str) -> None:
        if self._closing:
            return

        def _apply() -> None:
            if self._closing:
                return
            self.preview_container.configure(border_color=BRAND_GREEN)
            if self._flash_after_id is not None:
                self.after_cancel(self._flash_after_id)
            self._flash_after_id = self.after(
                180, lambda: None if self._closing else self.preview_container.configure(border_color=BRAND_BLUE)
            )

            self.snapshot_toast_label.configure(text=message)
            if self._toast_clear_after_id is not None:
                self.after_cancel(self._toast_clear_after_id)
            self._toast_clear_after_id = self.after(
                3000, lambda: None if self._closing else self.snapshot_toast_label.configure(text="")
            )

        self.after(0, _apply)

    def _on_threshold_changed(self, value: float) -> None:
        self.threshold_label.configure(text=f"Ngưỡng đen (Threshold): {int(round(value))}")
        self._save_settings()

    def _refresh_devices_async(self) -> None:
        if self._recorder is not None or self._is_processing:
            return
        self._set_status("Đang quét thiết bị Camera và Micro...")
        self.refresh_btn.configure(state="disabled")
        self.camera_selector.collapse()
        self.mic_selector.collapse()

        self._camera_session_id += 1
        session_id = self._camera_session_id
        self._camera_stop_event.set()

        def worker() -> None:
            with self._camera_switch_lock:
                self._stop_camera_stream_blocking()
                cams = list_cameras(max_indices=6)
                mics = list_microphones()
            if not self._closing and session_id == self._camera_session_id:
                self.after(0, lambda: self._apply_device_lists(cams, mics))

        threading.Thread(target=worker, name="DeviceScanThread", daemon=True).start()

    def _apply_device_lists(self, cams: List[CameraDevice], mics: List[AudioDevice]) -> None:
        if self._closing:
            return

        self._camera_devices = cams
        self._camera_label_to_index = {c.label: c.index for c in cams}
        self._audio_devices = mics
        self.refresh_btn.configure(state="normal")

        mic_names = [m.name for m in mics]
        self.mic_selector.set_values(mic_names)

        if cams:
            cam_labels = [c.label for c in cams]
            self.camera_selector.set_values(cam_labels)
            self._start_camera_stream_async(cams[0].index)
            self._set_status(
                f"Đã tìm thấy {len(cams)} camera và {max(0, len(mics) - 1)} micro. Sẵn sàng!"
            )
        else:
            self.camera_selector.set_values(["Không tìm thấy camera"])
            self.preview_label.configure(
                image="",
                text="Không tìm thấy Camera Laptop hoặc Capture Card.\n"
                     "Trên macOS: kiểm tra System Settings → Privacy & Security → Camera.",
            )
            self.stream_info_label.configure(text="Không có tín hiệu")
            self._set_status("Không tìm thấy camera nào. Hãy kiểm tra quyền Camera rồi bấm Quét lại.")

    def _on_camera_selected(self, choice: str) -> None:
        self.mic_selector.collapse()
        idx = self._camera_label_to_index.get(choice)
        if idx is None:
            return
        self._start_camera_stream_async(idx)

    def _on_mic_selected(self, choice: str) -> None:
        self.camera_selector.collapse()
        self._set_status(f"Đã chọn micro: {choice}")

    def _on_resolution_selected(self, choice: str) -> None:
        self.camera_selector.collapse()
        self.mic_selector.collapse()
        if self._selected_camera_idx is not None and self._recorder is None:
            self._set_status(f"Đang chuyển độ phân giải sang {choice}...")
            self._start_camera_stream_async(self._selected_camera_idx)

    def _start_camera_stream_async(self, camera_index: int) -> None:
        if self._recorder is not None:
            messagebox.showwarning("Đang quay video", "Vui lòng dừng quay trước khi đổi camera hoặc độ phân giải.")
            return

        self._selected_camera_idx = camera_index
        self._camera_session_id += 1
        session_id = self._camera_session_id
        preset = RESOLUTION_PRESETS.get(self.resolution_var.get())

        self._camera_stop_event.set()
        self.preview_label.configure(image="", text=f"Đang kết nối Camera [{camera_index}]...")

        def switcher() -> None:
            with self._camera_switch_lock:
                if self._closing or session_id != self._camera_session_id:
                    return
                self._stop_camera_stream_blocking()
                if self._closing or session_id != self._camera_session_id:
                    return

                self._camera_stop_event.clear()
                t = threading.Thread(
                    target=self._camera_capture_loop,
                    args=(camera_index, preset, session_id),
                    name=f"CameraThread-{session_id}",
                    daemon=True,
                )
                self._camera_thread = t
                t.start()

        threading.Thread(target=switcher, name="CameraSwitchThread", daemon=True).start()

    def _stop_camera_stream_blocking(self) -> None:
        self._camera_stop_event.set()
        t = self._camera_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)
        self._camera_thread = None

        with self._frame_lock:
            self._latest_frame = None
            self._latest_preview_rgb = None
            self._preview_dirty = False

    def _camera_capture_loop(
        self,
        camera_index: int,
        resolution: Optional[Tuple[int, int]],
        session_id: int,
    ) -> None:
        cap = open_camera_capture(camera_index)
        if not cap.isOpened():
            self._set_status(
                f"Không thể mở Camera [{camera_index}]. Kiểm tra quyền truy cập Camera."
            )
            return

        if resolution is not None:
            req_w, req_h = resolution
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, req_w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, req_h)

        cap.set(cv2.CAP_PROP_FPS, 30)
        self._cap = cap

        fps_timer = time.perf_counter()
        fps_counter = 0

        try:
            while not self._closing and not self._camera_stop_event.is_set() and session_id == self._camera_session_id:
                ret, frame = cap.read()
                if not ret or frame is None:
                    time.sleep(0.015)
                    continue

                recorder = self._recorder
                if recorder is not None and recorder.is_recording:
                    recorder.push_frame(frame)

                box_w, box_h = self._preview_box_size
                orig_h, orig_w = frame.shape[:2]
                scale = min(box_w / orig_w, box_h / orig_h)
                disp_w = max(1, int(orig_w * scale))
                disp_h = max(1, int(orig_h * scale))
                small_bgr = cv2.resize(frame, (disp_w, disp_h), interpolation=cv2.INTER_AREA)
                small_rgb = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2RGB)

                with self._frame_lock:
                    self._latest_frame = frame
                    self._latest_preview_rgb = small_rgb
                    self._preview_dirty = True

                fps_counter += 1
                now = time.perf_counter()
                if now - fps_timer >= 1.0:
                    measured_fps = fps_counter / (now - fps_timer)
                    self._current_fps = measured_fps
                    info_text = f"Cam {camera_index}  |  {orig_w}x{orig_h}  |  {measured_fps:.1f} FPS"
                    if not self._closing:
                        self.after(
                            0,
                            lambda t=info_text: None if self._closing else self.stream_info_label.configure(text=t),
                        )
                    fps_timer = now
                    fps_counter = 0
        finally:
            try:
                cap.release()
            except Exception:
                pass
            if self._cap is cap:
                self._cap = None

    # ------------------------------------------------------------------
    # CẬP NHẬT LIVE PREVIEW TRÊN GIAO DIỆN
    # ------------------------------------------------------------------
    def _update_preview_loop(self) -> None:
        if self._closing:
            return

        small_rgb: Optional[np.ndarray] = None
        with self._frame_lock:
            if self._preview_dirty and self._latest_preview_rgb is not None:
                small_rgb = self._latest_preview_rgb
                self._preview_dirty = False

        if small_rgb is not None:
            photo = ImageTk.PhotoImage(image=Image.fromarray(small_rgb))
            self._preview_photo = photo
            self.preview_label.configure(image=photo, text="")

        if self._recorder is not None and self._recorder.is_recording:
            sec = int(self._recorder.elapsed_seconds)
            hh, rem = divmod(sec, 3600)
            mm, ss = divmod(rem, 60)
            snap_suffix = f"  |  📸 {self._rec_snapshot_count} ảnh" if self._rec_snapshot_count > 0 else ""
            self.live_badge.configure(
                text=f"● ĐANG QUAY  {hh:02d}:{mm:02d}:{ss:02d}{snap_suffix}",
                text_color="#F87171",
            )
        elif self._is_processing:
            self.live_badge.configure(text="⏳ ĐANG XỬ LÝ HẬU KỲ...", text_color="#FBBF24")
        else:
            self.live_badge.configure(text="● LIVE PREVIEW", text_color=BRAND_GREEN)

        self._preview_after_id = self.after(45, self._update_preview_loop)

    # ------------------------------------------------------------------
    # CHỌN THƯ MỤC, CHỤP ẢNH (CẢ KHI ĐANG QUAY) & QUAY VIDEO
    # ------------------------------------------------------------------
    def _choose_output_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.output_dir, title="Chọn thư mục lưu file")
        if chosen:
            self.output_dir = chosen
            self.dir_label.configure(text=self._short_path(self.output_dir))
            self._save_settings()
            self._set_status(f"Thư mục lưu mới: {self.output_dir}")

    def _get_selected_audio_device(self) -> Optional[AudioDevice]:
        selected_name = self.mic_selector.get()
        for dev in self._audio_devices:
            if dev.name == selected_name:
                return dev
        return None

    def _next_snapshot_path(self, ext: str) -> str:
        """
        Tạo tên file ảnh chụp theo định dạng: snapshot_<YYYYMMDD>_<STT tăng dần>.<ext>
        Ví dụ: snapshot_20261129_001.png, snapshot_20261129_002.png...
        An toàn đa luồng (không bao giờ trùng tên ngay cả khi bấm chụp liên tiếp).
        """
        date_str = datetime.now().strftime("%Y%m%d")
        key = (self.output_dir, date_str)
        pattern = re.compile(rf"^snapshot_{date_str}_(\d+)\.[^.]+$", re.IGNORECASE)

        with self._snapshot_seq_lock:
            Path(self.output_dir).mkdir(parents=True, exist_ok=True)
            max_seq = self._snapshot_last_seq.get(key, 0)
            try:
                for name in os.listdir(self.output_dir):
                    match = pattern.match(name)
                    if match:
                        seq = int(match.group(1))
                        if seq > max_seq:
                            max_seq = seq
            except OSError:
                pass

            next_seq = max_seq + 1
            self._snapshot_last_seq[key] = next_seq

        return os.path.join(self.output_dir, f"snapshot_{date_str}_{next_seq:03d}.{ext}")

    def _take_snapshot(self) -> None:
        with self._frame_lock:
            if self._latest_frame is None:
                messagebox.showwarning("Chưa có hình ảnh", "Chưa có khung hình nào từ camera để chụp.")
                return
            frame_copy = self._latest_frame.copy()

        is_currently_recording = self._recorder is not None and self._recorder.is_recording
        if is_currently_recording:
            self._rec_snapshot_count += 1

        auto_crop_enabled = self.autocrop_var.get()
        enhance_enabled = self.enhance_var.get()
        threshold = int(round(self.threshold_slider.get()))
        ext = self.img_format_var.get().lower()
        out_path = self._next_snapshot_path(ext)

        def worker() -> None:
            try:
                Path(self.output_dir).mkdir(parents=True, exist_ok=True)
                notes: List[str] = []

                # 1. Cắt viền đen TRƯỚC khi tăng sáng theo thuật toán Contour lớn nhất + Trim
                if auto_crop_enabled:
                    result_img, box = auto_crop_image(
                        frame_copy,
                        threshold=threshold,
                        trim=self._crop_trim,
                    )
                    if box.is_cropped:
                        notes.append(f"cắt {box.orig_width}x{box.orig_height}→{box.width}x{box.height}")
                    else:
                        notes.append("không viền đen")
                else:
                    result_img = frame_copy

                # 2. Tăng sáng/tương phản & tăng độ nét
                if enhance_enabled:
                    result_img = enhance_image_frame(
                        result_img,
                        alpha=self._enhance_alpha,
                        beta=self._enhance_beta,
                        sharpen=True,
                    )
                    notes.append("đã tăng nét/sáng")

                crop_note = ", ".join(notes) if notes else "nguyên bản"

                encode_ext = ".jpg" if ext == "jpg" else ".png"
                params = [cv2.IMWRITE_JPEG_QUALITY, 100] if ext == "jpg" else []
                ok, buf = cv2.imencode(encode_ext, result_img, params)
                if not ok:
                    raise RuntimeError("Không thể nén dữ liệu ảnh.")
                buf.tofile(out_path)

                fname = os.path.basename(out_path)
                self._show_snapshot_feedback(f"📸 Đã chụp: {fname} ({crop_note})")
                if is_currently_recording:
                    self._set_status(f"Đang quay video • Đã chụp ảnh: {fname} ({crop_note})")
                else:
                    self._set_status(f"Đã lưu ảnh: {fname} ({crop_note})")
            except Exception as exc:
                self._set_status(f"Lỗi chụp ảnh: {exc}")
                if not self._closing:
                    self.after(0, lambda e=exc: messagebox.showerror("Lỗi chụp ảnh", str(e)))

        threading.Thread(target=worker, name="SnapshotWorkerThread", daemon=True).start()

    def _toggle_recording(self) -> None:
        if self._is_processing:
            return
        if self._recorder is None:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self) -> None:
        with self._frame_lock:
            if self._latest_frame is None:
                messagebox.showwarning("Chưa có tín hiệu", "Chưa có luồng video từ camera để quay.")
                return
            h, w = self._latest_frame.shape[:2]

        if not check_ffmpeg_available():
            messagebox.showerror(
                "Thiếu FFmpeg",
                "Không tìm thấy FFmpeg để xuất video MP4.\n"
                "Hãy chạy `pip install imageio-ffmpeg` trong .venv hoặc cài FFmpeg.",
            )
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(self.output_dir, f"video_{timestamp}.mp4")
        target_fps = 30.0 if self._current_fps < 12.0 else round(min(max(self._current_fps, 15.0), 60.0))

        recorder = AVRecorder(
            output_path=out_path,
            frame_size=(w, h),
            target_fps=target_fps,
            audio_device=self._get_selected_audio_device(),
            auto_crop=self.autocrop_var.get(),
            black_threshold=int(round(self.threshold_slider.get())),
            crop_trim=self._crop_trim,
            enhance=self.enhance_var.get(),
            enhance_alpha=self._enhance_alpha,
            enhance_beta=self._enhance_beta,
        )

        try:
            recorder.start()
        except Exception as exc:
            messagebox.showerror("Không thể bắt đầu quay", str(exc))
            return

        self._recorder = recorder
        self._rec_snapshot_count = 0
        self._set_controls_locked(recording=True)
        self.record_btn.configure(
            text="⏹ Dừng quay (Stop)",
            fg_color="#DC2626",
            hover_color="#B91C1C",
        )
        hotkey_text = format_hotkey_display(self._snapshot_hotkey)
        self._set_status(
            f"Đang quay video ({w}x{h} @ {target_fps:.0f} FPS) — Nhấn [{hotkey_text}] hoặc nút Chụp ảnh để chụp ngay!"
        )

    def _stop_recording(self) -> None:
        recorder = self._recorder
        if recorder is None:
            return

        self._recorder = None
        self._is_processing = True
        self.record_btn.configure(
            text="⏳ Đang xuất video...",
            state="disabled",
            fg_color="#64748B",
        )

        def finalize_worker() -> None:
            try:
                result: RecordingResult = recorder.stop_and_finalize(
                    progress_callback=self._set_status,
                )
                if not self._closing:
                    self.after(0, lambda r=result: self._on_recording_finished(r))
            except Exception as exc:
                if not self._closing:
                    self.after(0, lambda e=exc: self._on_recording_failed(e))

        threading.Thread(target=finalize_worker, name="FFmpegPostProcessThread", daemon=True).start()

    def _on_recording_finished(self, result: RecordingResult) -> None:
        self._is_processing = False
        self._set_controls_locked(recording=False)
        self.record_btn.configure(
            text="⏺ Bắt đầu quay (Record)",
            state="normal",
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
        )

        if result.crop_box is not None and result.crop_box.is_cropped:
            crop_info = (
                f"Đã cắt viền đen ({result.crop_box.orig_width}x{result.crop_box.orig_height} → "
                f"{result.crop_box.width}x{result.crop_box.height})"
            )
        elif self.autocrop_var.get():
            crop_info = "Không phát hiện viền đen thừa"
        else:
            crop_info = "Tắt cắt viền đen"

        audio_info = "Có âm thanh" if result.had_audio else "Không âm thanh"
        self._set_status(
            f"Xuất video thành công: {os.path.basename(result.output_path)} | "
            f"{result.duration_sec:.1f}s | {audio_info} | {crop_info}"
        )

    def _on_recording_failed(self, exc: Exception) -> None:
        self._is_processing = False
        self._set_controls_locked(recording=False)
        self.record_btn.configure(
            text="⏺ Bắt đầu quay (Record)",
            state="normal",
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
        )
        self._set_status(f"Lỗi xuất video: {exc}")
        messagebox.showerror("Lỗi xử lý hậu kỳ FFmpeg", str(exc))

    def _set_controls_locked(self, recording: bool) -> None:
        state = "disabled" if recording else "normal"
        self.camera_selector.set_state(state)
        self.mic_selector.set_state(state)
        self.resolution_seg.configure(state=state)
        self.refresh_btn.configure(state=state)
        self.choose_dir_btn.configure(state=state)
        self.snapshot_btn.configure(state="normal")

    # ------------------------------------------------------------------
    # ĐÓNG ỨNG DỤNG TỨC THÌ
    # ------------------------------------------------------------------
    def _on_close(self) -> None:
        if self._is_processing:
            messagebox.showinfo(
                "Đang xuất video",
                "FFmpeg đang xử lý hậu kỳ và lưu file MP4. Vui lòng chờ giây lát cho đến khi hoàn tất.",
            )
            return

        if self._recorder is not None:
            if not messagebox.askyesno(
                "Đang quay video",
                "Video đang được quay. Bạn có muốn dừng, xuất file MP4 rồi thoát ứng dụng không?",
            ):
                return
            try:
                self._recorder.stop_and_finalize()
            except Exception:
                pass
            self._recorder = None

        self._closing = True
        self._save_settings()

        for after_id in (self._preview_after_id, self._toast_clear_after_id, self._flash_after_id):
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except Exception:
                    pass

        self._camera_session_id += 1
        self._camera_stop_event.set()
        try:
            self.withdraw()
            self.update_idletasks()
        except Exception:
            pass

        t = self._camera_thread
        if t is not None and t.is_alive():
            t.join(timeout=0.35)

        try:
            self.quit()
            self.destroy()
        except Exception:
            pass

        os._exit(0)


if __name__ == "__main__":
    app = AutoCropStudioApp()
    app.mainloop()
