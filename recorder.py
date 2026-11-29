"""
Module quản lý thiết bị Camera/Micro, ghi hình đồng bộ hình-tiếng (A/V Sync)
và xử lý hậu kỳ ghép file + cắt viền đen bằng FFmpeg.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave

import cv2
import numpy as np
import sounddevice as sd

from autocrop import CropBox, build_ffmpeg_enhance_filters, detect_video_crop_box


@dataclass
class CameraDevice:
    """Thông tin một thiết bị Camera / Capture Card đầu vào."""

    index: int
    name: str

    @property
    def label(self) -> str:
        return f"[{self.index}] {self.name}"


@dataclass
class AudioDevice:
    """Thông tin một thiết bị micro đầu vào."""

    index: Optional[int]  # None biểu thị chế độ "Không thu âm"
    name: str
    channels: int
    samplerate: int


@dataclass
class RecordingResult:
    """Kết quả sau khi dừng quay và xử lý hậu kỳ bằng FFmpeg."""

    output_path: str
    duration_sec: float
    crop_box: Optional[CropBox]
    had_audio: bool


def find_ffmpeg_executable() -> Optional[str]:
    """
    Tìm đường dẫn thực thi FFmpeg theo thứ tự ưu tiên:
    1. Biến môi trường PATH của hệ thống.
    2. Các đường dẫn phổ biến của Homebrew trên macOS / Linux.
    3. Bản FFmpeg đi kèm thư viện Python `imageio-ffmpeg` (không cần cài ngoài).
    """
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg

    common_paths = [
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
        "/usr/bin/ffmpeg",
    ]
    for path in common_paths:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path

    try:
        import imageio_ffmpeg  # type: ignore

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and os.path.isfile(bundled):
            return bundled
    except Exception:
        pass

    return None


def check_ffmpeg_available() -> bool:
    """Kiểm tra xem FFmpeg đã sẵn sàng để sử dụng hay chưa."""
    return find_ffmpeg_executable() is not None


def open_camera_capture(camera_index: int) -> cv2.VideoCapture:
    """
    Mở camera theo backend tối ưu cho từng hệ điều hành để tránh treo/chậm.
    """
    cap: Optional[cv2.VideoCapture] = None
    if sys.platform.startswith("win"):
        cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    elif sys.platform == "darwin":
        cap = cv2.VideoCapture(camera_index, cv2.CAP_AVFOUNDATION)
    elif sys.platform.startswith("linux"):
        cap = cv2.VideoCapture(camera_index, cv2.CAP_V4L2)

    if cap is None or not cap.isOpened():
        if cap is not None:
            cap.release()
        cap = cv2.VideoCapture(camera_index)

    if cap.isOpened():
        try:
            # Giảm độ trễ khung hình và tăng tốc giải phóng thiết bị khi đóng/chuyển camera
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
    return cap


def _get_macos_avfoundation_cameras() -> Dict[int, str]:
    """
    Trên macOS, dùng FFmpeg AVFoundation để đọc đúng tên thật của từng camera
    (ví dụ: FaceTime HD Camera, USB Capture Card, Continuity Camera...)
    và loại bỏ các nguồn quay màn hình (Capture screen).
    """
    if sys.platform != "darwin":
        return {}

    ffmpeg_exe = find_ffmpeg_executable()
    if not ffmpeg_exe:
        return {}

    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-f", "avfoundation", "-list_devices", "true", "-i", ""],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    except Exception:
        return {}

    cameras: Dict[int, str] = {}
    in_video_section = False
    pattern = re.compile(r"\[(\d+)\]\s+(.+)$")

    for line in output.splitlines():
        if "AVFoundation video devices:" in line:
            in_video_section = True
            continue
        if "AVFoundation audio devices:" in line:
            break
        if not in_video_section:
            continue

        match = pattern.search(line.strip())
        if not match:
            continue

        idx = int(match.group(1))
        name = match.group(2).strip()
        # Bỏ qua thiết bị quay màn hình ảo của FFmpeg vì OpenCV không mở các chỉ số này như webcam
        if name.lower().startswith("capture screen"):
            continue
        cameras[idx] = name

    return cameras


def _probe_camera_with_warmup(idx: int, attempts: int = 12, delay: float = 0.04) -> bool:
    """
    Kiểm tra camera có mở được hay không kèm giai đoạn làm nóng (warm-up).
    Trên macOS (đặc biệt là FaceTime HD Camera của laptop), các lần cap.read() đầu tiên
    thường trả về False trong 0.2 - 0.5 giây trước khi cảm biến xuất khung hình đầu tiên.
    """
    cap = open_camera_capture(idx)
    if not cap.isOpened():
        cap.release()
        return False

    try:
        for _ in range(attempts):
            ret, frame = cap.read()
            if ret and frame is not None and frame.size > 0:
                return True
            time.sleep(delay)
        return False
    finally:
        cap.release()


def list_cameras(max_indices: int = 6) -> List[CameraDevice]:
    """
    Quét danh sách các thiết bị Camera khả dụng (Camera laptop, Webcam USB, Capture Card).
    Hiển thị kèm tên thật của thiết bị trên macOS để dễ chọn chính xác.
    """
    avf_names = _get_macos_avfoundation_cameras()

    # Nếu macOS AVFoundation đã liệt kê được thiết bị thật, ưu tiên dùng ngay danh sách này
    # (OpenCV trên macOS ánh xạ đúng theo thứ tự các video device không phải Capture screen)
    if avf_names:
        devices: List[CameraDevice] = []
        for cv_idx, (_, cam_name) in enumerate(sorted(avf_names.items())):
            devices.append(CameraDevice(index=cv_idx, name=cam_name))
        return devices

    # Dự phòng đa nền tảng (Windows / Linux / khi không lấy được danh sách AVFoundation)
    available: List[CameraDevice] = []
    for idx in range(max_indices):
        if _probe_camera_with_warmup(idx):
            available.append(CameraDevice(index=idx, name=f"Camera {idx}"))

    # Nếu chưa thấy thiết bị nào trên macOS (ví dụ đang chờ cấp quyền), vẫn cho phép thử Camera 0
    if not available and sys.platform == "darwin":
        cap = open_camera_capture(0)
        if cap.isOpened():
            available.append(CameraDevice(index=0, name="Camera mặc định (Laptop)"))
            cap.release()

    return available


def list_microphones() -> List[AudioDevice]:
    """
    Liệt kê tất cả các thiết bị micro thu âm đầu vào thông qua sounddevice.
    """
    devices: List[AudioDevice] = []
    try:
        all_devs = sd.query_devices()
        for idx, dev in enumerate(all_devs):
            max_in = int(dev.get("max_input_channels", 0))
            if max_in > 0:
                sr = int(dev.get("default_samplerate", 44100))
                channels = min(max_in, 2)
                devices.append(
                    AudioDevice(
                        index=idx,
                        name=f"[{idx}] {dev['name']}",
                        channels=channels,
                        samplerate=sr,
                    )
                )
    except Exception:
        pass

    devices.append(AudioDevice(index=None, name="Không thu âm (Chỉ quay hình)", channels=0, samplerate=44100))
    return devices


class AVRecorder:
    """
    Bộ ghi hình & thu âm đồng bộ thời gian thực (CFR pacing) nhằm chống lệch tiếng (out-of-sync),
    sau đó tự động phát hiện viền đen và xuất file .mp4 hoàn chỉnh qua FFmpeg.
    """

    def __init__(
        self,
        output_path: str,
        frame_size: Tuple[int, int],
        target_fps: float = 30.0,
        audio_device: Optional[AudioDevice] = None,
        auto_crop: bool = True,
        black_threshold: int = 12,
        crop_trim: int = 6,
        enhance: bool = True,
        enhance_alpha: float = 1.08,
        enhance_beta: float = 8.0,
    ) -> None:
        self.output_path = output_path
        self.frame_size = frame_size  # (width, height)
        self.target_fps = max(10.0, min(float(target_fps), 60.0))
        self.audio_device = audio_device
        self.auto_crop = auto_crop
        self.black_threshold = black_threshold
        self.crop_trim = int(crop_trim)
        self.enhance = enhance
        self.enhance_alpha = float(enhance_alpha)
        self.enhance_beta = float(enhance_beta)

        self._ffmpeg_exe = find_ffmpeg_executable()
        self._temp_dir = tempfile.mkdtemp(prefix="autocrop_rec_")
        self._temp_video_path = os.path.join(self._temp_dir, "raw_video.mp4")
        self._temp_audio_path = os.path.join(self._temp_dir, "raw_audio.wav")

        self._video_queue: "queue.Queue[Optional[Tuple[float, np.ndarray]]]" = queue.Queue(maxsize=120)
        self._audio_queue: "queue.Queue[Optional[bytes]]" = queue.Queue(maxsize=300)

        self._stop_event = threading.Event()
        self._is_recording = False
        self._start_time: float = 0.0
        self._frames_written: int = 0
        self._has_audio: bool = False
        self._writer_error: Optional[str] = None

        self._video_thread: Optional[threading.Thread] = None
        self._audio_writer_thread: Optional[threading.Thread] = None
        self._audio_stream: Optional[sd.InputStream] = None

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def elapsed_seconds(self) -> float:
        if not self._is_recording or self._start_time <= 0:
            return 0.0
        return max(0.0, time.perf_counter() - self._start_time)

    def start(self) -> None:
        """Khởi động đồng thời luồng ghi video và luồng thu âm thanh."""
        self._ffmpeg_exe = find_ffmpeg_executable()
        if not self._ffmpeg_exe:
            self._cleanup_temp()
            raise RuntimeError(
                "Không tìm thấy FFmpeg.\n"
                "Hãy chạy `pip install imageio-ffmpeg` trong .venv hoặc cài `brew install ffmpeg`."
            )

        self._stop_event.clear()
        self._frames_written = 0
        self._writer_error = None

        # 1. Chuẩn bị và mở micro TRƯỚC để loại bỏ độ trễ khởi tạo PortAudio
        if self.audio_device is not None and self.audio_device.index is not None:
            self._start_audio_capture(self.audio_device)

        # 2. Thiết lập mốc đồng bộ chung t0 và bật cờ ghi đồng thời cho cả Video & Audio
        self._start_time = time.perf_counter()
        self._is_recording = True

        # 3. Khởi chạy luồng ghi file video tạm
        self._video_thread = threading.Thread(
            target=self._video_writer_loop,
            name="VideoWriterThread",
            daemon=True,
        )
        self._video_thread.start()

    def _start_audio_capture(self, dev: AudioDevice) -> None:
        """Mở luồng thu âm từ sounddevice và luồng nền ghi file WAV."""
        samplerate = dev.samplerate or 44100
        channels = max(1, dev.channels)

        def audio_callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            if not self._is_recording:
                return
            try:
                self._audio_queue.put_nowait(indata.copy().tobytes())
            except queue.Full:
                pass

        try:
            self._audio_stream = sd.InputStream(
                device=dev.index,
                samplerate=samplerate,
                channels=channels,
                dtype="int16",
                callback=audio_callback,
            )
            self._audio_writer_thread = threading.Thread(
                target=self._audio_writer_loop,
                args=(channels, samplerate),
                name="AudioWriterThread",
                daemon=True,
            )
            self._audio_writer_thread.start()
            self._audio_stream.start()
            self._has_audio = True
        except Exception as exc:
            self._has_audio = False
            self._audio_stream = None
            print(f"[Cảnh báo] Không thể mở micro '{dev.name}': {exc}")

    def push_frame(self, frame: np.ndarray) -> None:
        """Đẩy khung hình mới từ camera vào hàng đợi ghi video kèm timestamp chính xác."""
        if not self._is_recording:
            return
        ts = time.perf_counter()
        try:
            self._video_queue.put_nowait((ts, frame.copy()))
        except queue.Full:
            pass

    def _open_temp_video_writer(self, width: int, height: int) -> Optional[cv2.VideoWriter]:
        """Thử lần lượt các codec phổ biến tương thích tốt nhất với macOS, Windows và Linux."""
        candidates = [
            ("mp4v", "raw_video.mp4"),
            ("MJPG", "raw_video.avi"),
            ("XVID", "raw_video.avi"),
        ]
        for fourcc_str, filename in candidates:
            path = os.path.join(self._temp_dir, filename)
            fourcc = cv2.VideoWriter_fourcc(*fourcc_str)
            writer = cv2.VideoWriter(path, fourcc, self.target_fps, (width, height))
            if writer.isOpened():
                self._temp_video_path = path
                return writer
            writer.release()
        return None

    def _video_writer_loop(self) -> None:
        """
        Ghi khung hình theo cơ chế Constant Frame Rate (CFR) bám sát đồng hồ thực
        để thời lượng video khớp tuyệt đối với luồng âm thanh WAV.
        """
        width, height = self.frame_size
        writer = self._open_temp_video_writer(width, height)
        if writer is None:
            self._writer_error = "Không thể khởi tạo OpenCV VideoWriter cho file video tạm."
            return

        last_frame: Optional[np.ndarray] = None

        try:
            while True:
                item = self._video_queue.get()
                if item is None:
                    break

                ts, frame = item
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                last_frame = frame

                elapsed = max(0.0, ts - self._start_time)
                expected_count = int(elapsed * self.target_fps) + 1

                if expected_count > self._frames_written:
                    max_fill = max(15, int(self.target_fps * 2))
                    frames_to_write = min(expected_count - self._frames_written, max_fill)
                    for _ in range(frames_to_write):
                        writer.write(last_frame)
                        self._frames_written += 1
        finally:
            writer.release()

    def _audio_writer_loop(self, channels: int, samplerate: int) -> None:
        """Ghi liên tục các gói PCM 16-bit vào file WAV tạm."""
        with wave.open(self._temp_audio_path, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(samplerate)
            while True:
                chunk = self._audio_queue.get()
                if chunk is None:
                    break
                wf.writeframes(chunk)

    def stop_and_finalize(
        self,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> RecordingResult:
        """
        Dừng quay, đóng các tệp tạm, phân tích cắt viền đen (nếu bật) và chạy FFmpeg
        để ghép hình + tiếng thành file .mp4 hoàn chỉnh.
        """
        self._is_recording = False
        self._stop_event.set()
        total_duration = max(0.0, time.perf_counter() - self._start_time)

        def report(msg: str) -> None:
            if progress_callback:
                progress_callback(msg)

        try:
            report("Đang hoàn tất ghi dữ liệu hình ảnh & âm thanh...")

            if self._audio_stream is not None:
                try:
                    self._audio_stream.stop()
                    self._audio_stream.close()
                except Exception:
                    pass
                self._audio_stream = None

            if self._audio_writer_thread is not None:
                self._audio_queue.put(None)
                self._audio_writer_thread.join(timeout=5.0)
                self._audio_writer_thread = None

            if self._video_thread is not None:
                self._video_queue.put(None)
                self._video_thread.join(timeout=10.0)
                self._video_thread = None

            if self._writer_error:
                raise RuntimeError(self._writer_error)

            if not os.path.exists(self._temp_video_path) or self._frames_written == 0:
                raise RuntimeError("Không có khung hình video nào được ghi lại.")

            crop_box: Optional[CropBox] = None
            if self.auto_crop:
                report("Đang phân tích khung hình mẫu để phát hiện viền đen...")
                crop_box = detect_video_crop_box(
                    self._temp_video_path,
                    threshold=self.black_threshold,
                    trim=self.crop_trim,
                )

            report("Đang ghép âm thanh & xuất file MP4 bằng FFmpeg...")
            audio_ready = (
                self._has_audio
                and os.path.exists(self._temp_audio_path)
                and os.path.getsize(self._temp_audio_path) > 44
            )
            self._mux_with_ffmpeg(crop_box=crop_box, include_audio=audio_ready)

            return RecordingResult(
                output_path=self.output_path,
                duration_sec=total_duration,
                crop_box=crop_box,
                had_audio=audio_ready,
            )
        finally:
            self._cleanup_temp()

    def _mux_with_ffmpeg(self, crop_box: Optional[CropBox], include_audio: bool) -> None:
        """Gọi FFmpeg qua subprocess để cắt viền đen và ghép (mux) thành file .mp4 chuẩn."""
        ffmpeg_exe = self._ffmpeg_exe or find_ffmpeg_executable()
        if not ffmpeg_exe:
            raise RuntimeError("Không tìm thấy FFmpeg để xuất file MP4.")

        Path(self.output_path).parent.mkdir(parents=True, exist_ok=True)

        cmd = [ffmpeg_exe, "-y", "-i", self._temp_video_path]

        if include_audio:
            cmd.extend(["-i", self._temp_audio_path])

        vf_filters: List[str] = []
        if crop_box is not None and crop_box.is_cropped:
            vf_filters.append(crop_box.to_ffmpeg_filter())
        else:
            vf_filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")

        # Áp dụng tăng sáng/tương phản & tăng nét SAU khi đã cắt viền đen
        if self.enhance:
            vf_filters.extend(
                build_ffmpeg_enhance_filters(
                    alpha=self.enhance_alpha,
                    beta=self.enhance_beta,
                    sharpen=True,
                )
            )

        cmd.extend(["-vf", ",".join(vf_filters)])

        cmd.extend([
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
        ])

        if include_audio:
            cmd.extend([
                "-c:a", "aac",
                "-b:a", "192k",
                "-af", "aresample=async=1:first_pts=0",
                "-shortest",
            ])

        cmd.extend(["-movflags", "+faststart", self.output_path])

        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0

        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=creation_flags,
        )

        if proc.returncode != 0:
            err_tail = "\n".join(proc.stderr.splitlines()[-10:])
            raise RuntimeError(f"FFmpeg xử lý thất bại (mã lỗi {proc.returncode}):\n{err_tail}")

    def _cleanup_temp(self) -> None:
        """Xóa sạch thư mục tạm sau khi xuất video."""
        try:
            shutil.rmtree(self._temp_dir, ignore_errors=True)
        except Exception:
            pass
