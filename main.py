"""
Phần mềm Chụp ảnh & Quay video Y khoa (Tự động cắt viền)
Đơn vị: Bệnh viện Đa khoa Kiên Giang
Thông tin liên hệ: Trần Sơn - Phòng CNTT - BVĐK Kiên Giang

Tính năng:
- Giao diện thương hiệu Xanh dương (#074EB3) & Hồng cánh sen (#FC058E) đồng bộ theo Logo BVĐK Kiên Giang
- Thanh điều chỉnh màu sắc thời gian thực (Độ sáng, Tương phản, Bão hòa, Tông Ấm/Lạnh)
- Mặc định chụp ảnh & quay video độ phân giải 720p (có thể đổi sang 480p, 1080p, Auto)
- Tự động cắt viền (Contour lớn nhất + Trim) & Tăng sáng/Tăng nét cho cả ảnh và video
- Chụp ảnh: nhá sáng trắng toàn bộ cửa sổ + phát âm báo bíp, chụp được cả lúc đang quay
- Quay video liên tục: tùy chỉnh thời lượng tách file 1, 2, 3 hoặc 5 phút/file và phát tiếng bíp nhắc mỗi 20 giây
"""

from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional, Tuple
import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk

import customtkinter as ctk
import cv2
import numpy as np
from PIL import Image, ImageTk

from autocrop import (
    ColorSettings,
    apply_color_adjustments,
    auto_crop_image,
    enhance_image_frame,
)
from recorder import (
    AVRecorder,
    AudioDevice,
    CameraDevice,
    RecordingResult,
    SegmentResult,
    check_ffmpeg_available,
    list_cameras,
    list_microphones,
    open_camera_capture,
)

# ----------------------------------------------------------------------
# BẢNG MÀU THƯƠNG HIỆU BỆNH VIỆN ĐA KHOA KIÊN GIANG (Đồng bộ chuẩn từ Logo)
# ----------------------------------------------------------------------
BRAND_BLUE = "#074EB3"
BRAND_BLUE_HOVER = "#053B8A"
BRAND_BLUE_MID = "#4371B8"
BRAND_BLUE_MID_HOVER = "#325EA4"
BRAND_BLUE_SOFT = "#EAF2FD"
BRAND_BLUE_BORDER = "#BCD4F5"

BRAND_PINK = "#FC058E"
BRAND_PINK_BTN = "#D8057B"
BRAND_PINK_HOVER = "#B40466"
BRAND_PINK_DARK = "#A8045F"
BRAND_PINK_SOFT = "#FDF0F7"
BRAND_PINK_BORDER = "#F6B8DA"

APP_BG = "#E8F0FA"
CARD_BG = "#FFFFFF"
TEXT_DARK = "#0F2140"
TEXT_MUTED = "#5A6B86"

CLINIC_NAME = "Bệnh viện Đa khoa Kiên Giang"
IT_CONTACT = "Trần Sơn - Phòng CNTT - BVĐK Kiên Giang"

# Độ phân giải mặc định cho chụp ảnh & quay video
DEFAULT_RESOLUTION = "720p"

# Tùy chọn thời lượng cắt mỗi phân đoạn video liên tục (1, 2, 3 và 5 phút)
VIDEO_DURATION_OPTIONS: Dict[str, int] = {
    "1 phút": 1,
    "2 phút": 2,
    "3 phút": 3,
    "5 phút": 5,
}
DEFAULT_VIDEO_MINUTES = 5

# Chu kỳ phát tiếng bíp nhắc khi đang quay video (giây)
RECORDING_BEEP_INTERVAL_SECONDS = 20.0

ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")


def get_settings_file() -> Path:
    """
    Đường dẫn file lưu cấu hình bền vững sau khi tắt/mở lại máy:
    - Trên Windows: lưu tại %LOCALAPPDATA%\\BVDK_KienGiang_Capture\\settings.json
      (luôn có quyền ghi ngay cả khi đặt .exe trong Program Files hoặc chạy không cần quyền Admin).
    - Trên macOS / Linux: lưu cạnh main.py (hoặc ~/.bvdk_kiengiang_capture khi đóng gói).
    """
    if sys.platform.startswith("win"):
        base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        if base:
            cfg_dir = Path(base) / "BVDK_KienGiang_Capture"
            cfg_dir.mkdir(parents=True, exist_ok=True)
            return cfg_dir / "settings.json"

    if getattr(sys, "frozen", False):
        cfg_dir = Path.home() / ".bvdk_kiengiang_capture"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        return cfg_dir / "settings.json"

    return Path(__file__).resolve().parent / "settings.json"


