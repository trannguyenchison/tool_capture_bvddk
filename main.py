"""
Phần mềm Chụp ảnh & Quay video Y khoa (Tự động cắt viền)
Đơn vị: Bệnh viện Đa khoa Kiên Giang
Thông tin liên hệ: Trần Sơn - Phòng CNTT - BVĐK Kiên Giang

Tính năng:
- Giao diện thương hiệu Xanh dương (#074EB3) & Hồng cánh sen (#FC058E) đồng bộ theo Logo BVĐK Kiên Giang
- Thanh điều chỉnh màu sắc thời gian thực (Độ sáng, Tương phản, Bão hòa, Tông Ấm/Lạnh)
- Cố định độ phân giải 720p cho chụp ảnh & quay video, định dạng ảnh JPG
- Nhập thông tin Bác sĩ (có lưu danh sách chọn lại), Tên & Mã bệnh nhân: hiển thị nhỏ góc trên trái màn hình, ảnh chụp & video; tự động gắn tiền tố tên file `<mã> - <tên bệnh nhân>`
- Tự động cắt viền (Contour lớn nhất + Trim) & Tăng sáng/Tăng nét luôn bật mặc định (ẩn khỏi giao diện)
- Chụp ảnh: nhá sáng trắng toàn bộ cửa sổ + phát âm báo bíp, chụp được cả lúc đang quay
- Quay video liên tục: tùy chỉnh thời lượng tách file 3, 5 hoặc 10 phút/file (mặc định 5 phút), đọc thông báo giọng nói "Bắt đầu ghi" / "Kết thúc ghi" (đợi xuất xong file mới đọc, kể cả khi tự cắt file) và phát tiếng bíp nhắc mỗi 20 giây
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
    OverlayInfo,
    apply_color_adjustments,
    auto_crop_image,
    draw_info_overlay_bgr,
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

# Độ phân giải cố định 720p và định dạng ảnh cố định JPG
FIXED_RESOLUTION_LABEL = "720p"
FIXED_RESOLUTION: Tuple[int, int] = (1280, 720)
FIXED_IMAGE_FORMAT = "JPG"

# Tự động cắt viền & Tăng sáng/Tăng nét luôn bật mặc định (ẩn khỏi giao diện)
FIXED_AUTO_CROP = True
FIXED_BLACK_THRESHOLD = 12
FIXED_ENHANCE_ENABLED = True
FIXED_ENHANCE_ALPHA = 1.12
FIXED_ENHANCE_BETA = 16.0

# Tùy chọn thời lượng cắt mỗi phân đoạn video liên tục (3, 5 và 10 phút — mặc định 5 phút)
VIDEO_DURATION_OPTIONS: Dict[str, int] = {
    "3 phút": 3,
    "5 phút": 5,
    "10 phút": 10,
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


_VOICE_PLAY_LOCK = threading.Lock()
_VOICE_BUSY = threading.Event()


def _play_voice_wav(relative_wav: str, tk_root: Optional[tk.Misc] = None) -> None:
    """
    Phát file giọng nói tiếng Việt (.wav) tuần tự trên luồng nền để không bị ngắt ngang:
    - Windows: dùng `winsound.PlaySound` đồng bộ trong luồng nền (không làm treo UI).
    - macOS: `afplay`.
    - Linux: `paplay` / `aplay`.
    """
    def _play() -> None:
        wav_path = resource_path(relative_wav)
        with _VOICE_PLAY_LOCK:
            _VOICE_BUSY.set()
            try:
                if sys.platform.startswith("win"):
                    import winsound  # type: ignore

                    if wav_path.is_file():
                        try:
                            winsound.PlaySound(
                                str(wav_path),
                                winsound.SND_FILENAME | winsound.SND_NODEFAULT,
                            )
                            return
                        except Exception:
                            pass
                    try:
                        winsound.Beep(1200, 140)
                        return
                    except Exception:
                        winsound.MessageBeep(winsound.MB_OK)
                        return
                elif sys.platform == "darwin":
                    if wav_path.is_file():
                        subprocess.run(
                            ["afplay", str(wav_path)],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=5,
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
                                    timeout=5,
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
            finally:
                _VOICE_BUSY.clear()

    threading.Thread(target=_play, name="VoiceAnnouncementThread", daemon=True).start()


def play_recording_start_voice(tk_root: Optional[tk.Misc] = None) -> None:
    """Đọc giọng nói 'Bắt đầu ghi' khi bắt đầu quay video."""
    _play_voice_wav("assets/start_recording.wav", tk_root)


def play_recording_stop_voice(tk_root: Optional[tk.Misc] = None) -> None:
    """Đọc giọng nói 'Kết thúc ghi' sau khi đã xuất xong file video (kể cả khi tự cắt file)."""
    _play_voice_wav("assets/stop_recording.wav", tk_root)


def play_recording_beep_sound(tk_root: Optional[tk.Misc] = None) -> None:
    """
    Phát một tiếng bíp nhẹ mỗi 20 giây khi đang quay video để người dùng biết phần mềm vẫn đang quay:
    - Bỏ qua nếu đang phát giọng nói thông báo để không làm ngắt câu nói.
    - Ưu tiên phát file `assets/recording_beep.wav` (1000 Hz, 130 ms).
    - Windows: `winsound.PlaySound` (fallback `winsound.Beep(1000, 130)`).
    - macOS: `afplay` (fallback Tink.aiff).
    - Linux: `paplay` / `aplay` (fallback chuông hệ thống).
    """
    if _VOICE_BUSY.is_set():
        return

    def _play() -> None:
        if _VOICE_BUSY.is_set():
            return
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
        self._enhance_alpha: float = FIXED_ENHANCE_ALPHA
        self._enhance_beta: float = FIXED_ENHANCE_BETA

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

        # Danh sách tên bác sĩ đã lưu (chỉ lưu tên bác sĩ, không lưu tên/mã bệnh nhân)
        raw_doctors = self._settings.get("saved_doctors", [])
        self._saved_doctors: List[str] = []
        if isinstance(raw_doctors, list):
            seen_docs = set()
            for item in raw_doctors:
                doc_name = str(item).strip()
                if doc_name and doc_name not in seen_docs:
                    seen_docs.add(doc_name)
                    self._saved_doctors.append(doc_name)

        # Thông tin hiển thị góc trên trái màn hình (bác sĩ, tên bệnh nhân, mã bệnh nhân)
        self._overlay_lock = threading.Lock()
        self._overlay_info = OverlayInfo()

        # Trạng thái quay video, hậu kỳ, bíp nhắc mỗi 20s & bộ đếm ảnh chụp
        self._recorder: Optional[AVRecorder] = None
        self._is_processing: bool = False
        self._close_after_processing: bool = False
        self._processing_dialog: Optional[ctk.CTkToplevel] = None
        self._processing_detail_label: Optional[ctk.CTkLabel] = None
        self._processing_progress_bar: Optional[ctk.CTkProgressBar] = None
        self._rec_snapshot_count: int = 0
        self._last_rec_beep_step: int = 0
        self._snapshot_seq_lock = threading.Lock()
        self._snapshot_last_seq: Dict[Tuple[str, str, str], int] = {}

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
            "auto_crop": FIXED_AUTO_CROP,
            "black_threshold": FIXED_BLACK_THRESHOLD,
            "crop_trim": self._crop_trim,
            "enhance_enabled": FIXED_ENHANCE_ENABLED,
            "enhance_alpha": self._enhance_alpha,
            "enhance_beta": self._enhance_beta,
            "color_brightness": round(cs.brightness, 2),
            "color_contrast": round(cs.contrast, 2),
            "color_saturation": round(cs.saturation, 2),
            "color_warmth": round(cs.warmth, 2),
            "color_locked": self._color_locked,
            "img_format": FIXED_IMAGE_FORMAT,
            "resolution": FIXED_RESOLUTION_LABEL,
            "saved_doctors": list(self._saved_doctors),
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
            text="",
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
        self.preview_label.bind("<Button-1>", lambda _e: self.focus_set())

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

        # 0. Thông tin Bác sĩ & Bệnh nhân (gắn trực tiếp góc trên bên trái màn hình)
        info_card = ctk.CTkFrame(
            sidebar_body,
            corner_radius=10,
            fg_color=BRAND_BLUE_SOFT,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        info_card.grid(row=0, column=0, sticky="ew", padx=6, pady=(2, 8))
        info_card.grid_columnconfigure(0, weight=1)

        info_hdr = ctk.CTkFrame(info_card, fg_color="transparent")
        info_hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(7, 4))
        info_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            info_hdr,
            text="👤 Bác sĩ & Bệnh nhân (Góc trên trái)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=0, column=0, sticky="w")

        self.clear_patient_btn = ctk.CTkButton(
            info_hdr,
            text="↺ Xóa BN",
            width=66,
            height=22,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=CARD_BG,
            hover_color="#D9E5F8",
            text_color=BRAND_BLUE,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
            command=self._clear_patient_info,
        )
        self.clear_patient_btn.grid(row=0, column=1, sticky="e")

        # Tên bác sĩ (nhập mới hoặc chọn từ danh sách đã lưu)
        ctk.CTkLabel(
            info_card,
            text="Tên bác sĩ (có thể lưu để chọn lần sau):",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        ).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 2))

        doc_row = ctk.CTkFrame(info_card, fg_color="transparent")
        doc_row.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 6))
        doc_row.grid_columnconfigure(0, weight=1)

        self.doctor_combo = ctk.CTkComboBox(
            doc_row,
            values=list(self._saved_doctors),
            height=30,
            font=ctk.CTkFont(size=12),
            fg_color=CARD_BG,
            border_color=BRAND_BLUE_BORDER,
            button_color=BRAND_BLUE,
            button_hover_color=BRAND_BLUE_HOVER,
            dropdown_fg_color=CARD_BG,
            dropdown_hover_color=BRAND_BLUE_SOFT,
            dropdown_text_color=TEXT_DARK,
            text_color=TEXT_DARK,
            command=self._on_doctor_selected,
        )
        self.doctor_combo.set("")
        self.doctor_combo.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.doctor_combo._entry.bind("<KeyRelease>", self._sync_overlay_info)
        self.doctor_combo._entry.bind("<FocusOut>", self._sync_overlay_info)
        self.doctor_combo._entry.bind("<Return>", self._save_current_doctor)
        self.doctor_combo._entry.bind("<Escape>", lambda _e: self.focus_set())

        self.save_doctor_btn = ctk.CTkButton(
            doc_row,
            text="Lưu",
            width=46,
            height=30,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
            text_color="#FFFFFF",
            command=self._save_current_doctor,
        )
        self.save_doctor_btn.grid(row=0, column=1, padx=(0, 4))

        self.delete_doctor_btn = ctk.CTkButton(
            doc_row,
            text="✕",
            width=28,
            height=30,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=CARD_BG,
            hover_color=BRAND_PINK_SOFT,
            text_color=BRAND_PINK_DARK,
            border_width=1,
            border_color=BRAND_PINK_BORDER,
            command=self._delete_or_clear_doctor,
        )
        self.delete_doctor_btn.grid(row=0, column=2)

        # Mã bệnh nhân (không lưu)
        ctk.CTkLabel(
            info_card,
            text="Mã bệnh nhân:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        ).grid(row=3, column=0, sticky="w", padx=10, pady=(0, 2))

        self.patient_id_entry = ctk.CTkEntry(
            info_card,
            placeholder_text="Nhập mã bệnh nhân...",
            height=30,
            font=ctk.CTkFont(size=12),
            fg_color=CARD_BG,
            border_color=BRAND_BLUE_BORDER,
            text_color=TEXT_DARK,
        )
        self.patient_id_entry.grid(row=4, column=0, sticky="ew", padx=10, pady=(0, 6))
        self.patient_id_entry.bind("<KeyRelease>", self._sync_overlay_info)
        self.patient_id_entry.bind("<FocusOut>", self._sync_overlay_info)
        self.patient_id_entry.bind("<Escape>", lambda _e: self.focus_set())

        # Tên bệnh nhân (không lưu)
        ctk.CTkLabel(
            info_card,
            text="Tên bệnh nhân:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_DARK,
        ).grid(row=5, column=0, sticky="w", padx=10, pady=(0, 2))

        self.patient_name_entry = ctk.CTkEntry(
            info_card,
            placeholder_text="Nhập họ tên bệnh nhân...",
            height=30,
            font=ctk.CTkFont(size=12),
            fg_color=CARD_BG,
            border_color=BRAND_BLUE_BORDER,
            text_color=TEXT_DARK,
        )
        self.patient_name_entry.grid(row=6, column=0, sticky="ew", padx=10, pady=(0, 4))
        self.patient_name_entry.bind("<KeyRelease>", self._sync_overlay_info)
        self.patient_name_entry.bind("<FocusOut>", self._sync_overlay_info)
        self.patient_name_entry.bind("<Escape>", lambda _e: self.focus_set())

        ctk.CTkLabel(
            info_card,
            text="Tiền tố file ảnh/video: Mã - Tên BN (nếu có nhập)",
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
        ).grid(row=7, column=0, sticky="w", padx=10, pady=(0, 7))

        # 1. Nguồn Camera
        ctk.CTkLabel(
            sidebar_body,
            text="Camera / Capture Card",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=1, column=0, sticky="w", padx=6, pady=(2, 3))

        self.camera_selector = InlineSelector(
            sidebar_body,
            values=["Đang quét..."],
            command=self._on_camera_selected,
            on_expand=lambda: self.mic_selector.collapse(),
        )
        self.camera_selector.grid(row=2, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 2. Micro thu âm
        ctk.CTkLabel(
            sidebar_body,
            text="Micro thu âm",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=3, column=0, sticky="w", padx=6, pady=(2, 3))

        self.mic_selector = InlineSelector(
            sidebar_body,
            values=["Đang quét..."],
            command=self._on_mic_selected,
            on_expand=lambda: self.camera_selector.collapse(),
        )
        self.mic_selector.grid(row=4, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 3. Thông số cố định (720p & ảnh JPG - không cho chỉnh; cắt viền đen & tăng sáng luôn bật mặc định)
        fixed_spec_badge = ctk.CTkLabel(
            sidebar_body,
            text=f"Cố định: Độ phân giải {FIXED_RESOLUTION_LABEL}  •  Định dạng ảnh {FIXED_IMAGE_FORMAT}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=BRAND_BLUE,
            fg_color=BRAND_BLUE_SOFT,
            corner_radius=8,
            height=28,
        )
        fixed_spec_badge.grid(row=5, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 4. Phím tắt chụp ảnh
        hotkey_frame = ctk.CTkFrame(
            sidebar_body,
            corner_radius=10,
            fg_color=BRAND_BLUE_SOFT,
            border_width=1,
            border_color=BRAND_BLUE_BORDER,
        )
        hotkey_frame.grid(row=6, column=0, sticky="ew", padx=6, pady=(0, 8))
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

        # 5. Thời lượng mỗi file quay video (3, 5, 10 phút — mặc định 5 phút)
        ctk.CTkLabel(
            sidebar_body,
            text="Thời lượng cắt file quay (Bíp nhắc mỗi 20 giây)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=BRAND_BLUE,
        ).grid(row=7, column=0, sticky="w", padx=6, pady=(2, 3))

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
        self.video_duration_seg.grid(row=8, column=0, sticky="ew", padx=6, pady=(0, 8))

        # 6. Thư mục lưu
        dir_row = ctk.CTkFrame(sidebar_body, fg_color="transparent")
        dir_row.grid(row=9, column=0, sticky="ew", padx=6, pady=(0, 4))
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
    # THÔNG TIN BÁC SĨ & BỆNH NHÂN (LỚP PHỦ GÓC TRÊN TRÁI & TIỀN TỐ FILE)
    # ------------------------------------------------------------------
    def _get_overlay_info(self) -> OverlayInfo:
        with self._overlay_lock:
            return self._overlay_info

    def _sync_overlay_info(self, _event: Any = None, doctor_override: Optional[str] = None) -> None:
        try:
            doctor = (
                doctor_override.strip()
                if doctor_override is not None
                else self.doctor_combo.get().strip()
            )
            patient_id = self.patient_id_entry.get().strip()
            patient_name = self.patient_name_entry.get().strip()
        except Exception:
            return

        info = OverlayInfo(
            doctor=doctor,
            patient_name=patient_name,
            patient_id=patient_id,
        )
        with self._overlay_lock:
            self._overlay_info = info

    def _on_doctor_selected(self, value: str) -> None:
        self._sync_overlay_info(doctor_override=value)

    def _save_current_doctor(self, _event: Any = None) -> None:
        name = self.doctor_combo.get().strip()
        if not name:
            self._set_status("Vui lòng nhập tên bác sĩ trước khi lưu.")
            return

        if name in self._saved_doctors:
            self.doctor_combo.set(name)
            self._sync_overlay_info()
            self._set_status(f"Bác sĩ '{name}' đã có sẵn trong danh sách.")
            return

        self._saved_doctors.append(name)
        self.doctor_combo.configure(values=list(self._saved_doctors))
        self.doctor_combo.set(name)
        self._sync_overlay_info()
        self._save_settings()
        self._set_status(f"Đã lưu tên bác sĩ '{name}' để chọn cho lần sau.")

    def _delete_or_clear_doctor(self) -> None:
        name = self.doctor_combo.get().strip()
        if not name:
            return

        if name in self._saved_doctors:
            if not messagebox.askyesno(
                "Xóa tên bác sĩ",
                f"Bạn có muốn xóa bác sĩ '{name}' khỏi danh sách đã lưu không?",
            ):
                return
            self._saved_doctors = [d for d in self._saved_doctors if d != name]
            self.doctor_combo.configure(values=list(self._saved_doctors))
            self.doctor_combo.set("")
            self._sync_overlay_info()
            self._save_settings()
            self._set_status(f"Đã xóa bác sĩ '{name}' khỏi danh sách đã lưu.")
        else:
            self.doctor_combo.set("")
            self._sync_overlay_info()
            self._set_status("Đã xóa ô nhập tên bác sĩ.")

    def _clear_patient_info(self) -> None:
        self.patient_id_entry.delete(0, "end")
        self.patient_name_entry.delete(0, "end")
        self._sync_overlay_info()
        self._set_status("Đã xóa thông tin bệnh nhân.")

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

    def _on_snapshot_hotkey_pressed(self, _event: Any = None) -> Optional[str]:
        if self._capturing_hotkey or self._closing:
            return "break"
        # Khi con trỏ đang nhập liệu trong ô Bác sĩ / Bệnh nhân, không cướp các phím chữ/Space/Enter
        # (chỉ cho phép các phím chức năng F1-F12 chụp trực tiếp)
        focused = self.focus_get()
        if isinstance(focused, (tk.Entry, tk.Text)):
            if not re.fullmatch(r"<F([1-9]|1[0-2])>", self._snapshot_hotkey):
                return None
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

        def _apply(m: str = message) -> None:
            if self._closing:
                return
            self.status_label.configure(text=m)
            detail_lbl = self._processing_detail_label
            if detail_lbl is not None:
                try:
                    if detail_lbl.winfo_exists():
                        detail_lbl.configure(text=m)
                except Exception:
                    pass

        try:
            self.after(0, _apply)
        except Exception:
            pass

    def _show_processing_dialog(self) -> None:
        """Hiện hộp thoại chờ xử lý video (không cho đóng nhầm) cho tới khi xuất file xong."""
        self._hide_processing_dialog()
        if self._closing:
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Đang xử lý video")
        dlg.resizable(False, False)
        dlg.configure(fg_color=APP_BG)
        dlg.transient(self)
        dlg.protocol("WM_DELETE_WINDOW", lambda: None)

        win_w, win_h = 460, 188
        self.update_idletasks()
        px = self.winfo_rootx() + max(0, (self.winfo_width() - win_w) // 2)
        py = self.winfo_rooty() + max(0, (self.winfo_height() - win_h) // 2)
        dlg.geometry(f"{win_w}x{win_h}+{px}+{py}")

        card = ctk.CTkFrame(
            dlg,
            corner_radius=12,
            fg_color=CARD_BG,
            border_width=2,
            border_color=BRAND_BLUE,
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(
            card,
            text="⏳ Chờ xử lý video, không tắt.\nKhi nào xong sẽ thông báo",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=BRAND_BLUE,
            justify="center",
        ).pack(padx=16, pady=(18, 10))

        detail_lbl = ctk.CTkLabel(
            card,
            text="Đang đóng gói và xuất file MP4...",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            justify="center",
        )
        detail_lbl.pack(padx=16, pady=(0, 12))

        pbar = ctk.CTkProgressBar(
            card,
            mode="indeterminate",
            height=10,
            fg_color=BRAND_BLUE_SOFT,
            progress_color=BRAND_PINK_BTN,
        )
        pbar.pack(fill="x", padx=24, pady=(0, 16))
        pbar.start()

        self._processing_dialog = dlg
        self._processing_detail_label = detail_lbl
        self._processing_progress_bar = pbar

        try:
            dlg.lift()
            dlg.focus_force()
            dlg.grab_set()
        except Exception:
            pass

    def _hide_processing_dialog(self) -> None:
        pbar = self._processing_progress_bar
        self._processing_progress_bar = None
        self._processing_detail_label = None
        if pbar is not None:
            try:
                pbar.stop()
            except Exception:
                pass

        dlg = self._processing_dialog
        self._processing_dialog = None
        if dlg is not None:
            try:
                dlg.grab_release()
            except Exception:
                pass
            try:
                dlg.destroy()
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

    def _start_camera_stream_async(self, camera_index: int) -> None:
        if self._recorder is not None:
            messagebox.showwarning("Đang quay video", "Vui lòng dừng quay trước khi đổi camera.")
            return

        self._selected_camera_idx = camera_index
        self._camera_session_id += 1
        session_id = self._camera_session_id
        preset = FIXED_RESOLUTION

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

                overlay_info = self._get_overlay_info()
                clock_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
                small_bgr = draw_info_overlay_bgr(
                    small_bgr,
                    overlay_info,
                    clock_text=clock_str,
                )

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

    def _next_snapshot_path(self, prefix: str = "") -> str:
        """
        Tạo tên file ảnh JPG:
        - Nếu có tiền tố bệnh nhân: <mã - tên bệnh nhân> - snapshot_<YYYYMMDD>_<STT>.jpg
        - Nếu không nhập: snapshot_<YYYYMMDD>_<STT>.jpg
        """
        date_str = datetime.now().strftime("%Y%m%d")
        key = (self.output_dir, date_str, prefix)
        base_head = f"{prefix} - snapshot_{date_str}_" if prefix else f"snapshot_{date_str}_"
        pattern = re.compile(rf"^{re.escape(base_head)}(\d+)\.[^.]+$", re.IGNORECASE)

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

        return os.path.join(self.output_dir, f"{base_head}{next_seq:03d}.jpg")

    def _take_snapshot(self) -> None:
        with self._frame_lock:
            if self._latest_frame is None:
                messagebox.showwarning("Chưa có hình ảnh", "Chưa có khung hình nào từ camera để chụp.")
                return
            frame_copy = self._latest_frame.copy()

        # Đồng bộ thông tin bác sĩ/bệnh nhân mới nhất trước khi chụp
        self._sync_overlay_info()
        overlay_info = self._get_overlay_info()
        snap_clock = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        # Nhá sáng trắng toàn màn hình app ngay tức thì (âm thanh "bíp bíp" sẽ phát khi lưu ảnh thành công)
        self._trigger_full_flash_and_beep(play_sound=False)

        is_currently_recording = self._recorder is not None and self._recorder.is_recording
        if is_currently_recording:
            self._rec_snapshot_count += 1

        auto_crop_enabled = FIXED_AUTO_CROP
        enhance_enabled = FIXED_ENHANCE_ENABLED
        color_cfg = self._get_color_settings()
        threshold = FIXED_BLACK_THRESHOLD
        out_path = self._next_snapshot_path(prefix=overlay_info.file_prefix)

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

                # 4. Gắn đồng hồ phía trên tên bác sĩ/bệnh nhân ở góc trên bên trái (sau khi cắt viền)
                result_img = draw_info_overlay_bgr(
                    result_img,
                    overlay_info,
                    clock_text=snap_clock,
                )

                crop_note = ", ".join(notes) if notes else "nguyên bản"

                ok, buf = cv2.imencode(".jpg", result_img, [cv2.IMWRITE_JPEG_QUALITY, 100])
                if not ok:
                    raise RuntimeError("Không thể nén dữ liệu ảnh JPG.")
                Path(out_path).write_bytes(buf.tobytes())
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
        """
        Thông báo khi 1 phân đoạn video tự cắt đã xuất file xong trong lúc vẫn đang quay tiếp.
        Chỉ đọc 'Kết thúc ghi' sau khi file phân đoạn đã xuất xong hoàn toàn.
        """
        fname = os.path.basename(seg.output_path)
        if not self._closing and self._recorder is not None and self._recorder.is_recording:
            play_recording_stop_voice(self)
        self._set_status(
            f"Đã tự động xuất xong Phần {seg.part_number} ({fname}, {seg.duration_sec:.0f}s) • Đang tiếp tục quay..."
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

        self._sync_overlay_info()
        overlay_info = self._get_overlay_info()
        file_prefix = overlay_info.file_prefix

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        video_name = f"{file_prefix} - video_{timestamp}.mp4" if file_prefix else f"video_{timestamp}.mp4"
        out_path = os.path.join(self.output_dir, video_name)
        target_fps = 30.0 if self._current_fps < 12.0 else round(min(max(self._current_fps, 15.0), 30.0))
        seg_minutes = self._get_selected_video_minutes()

        recorder = AVRecorder(
            output_path=out_path,
            frame_size=(w, h),
            target_fps=target_fps,
            audio_device=self._get_selected_audio_device(),
            auto_crop=FIXED_AUTO_CROP,
            black_threshold=FIXED_BLACK_THRESHOLD,
            crop_trim=self._crop_trim,
            enhance=FIXED_ENHANCE_ENABLED,
            enhance_alpha=self._enhance_alpha,
            enhance_beta=self._enhance_beta,
            color_settings=self._get_color_settings(),
            overlay_info=overlay_info,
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
        play_recording_start_voice(self)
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
        self._set_status("Chờ xử lý video, không tắt. Khi nào xong sẽ thông báo")
        self._show_processing_dialog()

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
        self._hide_processing_dialog()
        self._set_controls_locked(recording=False)
        self.record_btn.configure(
            text=self._record_idle_button_text(),
            state="normal",
            fg_color=BRAND_BLUE,
            hover_color=BRAND_BLUE_HOVER,
        )
        # Chỉ đọc "Kết thúc ghi" sau khi toàn bộ file video đã xuất xong
        play_recording_stop_voice(self)

        audio_info = "Có âm thanh" if result.had_audio else "Không âm thanh"
        part_count = len(result.output_paths)
        if part_count > 1:
            first_name = os.path.basename(result.output_paths[0])
            last_name = os.path.basename(result.output_paths[-1])
            self._set_status(
                f"Đã xử lý xong {part_count} file video ({first_name} → {last_name}) | "
                f"Tổng {result.duration_sec:.1f}s | {audio_info}"
            )
            done_msg = (
                f"Đã xử lý video xong!\n\n"
                f"Số file: {part_count} ({first_name} → {last_name})\n"
                f"Tổng thời lượng: {result.duration_sec:.1f} giây ({audio_info})"
            )
        else:
            fname = os.path.basename(result.output_path)
            if result.crop_box is not None and result.crop_box.is_cropped:
                crop_info = (
                    f"Đã cắt viền ({result.crop_box.orig_width}x{result.crop_box.orig_height} → "
                    f"{result.crop_box.width}x{result.crop_box.height})"
                )
            else:
                crop_info = "Không có viền thừa"
            self._set_status(
                f"Đã xử lý video xong: {fname} | {result.duration_sec:.1f}s | {audio_info} | {crop_info}"
            )
            done_msg = (
                f"Đã xử lý video xong!\n\n"
                f"File: {fname}\n"
                f"Thời lượng: {result.duration_sec:.1f} giây ({audio_info})"
            )

        messagebox.showinfo("Hoàn tất xử lý video", done_msg)

        if self._close_after_processing:
            self._close_after_processing = False
            self._finalize_exit()

    def _on_recording_failed(self, exc: Exception) -> None:
        self._is_processing = False
        self._close_after_processing = False
        self._hide_processing_dialog()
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
        self.doctor_combo.configure(state=state)
        self.save_doctor_btn.configure(state=state)
        self.delete_doctor_btn.configure(state=state)
        self.patient_id_entry.configure(state=state)
        self.patient_name_entry.configure(state=state)
        self.clear_patient_btn.configure(state=state)
        self.video_duration_seg.configure(state=state)
        self.refresh_btn.configure(state=state)
        self.choose_dir_btn.configure(state=state)
        self.snapshot_btn.configure(state="normal")

    # ------------------------------------------------------------------
    # ĐÓNG ỨNG DỤNG TỨC THÌ
    # ------------------------------------------------------------------
    def _on_close(self) -> None:
        if self._is_processing:
            messagebox.showwarning(
                "Đang xử lý video",
                "Chờ xử lý video, không tắt. Khi nào xong sẽ thông báo.",
            )
            return

        if self._recorder is not None:
            if not messagebox.askyesno(
                "Cảnh báo — Đang quay video",
                "Phần mềm đang quay video!\n\n"
                "Bạn có chắc chắn muốn dừng quay, chờ xuất xong file MP4 rồi thoát không?",
                icon="warning",
                default="no",
            ):
                return
            self._close_after_processing = True
            self._stop_recording()
            return

        if not messagebox.askyesno(
            "Xác nhận tắt phần mềm",
            "Bạn có chắc chắn muốn tắt phần mềm Chụp ảnh & Quay video không?",
            icon="warning",
            default="no",
        ):
            return

        self._finalize_exit()

    def _finalize_exit(self) -> None:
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