def resource_path(relative_path: str) -> Path:
    """Tìm tài nguyên (logo, icon) tương thích cả lúc chạy Python và khi đóng gói PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = base / relative_path
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / relative_path


SETTINGS_FILE = get_settings_file()

RESOLUTION_PRESETS: Dict[str, Optional[Tuple[int, int]]] = {
    "480p": (640, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "Auto": None,
}

MODIFIER_KEYSYMS = {
    "Shift_L", "Shift_R", "Control_L", "Control_R",
    "Alt_L", "Alt_R", "Meta_L", "Meta_R", "Super_L", "Super_R",
    "Caps_Lock", "Num_Lock",
}


def play_capture_success_sound(tk_root: Optional[tk.Misc] = None) -> None:
    """
    Phát âm thanh thông báo ("bíp bíp") khi chụp và lưu ảnh thành công trên luồng nền:
    - Ưu tiên phát file âm thanh `assets/capture_success.wav`.
    - Windows: dùng `winsound.PlaySound` với cờ `SND_FILENAME | SND_ASYNC | SND_NODEFAULT`
      (nếu thiếu file hoặc lỗi thiết bị âm thanh sẽ fallback sang 2 tiếng `winsound.Beep(1800, 90)`).
    - macOS: dùng `afplay` phát file âm thanh trong `assets/`.
    - Linux: dùng `paplay` hoặc `aplay` (nếu có), hoặc fallback chuông hệ thống.
    """
    def _play() -> None:
        wav_path = resource_path("assets/capture_success.wav")
        try:
            if sys.platform.startswith("win"):
                import winsound  # type: ignore

                if wav_path.is_file():
                    try:
                        winsound.PlaySound(
                            str(wav_path),
                            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                        )
                        return
                    except Exception:
                        pass

                try:
                    winsound.Beep(1800, 90)
                    time.sleep(0.07)
                    winsound.Beep(1800, 90)
                    return
                except Exception:
                    winsound.MessageBeep(winsound.MB_OK)
                    return
            elif sys.platform == "darwin":
                for candidate in (wav_path, Path("/System/Library/Sounds/Ping.aiff")):
                    if candidate.is_file():
                        subprocess.run(
                            ["afplay", str(candidate)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=3,
                        )
                        return
            else:
                if wav_path.is_file():
                    for player in ("paplay", "aplay"):
                        try:
                            subprocess.run(
                                [player, str(wav_path)],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=3,
                                check=True,
                            )
                            return
                        except Exception:
                            continue
            sys.stdout.write("\a")
            sys.stdout.flush()
        except Exception:
            if tk_root is not None:
                try:
                    tk_root.after(0, tk_root.bell)
                except Exception:
                    pass

    threading.Thread(target=_play, name="CaptureSoundThread", daemon=True).start()


def play_bios_beep(tk_root: Optional[tk.Misc] = None) -> None:
    """Bí danh tương thích ngược để phát âm thanh chụp ảnh thành công."""
    play_capture_success_sound(tk_root)


def play_recording_beep_sound(tk_root: Optional[tk.Misc] = None) -> None:
    """
    Phát một tiếng bíp nhẹ mỗi 20 giây khi đang quay video để người dùng biết phần mềm vẫn đang quay:
    - Ưu tiên phát file `assets/recording_beep.wav` (1000 Hz, 130 ms).
    - Windows: `winsound.PlaySound` (fallback `winsound.Beep(1000, 130)`).
    - macOS: `afplay` (fallback Tink.aiff).
    - Linux: `paplay` / `aplay` (fallback chuông hệ thống).
    """
    def _play() -> None:
        wav_path = resource_path("assets/recording_beep.wav")
        try:
            if sys.platform.startswith("win"):
                import winsound  # type: ignore

                if wav_path.is_file():
                    try:
                        winsound.PlaySound(
                            str(wav_path),
                            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                        )
                        return
                    except Exception:
                        pass

                try:
                    winsound.Beep(1000, 130)
                    return
                except Exception:
                    winsound.MessageBeep(winsound.MB_OK)
                    return
            elif sys.platform == "darwin":
                for candidate in (wav_path, Path("/System/Library/Sounds/Tink.aiff")):
                    if candidate.is_file():
                        subprocess.run(
                            ["afplay", str(candidate)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=3,
                        )
                        return
            else:
                if wav_path.is_file():
                    for player in ("paplay", "aplay"):
                        try:
                            subprocess.run(
                                [player, str(wav_path)],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=3,
                                check=True,
                            )
                            return
                        except Exception:
                            continue
            sys.stdout.write("\a")
            sys.stdout.flush()
        except Exception:
            if tk_root is not None:
                try:
                    tk_root.after(0, tk_root.bell)
                except Exception:
                    pass

    threading.Thread(target=_play, name="RecordingBeepThread", daemon=True).start()


def format_hotkey_display(tk_sequence: str) -> str:
    """Chuyển chuỗi phím tắt Tkinter sang tên dễ đọc."""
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
    Bỏ hoàn toàn cờ Alt/Option để không bị dính Alt+ khi bật NumLock trên Windows.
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
    """Bộ chọn danh sách thả xuống ngay trong cửa sổ (mượt trên cả macOS và Windows)."""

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
                hover_color=BRAND_BLUE_HOVER if is_active else BRAND_PINK_SOFT,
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
    """Cửa sổ chính của phần mềm Chụp ảnh & Quay video - Bệnh viện Đa khoa Kiên Giang."""

    def __init__(self) -> None:
        super().__init__()

        self.title(f"{CLINIC_NAME} — Auto-Crop Capture Studio")
        self.geometry("1280x840")
        self.minsize(1020, 720)
        self.configure(fg_color=APP_BG)

        self._closing: bool = False
        self._logo_ctk_image: Optional[ctk.CTkImage] = None
        self._icon_photo: Optional[ImageTk.PhotoImage] = None
        self._setup_window_icon()

        self._settings = self._load_settings()

        default_dir = Path.home() / "Videos" / "BVDK_KienGiang_Capture"
        self.output_dir = str(self._settings.get("output_dir") or default_dir)
        Path(self.output_dir).mkdir(parents=True, exist_ok=True)

        self._crop_trim: int = int(self._settings.get("crop_trim", 6))
        self._enhance_alpha: float = float(self._settings.get("enhance_alpha", 1.08))
        self._enhance_beta: float = float(self._settings.get("enhance_beta", 8.0))

        # Trạng thái bộ chỉnh màu thời gian thực
        self._color_lock = threading.Lock()
        self._color_locked: bool = bool(self._settings.get("color_locked", False))
        self._color_settings = ColorSettings(
            brightness=float(self._settings.get("color_brightness", 0.0)),
            contrast=float(self._settings.get("color_contrast", 1.0)),
            saturation=float(self._settings.get("color_saturation", 1.0)),
            warmth=float(self._settings.get("color_warmth", 0.0)),
        )

        raw_hotkey = str(self._settings.get("snapshot_hotkey") or "<F2>")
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

        # Bộ đệm khung hình gốc & khung hình preview đã resize + chỉnh màu ở luồng nền
        self._frame_lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_preview_rgb: Optional[np.ndarray] = None
        self._preview_dirty: bool = False
        self._preview_box_size: Tuple[int, int] = (860, 520)
        self._preview_photo: Optional[ImageTk.PhotoImage] = None
        self._current_fps: float = 30.0

        # Danh sách thiết bị
        self._camera_devices: List[CameraDevice] = []
        self._camera_label_to_index: Dict[str, int] = {}
        self._audio_devices: List[AudioDevice] = []
        self._selected_camera_idx: Optional[int] = None

        # Trạng thái quay video, hậu kỳ, bíp nhắc mỗi 20s & bộ đếm ảnh chụp
        self._recorder: Optional[AVRecorder] = None
        self._is_processing: bool = False
        self._rec_snapshot_count: int = 0
        self._last_rec_beep_step: int = 0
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
        """Đặt biểu tượng cửa sổ bằng logo BVĐK Kiên Giang (logo.ico / logo.png)."""
        try:
            ico_path = resource_path("assets/logo.ico")
            png_path = resource_path("assets/logo.png")
            if not ico_path.is_file():
                ico_path = resource_path("assets/app_icon.ico")
            if not png_path.is_file():
                png_path = resource_path("assets/app_icon.png")

            if sys.platform.startswith("win") and ico_path.is_file():
                self.iconbitmap(str(ico_path))
            elif png_path.is_file():
                src = Image.open(png_path).convert("RGBA")
                src.thumbnail((64, 64), Image.LANCZOS)
                icon_canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                offset = ((64 - src.width) // 2, (64 - src.height) // 2)
                icon_canvas.paste(src, offset, src)
                self._icon_photo = ImageTk.PhotoImage(icon_canvas)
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
        with self._color_lock:
            cs = self._color_settings
        data = {
            "output_dir": self.output_dir,
            "snapshot_hotkey": self._snapshot_hotkey,
            "auto_crop": bool(self.autocrop_var.get()),
            "black_threshold": int(round(self.threshold_slider.get())),
            "crop_trim": self._crop_trim,
            "enhance_enabled": bool(self.enhance_var.get()),
            "enhance_alpha": self._enhance_alpha,
            "enhance_beta": self._enhance_beta,
            "color_brightness": round(cs.brightness, 2),
            "color_contrast": round(cs.contrast, 2),
            "color_saturation": round(cs.saturation, 2),
            "color_warmth": round(cs.warmth, 2),
            "color_locked": self._color_locked,
            "img_format": self.img_format_var.get(),
            "resolution": self.resolution_var.get(),
            "video_segment_minutes": self._get_selected_video_minutes(),
            "camera_label": self.camera_selector.get(),
            "mic_name": self.mic_selector.get(),
        }
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _get_selected_video_minutes(self) -> int:
        return VIDEO_DURATION_OPTIONS.get(self.video_duration_var.get(), DEFAULT_VIDEO_MINUTES)

    def _record_idle_button_text(self) -> str:
        mins = self._get_selected_video_minutes()
        return f"⏺ Bắt đầu quay (Tách {mins} phút/file)"

    def _on_video_duration_selected(self, _choice: str) -> None:
        self.camera_selector.collapse()
        self.mic_selector.collapse()
        if self._recorder is None and not self._is_processing:
            self.record_btn.configure(text=self._record_idle_button_text())
        self._save_settings()
        mins = self._get_selected_video_minutes()
        self._set_status(f"Đã đặt thời lượng cắt file quay: {mins} phút/file.")

    # ------------------------------------------------------------------
    # XÂY DỰNG GIAO DIỆN
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=0)  # Header thương hiệu
        self.grid_rowconfigure(1, weight=1)  # Live Preview + Bảng điều khiển
        self.grid_rowconfigure(2, weight=0)  # Thanh trạng thái & thông tin liên hệ

        # === HÀNG 0: THANH TIÊU ĐỀ THƯƠNG HIỆU & LOGO BVĐK KIÊN GIANG ===
        header_wrapper = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        header_wrapper.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(12, 8))
        header_wrapper.grid_columnconfigure(1, weight=1)

        logo_path = resource_path("assets/logo.png")
        if logo_path.is_file():
            try:
                pil_logo = Image.open(logo_path).convert("RGBA")
                logo_h = 58
                logo_w = max(1, int(round(logo_h * pil_logo.width / max(1, pil_logo.height))))
                self._logo_ctk_image = ctk.CTkImage(
                    light_image=pil_logo, dark_image=pil_logo, size=(logo_w, logo_h)
                )
                logo_lbl = ctk.CTkLabel(header_wrapper, image=self._logo_ctk_image, text="")
                logo_lbl.grid(row=0, column=0, padx=(14, 12), pady=(8, 6))
            except Exception:
                pass

        brand_text_frame = ctk.CTkFrame(header_wrapper, fg_color="transparent")
        brand_text_frame.grid(row=0, column=1, sticky="w", pady=(8, 6))

        ctk.CTkLabel(
            brand_text_frame,
            text="BỆNH VIỆN ĐA KHOA KIÊN GIANG",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            brand_text_frame,
            text="  Hệ thống Chụp ảnh & Quay video • Tự động cắt viền  ",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#FFFFFF",
            fg_color=BRAND_PINK_BTN,
            corner_radius=6,
            height=22,
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))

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
            text="Thông tin liên hệ",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="e", padx=12, pady=(5, 0))

        ctk.CTkLabel(
            it_card,
            text=IT_CONTACT,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_PINK_DARK,
        ).grid(row=1, column=0, sticky="e", padx=12, pady=(1, 6))

        accent_bar = ctk.CTkFrame(header_wrapper, height=3, fg_color=BRAND_PINK, corner_radius=2)
        accent_bar.grid(row=1, column=0, columnspan=3, sticky="ew", padx=10, pady=(0, 4))

        # === HÀNG 1 - CỘT TRÁI: LIVE PREVIEW + THANH ĐIỀU CHỈNH MÀU SẮC ===
        left_column = ctk.CTkFrame(self, fg_color="transparent")
        left_column.grid(row=1, column=0, sticky="nsew", padx=(14, 8), pady=(0, 8))
        left_column.grid_columnconfigure(0, weight=1)
        left_column.grid_rowconfigure(0, weight=1)
        left_column.grid_rowconfigure(1, weight=0)

        # Khung Live Preview
        self.preview_container = ctk.CTkFrame(
            left_column,
            corner_radius=12,
            fg_color="#0A1A38",
            border_width=2,
            border_color=BRAND_BLUE,
        )
        self.preview_container.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        self.preview_container.grid_rowconfigure(1, weight=1)
        self.preview_container.grid_columnconfigure(0, weight=1)

        top_bar = ctk.CTkFrame(self.preview_container, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 4))
        top_bar.grid_columnconfigure(1, weight=1)

        self.live_badge = ctk.CTkLabel(
            top_bar,
            text="● LIVE PREVIEW",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#38BDF8",
        )
        self.live_badge.grid(row=0, column=0, sticky="w")

        self.snapshot_toast_label = ctk.CTkLabel(
            top_bar,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F9A8D4",
        )
        self.snapshot_toast_label.grid(row=0, column=1, padx=12)

        self.stream_info_label = ctk.CTkLabel(
            top_bar,
            text="Chưa kết nối camera",
            font=ctk.CTkFont(size=12),
            text_color="#CBD5E1",
        )
        self.stream_info_label.grid(row=0, column=2, sticky="e")

        self.preview_host = ctk.CTkFrame(self.preview_container, fg_color="#060F24", corner_radius=10)
        self.preview_host.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self.preview_host.grid_rowconfigure(0, weight=1)
        self.preview_host.grid_columnconfigure(0, weight=1)
        self.preview_host.bind("<Configure>", self._on_preview_resize)

        self.preview_label = tk.Label(
            self.preview_host,
            text="Đang dò tìm thiết bị Camera / Capture Card...",
            fg="#CBD5E1",
            bg="#060F24",
            font=("Helvetica", 14),
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)

        # Thanh điều chỉnh màu sắc (hiển thị trực tiếp dưới khung Live Preview)
        color_card = ctk.CTkFrame(
            left_column,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        color_card.grid(row=1, column=0, sticky="ew")
        for col_i in range(4):
            color_card.grid_columnconfigure(col_i, weight=1)

        color_hdr = ctk.CTkFrame(color_card, fg_color="transparent")
        color_hdr.grid(row=0, column=0, columnspan=4, sticky="ew", padx=12, pady=(8, 2))
        color_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            color_hdr,
            text="🎨 Điều chỉnh màu sắc trực tiếp (Áp dụng cho xem trước, ảnh chụp & video)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w")

        self.lock_color_btn = ctk.CTkButton(
            color_hdr,
            text="🔓 Khóa màu",
            width=102,
            height=24,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
            text_color="#FFFFFF",
            command=self._toggle_color_lock,
        )
        self.lock_color_btn.grid(row=0, column=1, sticky="e", padx=(0, 6))

        self.reset_color_btn = ctk.CTkButton(
            color_hdr,
            text="↺ Mặc định",
            width=84,
            height=24,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=BRAND_BLUE_SOFT,
            hover_color="#D9E5F8",
            text_color=BRAND_BLUE,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
            command=self._reset_color_settings,
        )
        self.reset_color_btn.grid(row=0, column=2, sticky="e")

        cs = self._color_settings

        # 1. Độ sáng
        self.bright_lbl = ctk.CTkLabel(
            color_card,
            text=f"Độ sáng: {cs.brightness:+.0f}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        )
        self.bright_lbl.grid(row=1, column=0, sticky="w", padx=(12, 8), pady=(2, 0))
        self.bright_slider = ctk.CTkSlider(
            color_card,
            from_=-50,
            to=50,
            number_of_steps=100,
            fg_color=BRAND_BLUE_SOFT,
            progress_color=BRAND_PINK_BTN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._on_color_slider_changed,
        )
        self.bright_slider.set(cs.brightness)
        self.bright_slider.grid(row=2, column=0, sticky="ew", padx=(12, 8), pady=(2, 10))

        # 2. Tương phản
        self.contrast_lbl = ctk.CTkLabel(
            color_card,
            text=f"Tương phản: {cs.contrast:.2f}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        )
        self.contrast_lbl.grid(row=1, column=1, sticky="w", padx=8, pady=(2, 0))
        self.contrast_slider = ctk.CTkSlider(
            color_card,
            from_=0.50,
            to=1.80,
            number_of_steps=130,
            fg_color=BRAND_BLUE_SOFT,
            progress_color=BRAND_PINK_BTN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._on_color_slider_changed,
        )
        self.contrast_slider.set(cs.contrast)
        self.contrast_slider.grid(row=2, column=1, sticky="ew", padx=8, pady=(2, 10))

        # 3. Độ bão hòa màu
        self.sat_lbl = ctk.CTkLabel(
            color_card,
            text=f"Bão hòa màu: {cs.saturation:.2f}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        )
        self.sat_lbl.grid(row=1, column=2, sticky="w", padx=8, pady=(2, 0))
        self.sat_slider = ctk.CTkSlider(
            color_card,
            from_=0.00,
            to=2.00,
            number_of_steps=200,
            fg_color=BRAND_BLUE_SOFT,
            progress_color=BRAND_PINK_BTN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._on_color_slider_changed,
        )
        self.sat_slider.set(cs.saturation)
        self.sat_slider.grid(row=2, column=2, sticky="ew", padx=8, pady=(2, 10))

        # 4. Tông màu (Ấm / Lạnh)
        self.warmth_lbl = ctk.CTkLabel(
            color_card,
            text=f"Tông Đỏ/Xanh: {cs.warmth:+.0f}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        )
        self.warmth_lbl.grid(row=1, column=3, sticky="w", padx=(8, 12), pady=(2, 0))
        self.warmth_slider = ctk.CTkSlider(
            color_card,
            from_=-30,
            to=30,
            number_of_steps=60,
            fg_color=BRAND_BLUE_SOFT,
            progress_color=BRAND_PINK_BTN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._on_color_slider_changed,
        )
        self.warmth_slider.set(cs.warmth)
        self.warmth_slider.grid(row=2, column=3, sticky="ew", padx=(8, 12), pady=(2, 10))

        # Áp dụng trạng thái khóa/mở khóa đã lưu từ lần trước
        self._apply_color_lock_ui()

        # === HÀNG 1 - CỘT PHẢI: BẢNG ĐIỀU KHIỂN ===
        self.sidebar = ctk.CTkFrame(
            self,
            width=352,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        self.sidebar.grid(row=1, column=1, sticky="nsew", padx=(6, 14), pady=(0, 8))
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(1, weight=1)

        header_row = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 4))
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

        # Khu vực cài đặt có thể cuộn mượt để nút Chụp/Quay luôn cố định bên dưới
        sidebar_body = ctk.CTkScrollableFrame(
            self.sidebar,
            fg_color="transparent",
            scrollbar_button_color=BRAND_BLUE_BORDER,
            scrollbar_button_hover_color=BRAND_BLUE_MID,
        )
        sidebar_body.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        sidebar_body.grid_columnconfigure(0, weight=1)

        # 1. Nguồn Camera
        ctk.CTkLabel(
            sidebar_body,
            text="Camera / Capture Card",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w", padx=6, pady=(2, 3))

        self.camera_selector = InlineSelector(
            sidebar_body,
            values=["Đang quét..."],
            command=self._on_camera_selected,
            on_expand=lambda: self.mic_selector.collapse(),
        )
        self.camera_selector.grid(row=1, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 2. Độ phân giải (mặc định 720p cho cả chụp và quay)
        ctk.CTkLabel(
            sidebar_body,
            text="Độ phân giải (Chụp & Quay)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=2, column=0, sticky="w", padx=6, pady=(2, 3))

        init_res = str(self._settings.get("resolution") or DEFAULT_RESOLUTION)
        if init_res not in RESOLUTION_PRESETS:
            init_res = DEFAULT_RESOLUTION
        self.resolution_var = ctk.StringVar(value=init_res)
        self.resolution_seg = ctk.CTkSegmentedButton(
            sidebar_body,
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
        self.resolution_seg.grid(row=3, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 3. Micro thu âm
        ctk.CTkLabel(
            sidebar_body,
            text="Micro thu âm",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=4, column=0, sticky="w", padx=6, pady=(2, 3))

        self.mic_selector = InlineSelector(
            sidebar_body,
            values=["Đang quét..."],
            command=self._on_mic_selected,
            on_expand=lambda: self.camera_selector.collapse(),
        )
        self.mic_selector.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 4. Cài đặt Cắt viền + Tăng sáng/Tăng nét
        crop_frame = ctk.CTkFrame(
            sidebar_body,
            corner_radius=10,
            fg_color=BRAND_PINK_SOFT,
            border_width=1,
            border_color=BRAND_PINK_BORDER,
        )
        crop_frame.grid(row=6, column=0, sticky="ew", padx=6, pady=(0, 8))
        crop_frame.grid_columnconfigure(0, weight=1)

        init_autocrop = bool(self._settings.get("auto_crop", True))
        init_threshold = max(5, min(50, int(self._settings.get("black_threshold", 12))))

        self.autocrop_var = ctk.BooleanVar(value=init_autocrop)
        self.autocrop_switch = ctk.CTkSwitch(
            crop_frame,
            text="Tự động cắt viền",
            variable=self.autocrop_var,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_PINK_DARK,
            progress_color=BRAND_PINK_BTN,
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
            fg_color="#F2CFE2",
            progress_color=BRAND_PINK_BTN,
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
            progress_color=BRAND_PINK_BTN,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            command=self._save_settings,
        )
        self.enhance_switch.grid(row=3, column=0, sticky="w", padx=10, pady=(0, 8))

        # 5. Phím tắt chụp ảnh
        hotkey_frame = ctk.CTkFrame(
            sidebar_body,
            corner_radius=10,
            fg_color=BRAND_BLUE_SOFT,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        hotkey_frame.grid(row=7, column=0, sticky="ew", padx=6, pady=(0, 8))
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

        # 6. Thời lượng mỗi file quay video (1, 2, 3, 5 phút)
        ctk.CTkLabel(
            sidebar_body,
            text="Thời lượng file quay (Bíp nhắc mỗi 20 giây)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=8, column=0, sticky="w", padx=6, pady=(2, 3))

        saved_mins_raw = self._settings.get("video_segment_minutes", DEFAULT_VIDEO_MINUTES)
        try:
            saved_mins = int(saved_mins_raw)
        except Exception:
            saved_mins = DEFAULT_VIDEO_MINUTES
        init_dur_label = next(
            (label for label, m in VIDEO_DURATION_OPTIONS.items() if m == saved_mins),
            f"{DEFAULT_VIDEO_MINUTES} phút",
        )
        self.video_duration_var = ctk.StringVar(value=init_dur_label)
        self.video_duration_seg = ctk.CTkSegmentedButton(
            sidebar_body,
            values=list(VIDEO_DURATION_OPTIONS.keys()),
            variable=self.video_duration_var,
            fg_color=BRAND_BLUE_SOFT,
            selected_color=BRAND_PINK_BTN,
            selected_hover_color=BRAND_PINK_HOVER,
            unselected_color=BRAND_BLUE_MID,
            unselected_hover_color=BRAND_BLUE_MID_HOVER,
            text_color="#FFFFFF",
            command=self._on_video_duration_selected,
        )
        self.video_duration_seg.grid(row=9, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 7. Định dạng ảnh & Thư mục lưu
        fmt_row = ctk.CTkFrame(sidebar_body, fg_color="transparent")
        fmt_row.grid(row=10, column=0, sticky="ew", padx=6, pady=(0, 8))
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

        dir_row = ctk.CTkFrame(sidebar_body, fg_color="transparent")
        dir_row.grid(row=11, column=0, sticky="ew", padx=6, pady=(0, 4))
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

        # 8. Khu vực nút hành động chính cố định bên dưới (Chụp ảnh & Quay video)
        actions_footer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        actions_footer.grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 10))
        actions_footer.grid_columnconfigure(0, weight=1)

        self.snapshot_btn = ctk.CTkButton(
            actions_footer,
            text=f"📷 Chụp ảnh [{format_hotkey_display(self._snapshot_hotkey)}]",
            height=42,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=BRAND_PINK_BTN,
            hover_color=BRAND_PINK_HOVER,
            text_color="#FFFFFF",
            command=self._take_snapshot,
        )
        self.snapshot_btn.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self.record_btn = ctk.CTkButton(
            actions_footer,
            text=self._record_idle_button_text(),
            height=44,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
            text_color="#FFFFFF",
            command=self._toggle_recording,
        )
        self.record_btn.grid(row=1, column=0, sticky="ew")

        if not check_ffmpeg_available():
            ctk.CTkLabel(
                actions_footer,
                text="⚠ Thiếu FFmpeg (chạy `pip install imageio-ffmpeg`).",
                font=ctk.CTkFont(size=11),
                text_color="#D97706",
                wraplength=300,
                justify="left",
            ).grid(row=2, column=0, sticky="ew", pady=(6, 0))

        # === HÀNG 2: THANH TRẠNG THÁI + THÔNG TIN LIÊN HỆ ===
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
            text=f"Liên hệ: {IT_CONTACT}",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#FBCFE8",
            anchor="e",
        ).grid(row=0, column=1, sticky="e", padx=(10, 14), pady=6)

        # Lớp phủ nhá sáng trắng toàn bộ cửa sổ khi chụp ảnh (ẩn mặc định)
        self._flash_overlay = tk.Frame(self, bg="#FFFFFF")

    @staticmethod
    def _short_path(path: str, max_len: int = 32) -> str:
        if len(path) <= max_len:
            return path
        return "…" + path[-(max_len - 1) :]

    def _on_preview_resize(self, event: Any) -> None:
        w = max(320, int(getattr(event, "width", 860)) - 12)
        h = max(240, int(getattr(event, "height", 520)) - 12)
        self._preview_box_size = (w, h)

    # ------------------------------------------------------------------
    # ĐIỀU CHỈNH MÀU SẮC THỜI GIAN THỰC & KHÓA CHỐNG NHẤN NHẦM
    # ------------------------------------------------------------------
    def _apply_color_lock_ui(self) -> None:
        """Khóa hoặc mở khóa toàn bộ 4 thanh chỉnh màu & nút Mặc định."""
        locked = self._color_locked
        state = "disabled" if locked else "normal"
        prog_col = "#94A3B8" if locked else BRAND_PINK_BTN
        btn_col = "#64748B" if locked else BRAND_BLUE
        lbl_col = TEXT_MUTED if locked else TEXT_DARK

        for slider in (self.bright_slider, self.contrast_slider, self.sat_slider, self.warmth_slider):
            slider.configure(state=state, progress_color=prog_col, button_color=btn_col)

        for lbl in (self.bright_lbl, self.contrast_lbl, self.sat_lbl, self.warmth_lbl):
            lbl.configure(text_color=lbl_col)

        self.reset_color_btn.configure(state=state)

        if locked:
            self.lock_color_btn.configure(
                text="🔒 Đã khóa",
                fg_color="#D97706",
                hover_color="#B45309",
            )
        else:
            self.lock_color_btn.configure(
                text="🔓 Khóa màu",
                fg_color=BRAND_BLUE,
                hover_color=BRAND_BLUE_HOVER,
            )

    def _toggle_color_lock(self) -> None:
        if self._color_locked:
            if not messagebox.askyesno(
                "Mở khóa chỉnh màu",
                "Bạn có chắc muốn mở khóa để điều chỉnh lại màu sắc không?",
            ):
                return
            self._color_locked = False
            self._apply_color_lock_ui()
            self._save_settings()
            self._set_status("Đã mở khóa thanh điều chỉnh màu sắc.")
        else:
            self._color_locked = True
            self._apply_color_lock_ui()
            self._save_settings()
            self._set_status("Đã khóa thanh điều chỉnh màu sắc (chống nhấn nhầm).")

    def _on_color_slider_changed(self, _value: float = 0.0) -> None:
        if self._color_locked:
            return
        b = round(float(self.bright_slider.get()))
        c = round(float(self.contrast_slider.get()), 2)
        s = round(float(self.sat_slider.get()), 2)
        w = round(float(self.warmth_slider.get()))

        self.bright_lbl.configure(text=f"Độ sáng: {b:+.0f}")
        self.contrast_lbl.configure(text=f"Tương phản: {c:.2f}")
        self.sat_lbl.configure(text=f"Bão hòa màu: {s:.2f}")
        self.warmth_lbl.configure(text=f"Tông Đỏ/Xanh: {w:+.0f}")

        with self._color_lock:
            self._color_settings = ColorSettings(
                brightness=float(b),
                contrast=float(c),
                saturation=float(s),
                warmth=float(w),
            )
        self._save_settings()

    def _reset_color_settings(self) -> None:
        if self._color_locked:
            return
        self.bright_slider.set(0)
        self.contrast_slider.set(1.0)
        self.sat_slider.set(1.0)
        self.warmth_slider.set(0)
        self._on_color_slider_changed()
        self._set_status("Đã đặt lại màu sắc về mặc định.")

    def _get_color_settings(self) -> ColorSettings:
        with self._color_lock:
            return self._color_settings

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
    # QUẢN LÝ THIẾT BỊ & LUỒNG CAMERA
    # ------------------------------------------------------------------
    def _set_status(self, message: str) -> None:
        if self._closing:
            return
        try:
            self.after(0, lambda m=message: None if self._closing else self.status_label.configure(text=m))
        except Exception:
            pass

    def _trigger_full_flash_and_beep(self, play_sound: bool = True) -> None:
        """Nhá sáng trắng toàn bộ cửa sổ ngay lập tức (và phát âm báo nếu play_sound=True)."""
        if play_sound:
            play_capture_success_sound(self)

        if self._closing:
            return

        # Phủ trắng toàn bộ cửa sổ 140ms để dễ nhìn thấy ngay cả khi đứng xa màn hình
        self._flash_overlay.place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
        self._flash_overlay.lift()
        self.update_idletasks()

        if self._flash_after_id is not None:
            try:
                self.after_cancel(self._flash_after_id)
            except Exception:
                pass

        def _hide_flash() -> None:
            if not self._closing:
                self._flash_overlay.place_forget()

        self._flash_after_id = self.after(140, _hide_flash)

    def _show_snapshot_toast(self, message: str) -> None:
        if self._closing:
            return

        def _apply() -> None:
            if self._closing:
                return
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
        saved_mic = str(self._settings.get("mic_name") or "")
        selected_mic = saved_mic if saved_mic in mic_names else (mic_names[0] if mic_names else None)
        self.mic_selector.set_values(mic_names, selected=selected_mic)

        if cams:
            cam_labels = [c.label for c in cams]
            saved_cam = str(self._settings.get("camera_label") or "")
            selected_cam = saved_cam if saved_cam in cam_labels else cam_labels[0]
            self.camera_selector.set_values(cam_labels, selected=selected_cam)
            chosen_idx = self._camera_label_to_index.get(selected_cam, cams[0].index)
            self._start_camera_stream_async(chosen_idx)
            self._set_status(
                f"Đã tìm thấy {len(cams)} camera và {max(0, len(mics) - 1)} micro. Sẵn sàng!"
            )
        else:
            self.camera_selector.set_values(["Không tìm thấy camera"])
            self.preview_label.configure(
                image="",
                text="Không tìm thấy Camera Laptop hoặc Capture Card.\n"
                     "Kiểm tra kết nối và quyền truy cập Camera rồi bấm Quét lại.",
            )
            self.stream_info_label.configure(text="Không có tín hiệu")
            self._set_status("Không tìm thấy camera nào. Hãy kiểm tra quyền Camera rồi bấm Quét lại.")

    def _on_camera_selected(self, choice: str) -> None:
        self.mic_selector.collapse()
        idx = self._camera_label_to_index.get(choice)
        if idx is None:
            return
        self._save_settings()
        self._start_camera_stream_async(idx)

    def _on_mic_selected(self, choice: str) -> None:
        self.camera_selector.collapse()
        self._save_settings()
        self._set_status(f"Đã chọn micro: {choice}")

    def _on_resolution_selected(self, choice: str) -> None:
        self.camera_selector.collapse()
        self.mic_selector.collapse()
        self._save_settings()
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
            self._set_status(f"Không thể mở Camera [{camera_index}]. Kiểm tra quyền truy cập Camera.")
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

                # Đảm bảo khung hình chụp & quay đúng độ phân giải đã chọn (vd: 480p)
                # ngay cả khi camera/capture card bỏ qua thiết lập CAP_PROP_FRAME_HEIGHT
                if resolution is not None:
                    _, req_h = resolution
                    fh, fw = frame.shape[:2]
                    if fh > req_h:
                        scale_res = req_h / float(fh)
                        new_h = max(2, (int(req_h) // 2) * 2)
                        new_w = max(2, (int(round(fw * scale_res)) // 2) * 2)
                        frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)

                # Đẩy khung hình gốc (chưa chỉnh màu) vào bộ quay video để phát hiện viền chuẩn xác
                recorder = self._recorder
                if recorder is not None and recorder.is_recording:
                    recorder.push_frame(frame)

                # Resize + áp dụng bộ chỉnh màu ngay ở luồng nền cho Live Preview mượt mà
                box_w, box_h = self._preview_box_size
                orig_h, orig_w = frame.shape[:2]
                scale = min(box_w / orig_w, box_h / orig_h)
                disp_w = max(1, int(orig_w * scale))
                disp_h = max(1, int(orig_h * scale))
                small_bgr = cv2.resize(frame, (disp_w, disp_h), interpolation=cv2.INTER_AREA)

                color_cfg = self._get_color_settings()
                if not color_cfg.is_neutral:
                    small_bgr = apply_color_adjustments(small_bgr, color_cfg)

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
            elapsed = self._recorder.elapsed_seconds
            beep_step = int(elapsed // RECORDING_BEEP_INTERVAL_SECONDS)
            if beep_step > self._last_rec_beep_step:
                self._last_rec_beep_step = beep_step
                play_recording_beep_sound(self)

            sec = int(elapsed)
            hh, rem = divmod(sec, 3600)
            mm, ss = divmod(rem, 60)
            part_no = self._recorder.current_part
            snap_suffix = f"  |  📸 {self._rec_snapshot_count} ảnh" if self._rec_snapshot_count > 0 else ""
            self.live_badge.configure(
                text=f"● ĐANG QUAY  {hh:02d}:{mm:02d}:{ss:02d} (Phần {part_no}){snap_suffix}",
                text_color="#FB7185",
            )
        elif self._is_processing:
            self.live_badge.configure(text="⏳ ĐANG XỬ LÝ HẬU KỲ...", text_color="#FBBF24")
        else:
            self.live_badge.configure(text="● LIVE PREVIEW", text_color="#38BDF8")

        self._preview_after_id = self.after(45, self._update_preview_loop)

    # ------------------------------------------------------------------
    # CHỌN THƯ MỤC, CHỤP ẢNH (NHÁ SÁNG + BÍP BIOS) & QUAY VIDEO 2 PHÚT/FILE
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
        """Tạo tên file ảnh: snapshot_<YYYYMMDD>_<STT tăng dần>.<ext>"""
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

        # Nhá sáng trắng toàn màn hình app ngay tức thì (âm thanh "Okê" sẽ phát khi lưu ảnh thành công)
        self._trigger_full_flash_and_beep(play_sound=False)

        is_currently_recording = self._recorder is not None and self._recorder.is_recording
        if is_currently_recording:
            self._rec_snapshot_count += 1

        auto_crop_enabled = self.autocrop_var.get()
        enhance_enabled = self.enhance_var.get()
        color_cfg = self._get_color_settings()
        threshold = int(round(self.threshold_slider.get()))
        ext = self.img_format_var.get().lower()
        out_path = self._next_snapshot_path(ext)

        def worker() -> None:
            try:
                Path(self.output_dir).mkdir(parents=True, exist_ok=True)
                notes: List[str] = []

                # 1. Cắt viền TRƯỚC trên khung hình gốc (Contour lớn nhất + Trim)
                if auto_crop_enabled:
                    result_img, box = auto_crop_image(
                        frame_copy,
                        threshold=threshold,
                        trim=self._crop_trim,
                    )
                    if box.is_cropped:
                        notes.append(f"cắt {box.orig_width}x{box.orig_height}→{box.width}x{box.height}")
                    else:
                        notes.append("không viền")
                else:
                    result_img = frame_copy

                # 2. Áp dụng chỉnh màu theo thanh trượt
                if not color_cfg.is_neutral:
                    result_img = apply_color_adjustments(result_img, color_cfg)
                    notes.append("chỉnh màu")

                # 3. Tăng sáng/tương phản & tăng độ nét
                if enhance_enabled:
                    result_img = enhance_image_frame(
                        result_img,
                        alpha=self._enhance_alpha,
                        beta=self._enhance_beta,
                        sharpen=True,
                    )
                    notes.append("tăng nét/sáng")

                crop_note = ", ".join(notes) if notes else "nguyên bản"

                encode_ext = ".jpg" if ext == "jpg" else ".png"
                params = [cv2.IMWRITE_JPEG_QUALITY, 100] if ext == "jpg" else []
                ok, buf = cv2.imencode(encode_ext, result_img, params)
                if not ok:
                    raise RuntimeError("Không thể nén dữ liệu ảnh.")
                buf.tofile(out_path)
                play_capture_success_sound(self)

                fname = os.path.basename(out_path)
                self._show_snapshot_toast(f"📸 Đã chụp: {fname} ({crop_note})")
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

    def _on_segment_saved_background(self, seg: SegmentResult) -> None:
        """Thông báo khi 1 phân đoạn video đã được lưu xong trong lúc vẫn đang quay tiếp."""
        fname = os.path.basename(seg.output_path)
        self._set_status(
            f"Đã tự động lưu xong Phần {seg.part_number} ({fname}, {seg.duration_sec:.0f}s) • Đang tiếp tục quay..."
        )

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
        seg_minutes = self._get_selected_video_minutes()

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
            color_settings=self._get_color_settings(),
            segment_seconds=float(seg_minutes * 60),
            on_segment_saved=self._on_segment_saved_background,
        )

        try:
            recorder.start()
        except Exception as exc:
            messagebox.showerror("Không thể bắt đầu quay", str(exc))
            return

        self._recorder = recorder
        self._rec_snapshot_count = 0
        self._last_rec_beep_step = 0
        self._set_controls_locked(recording=True)
        self.record_btn.configure(
            text="⏹ Dừng quay (Stop)",
            fg_color="#DC2626",
            hover_color="#B91C1C",
        )
        hotkey_text = format_hotkey_display(self._snapshot_hotkey)
        self._set_status(
            f"Đang quay ({w}x{h} @ {target_fps:.0f} FPS, tách {seg_minutes} phút/file, bíp nhắc mỗi 20s) — Nhấn [{hotkey_text}] để chụp ảnh!"
        )

    def _stop_recording(self) -> None:
        recorder = self._recorder
        if recorder is None:
            return

        self._recorder = None
        self._last_rec_beep_step = 0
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
            text=self._record_idle_button_text(),
            state="normal",
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
        )

        audio_info = "Có âm thanh" if result.had_audio else "Không âm thanh"
        part_count = len(result.output_paths)
        if part_count > 1:
            first_name = os.path.basename(result.output_paths[0])
            last_name = os.path.basename(result.output_paths[-1])
            self._set_status(
                f"Đã xuất xong {part_count} file video ({first_name} → {last_name}) | "
                f"Tổng {result.duration_sec:.1f}s | {audio_info}"
            )
        else:
            fname = os.path.basename(result.output_path)
            if result.crop_box is not None and result.crop_box.is_cropped:
                crop_info = (
                    f"Đã cắt viền ({result.crop_box.orig_width}x{result.crop_box.orig_height} → "
                    f"{result.crop_box.width}x{result.crop_box.height})"
                )
            elif self.autocrop_var.get():
                crop_info = "Không có viền thừa"
            else:
                crop_info = "Tắt cắt viền"
            self._set_status(
                f"Xuất video thành công: {fname} | {result.duration_sec:.1f}s | {audio_info} | {crop_info}"
            )

    def _on_recording_failed(self, exc: Exception) -> None:
        self._is_processing = False
        self._set_controls_locked(recording=False)
        self.record_btn.configure(
            text=self._record_idle_button_text(),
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
        self.video_duration_seg.configure(state=state)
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
