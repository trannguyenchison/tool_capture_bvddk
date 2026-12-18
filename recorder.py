"""
Module quản lý thiết bị Camera/Micro, ghi hình đồng bộ hình-tiếng (A/V Sync),
tự động cắt thành nhiều file nhỏ liên tục (mặc định mỗi file 2 phút = 120 giây)
và xử lý hậu kỳ cắt viền đen + chỉnh màu + tăng nét + ghép MP4 bằng FFmpeg.
"""

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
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

from autocrop import (
    ColorSettings,
    CropBox,
    OverlayInfo,
    build_ffmpeg_color_filters,
    build_ffmpeg_enhance_filters,
    detect_video_crop_box,
    write_clock_overlay_rawvideo,
)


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
class SegmentResult:
    """Kết quả xuất của một phân đoạn video MP4."""

    part_number: int
    output_path: str
    duration_sec: float
    crop_box: Optional[CropBox]
    had_audio: bool


@dataclass
class RecordingResult:
    """Kết quả tổng hợp sau khi kết thúc toàn bộ phiên quay (1 hoặc nhiều file 2 phút)."""

    output_paths: List[str] = field(default_factory=list)
    segments: List[SegmentResult] = field(default_factory=list)
    total_duration_sec: float = 0.0
    had_audio: bool = False

    @property
    def output_path(self) -> str:
        return self.output_paths[-1] if self.output_paths else ""

    @property
    def duration_sec(self) -> float:
        return self.total_duration_sec

    @property
    def crop_box(self) -> Optional[CropBox]:
        return self.segments[-1].crop_box if self.segments else None


def find_ffmpeg_executable() -> Optional[str]:
    """
    Tìm đường dẫn thực thi FFmpeg theo thứ tự ưu tiên:
    1. Biến môi trường PATH của hệ thống.
    2. Các đường dẫn phổ biến của Homebrew trên macOS / Linux.
    3. Bản FFmpeg đi kèm thư viện Python `imageio-ffmpeg`.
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
    """Mở camera theo backend tối ưu cho từng hệ điều hành để tránh treo/chậm."""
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
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
    return cap


def _get_macos_avfoundation_cameras() -> Dict[int, str]:
    """Trên macOS, đọc tên thật của từng camera qua FFmpeg AVFoundation."""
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
        if name.lower().startswith("capture screen"):
            continue
        cameras[idx] = name

    return cameras


def _probe_camera_with_warmup(idx: int, attempts: int = 12, delay: float = 0.04) -> bool:
    """Kiểm tra camera có mở được hay không kèm giai đoạn warm-up."""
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
    """Quét danh sách các thiết bị Camera khả dụng (Camera laptop, Webcam USB, Capture Card)."""
    avf_names = _get_macos_avfoundation_cameras()

    if avf_names:
        devices: List[CameraDevice] = []
        for cv_idx, (_, cam_name) in enumerate(sorted(avf_names.items())):
            devices.append(CameraDevice(index=cv_idx, name=cam_name))
        return devices

    available: List[CameraDevice] = []
    for idx in range(max_indices):
        if _probe_camera_with_warmup(idx):
            available.append(CameraDevice(index=idx, name=f"Camera {idx}"))

    if not available and sys.platform == "darwin":
        cap = open_camera_capture(0)
        if cap.isOpened():
            available.append(CameraDevice(index=0, name="Camera mặc định (Laptop)"))
            cap.release()

    return available


def list_microphones() -> List[AudioDevice]:
    """Liệt kê tất cả các thiết bị micro thu âm đầu vào thông qua sounddevice."""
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


class _VideoSegment:
    """Một phân đoạn ghi hình + âm thanh độc lập (tối đa `segment_seconds` giây)."""

    def __init__(
        self,
        part_number: int,
        output_path: str,
        frame_size: Tuple[int, int],
        target_fps: float,
        has_audio: bool,
        audio_channels: int,
        audio_samplerate: int,
    ) -> None:
        self.part_number = part_number
        self.output_path = output_path
        self.frame_size = frame_size
        self.target_fps = target_fps
        self.has_audio = has_audio
        self.audio_channels = audio_channels
        self.audio_samplerate = audio_samplerate

        self.temp_dir = tempfile.mkdtemp(prefix=f"autocrop_p{part_number}_")
        self.temp_video_path = os.path.join(self.temp_dir, "raw_video.mp4")
        self.temp_audio_path = os.path.join(self.temp_dir, "raw_audio.wav")

        self.video_queue: "queue.Queue[Optional[Tuple[float, np.ndarray]]]" = queue.Queue(maxsize=120)
        self.audio_queue: "queue.Queue[Optional[bytes]]" = queue.Queue(maxsize=300)

        self.start_wall_time: datetime = datetime.now()
        self.start_time: float = time.perf_counter()
        self.end_time: float = self.start_time
        self.frames_written: int = 0
        self.writer_error: Optional[str] = None
        self.active: bool = True

        self._video_thread = threading.Thread(
            target=self._video_writer_loop,
            name=f"VideoWriterP{part_number}",
            daemon=True,
        )
        self._video_thread.start()

        self._audio_thread: Optional[threading.Thread] = None
        if has_audio:
            self._audio_thread = threading.Thread(
                target=self._audio_writer_loop,
                name=f"AudioWriterP{part_number}",
                daemon=True,
            )
            self._audio_thread.start()

    def _open_temp_video_writer(self, width: int, height: int) -> Optional[cv2.VideoWriter]:
        candidates = [
            ("mp4v", "raw_video.mp4"),
            ("MJPG", "raw_video.avi"),
            ("XVID", "raw_video.avi"),
        ]
        for fourcc_str, filename in candidates:
            path = os.path.join(self.temp_dir, filename)
            fourcc = cv2.VideoWriter_fourcc(*fourcc_str)
            writer = cv2.VideoWriter(path, fourcc, self.target_fps, (width, height))
            if writer.isOpened():
                self.temp_video_path = path
                return writer
            writer.release()
        return None

    def _video_writer_loop(self) -> None:
        width, height = self.frame_size
        writer = self._open_temp_video_writer(width, height)
        if writer is None:
            self.writer_error = "Không thể khởi tạo OpenCV VideoWriter cho file video tạm."
            return

        last_frame: Optional[np.ndarray] = None
        try:
            while True:
                item = self.video_queue.get()
                if item is None:
                    break

                ts, frame = item
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                last_frame = frame

                elapsed = max(0.0, ts - self.start_time)
                expected_count = int(elapsed * self.target_fps) + 1

                if expected_count > self.frames_written:
                    max_fill = max(15, int(self.target_fps * 2))
                    frames_to_write = min(expected_count - self.frames_written, max_fill)
                    for _ in range(frames_to_write):
                        writer.write(last_frame)
                        self.frames_written += 1
        finally:
            writer.release()

    def _audio_writer_loop(self) -> None:
        with wave.open(self.temp_audio_path, "wb") as wf:
            wf.setnchannels(self.audio_channels)
            wf.setsampwidth(2)
            wf.setframerate(self.audio_samplerate)
            while True:
                chunk = self.audio_queue.get()
                if chunk is None:
                    break
                wf.writeframes(chunk)

    def close_writers(self) -> float:
        """Đóng hàng đợi ghi video & audio tạm và trả về thời lượng đoạn này."""
        self.active = False
        self.end_time = time.perf_counter()

        self.video_queue.put(None)
        if self._audio_thread is not None:
            self.audio_queue.put(None)

        self._video_thread.join(timeout=10.0)
        if self._audio_thread is not None:
            self._audio_thread.join(timeout=5.0)

        return max(0.0, self.end_time - self.start_time)

    def cleanup_temp(self) -> None:
        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except Exception:
            pass


class AVRecorder:
    """
    Bộ ghi hình & thu âm đồng bộ thời gian thực (CFR pacing) hỗ trợ:
    - Tự động tách file liên tục mỗi `segment_seconds` giây (mặc định 120s = 2 phút)
      mà KHÔNG đóng/mở lại micro và KHÔNG rơi khung hình tại điểm chuyển đoạn.
    - Xử lý hậu kỳ từng đoạn 2 phút ngay trên luồng nền bằng FFmpeg:
      cắt viền đen -> chỉnh màu -> tăng sáng/tăng nét -> ghép hình & tiếng ra `.mp4`.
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
        enhance_alpha: float = 1.12,
        enhance_beta: float = 16.0,
        color_settings: Optional[ColorSettings] = None,
        overlay_info: Optional[OverlayInfo] = None,
        segment_seconds: float = 120.0,
        on_segment_saved: Optional[Callable[[SegmentResult], None]] = None,
    ) -> None:
        self.base_output_path = output_path
        self.frame_size = frame_size
        self.target_fps = max(10.0, min(float(target_fps), 30.0))
        self.audio_device = audio_device
        self.auto_crop = auto_crop
        self.black_threshold = black_threshold
        self.crop_trim = int(crop_trim)
        self.enhance = enhance
        self.enhance_alpha = float(enhance_alpha)
        self.enhance_beta = float(enhance_beta)
        self.color_settings = color_settings or ColorSettings()
        self.overlay_info = overlay_info
        self.segment_seconds = max(10.0, float(segment_seconds)) if segment_seconds > 0 else 0.0
        self.on_segment_saved = on_segment_saved

        self._ffmpeg_exe = find_ffmpeg_executable()
        self._is_recording = False
        self._session_start_time: float = 0.0

        self._has_audio: bool = False
        self._audio_channels: int = 1
        self._audio_samplerate: int = 44100
        self._audio_stream: Optional[sd.InputStream] = None

        self._segment_lock = threading.Lock()
        self._part_counter: int = 0
        self._active_segment: Optional[_VideoSegment] = None

        # Hàng đợi xử lý FFmpeg tuần tự 1 luồng để không chiếm hết CPU khi đang quay đoạn tiếp theo
        self._export_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="FFmpegSegExport")
        self._export_futures: List[Future] = []
        self._completed_segments: List[SegmentResult] = []
        self._export_errors: List[str] = []

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def current_part(self) -> int:
        return max(1, self._part_counter)

    @property
    def elapsed_seconds(self) -> float:
        if not self._is_recording or self._session_start_time <= 0:
            return 0.0
        return max(0.0, time.perf_counter() - self._session_start_time)

    def _segment_path(self, part_number: int) -> str:
        """Tạo tên file cho từng đoạn 2 phút: video_YYYYMMDD_HHMMSS_part001.mp4, part002.mp4..."""
        p = Path(self.base_output_path)
        return str(p.with_name(f"{p.stem}_part{part_number:03d}{p.suffix}"))

    def start(self) -> None:
        """Khởi động micro liên tục và mở phân đoạn video đầu tiên."""
        self._ffmpeg_exe = find_ffmpeg_executable()
        if not self._ffmpeg_exe:
            raise RuntimeError(
                "Không tìm thấy FFmpeg.\n"
                "Hãy chạy `pip install imageio-ffmpeg` trong .venv hoặc cài FFmpeg."
            )

        # 1. Mở luồng micro duy nhất cho cả phiên quay (tránh lỗi mở lại thiết bị khi chuyển đoạn 2 phút)
        if self.audio_device is not None and self.audio_device.index is not None:
            self._start_audio_stream(self.audio_device)

        # 2. Mở phân đoạn đầu tiên
        self._session_start_time = time.perf_counter()
        self._part_counter = 1
        with self._segment_lock:
            self._active_segment = _VideoSegment(
                part_number=1,
                output_path=self._segment_path(1),
                frame_size=self.frame_size,
                target_fps=self.target_fps,
                has_audio=self._has_audio,
                audio_channels=self._audio_channels,
                audio_samplerate=self._audio_samplerate,
            )
            self._is_recording = True

    def _start_audio_stream(self, dev: AudioDevice) -> None:
        samplerate = dev.samplerate or 44100
        channels = max(1, dev.channels)
        self._audio_channels = channels
        self._audio_samplerate = samplerate

        def audio_callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            if not self._is_recording:
                return
            seg = self._active_segment
            if seg is None or not seg.active:
                return
            try:
                seg.audio_queue.put_nowait(indata.copy().tobytes())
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
            self._audio_stream.start()
            self._has_audio = True
        except Exception as exc:
            self._has_audio = False
            self._audio_stream = None
            print(f"[Cảnh báo] Không thể mở micro '{dev.name}': {exc}")

    def push_frame(self, frame: np.ndarray) -> None:
        """
        Đẩy khung hình mới từ camera vào phân đoạn hiện tại.
        Khi phân đoạn hiện tại đạt đủ `segment_seconds` (120 giây = 2 phút),
        tự động chuyển mượt sang phân đoạn mới và xuất file đoạn cũ ở luồng nền.
        """
        if not self._is_recording:
            return

        now = time.perf_counter()
        seg_to_finalize: Optional[_VideoSegment] = None

        with self._segment_lock:
            seg = self._active_segment
            if seg is None or not self._is_recording:
                return

            if self.segment_seconds > 0 and (now - seg.start_time) >= self.segment_seconds:
                seg_to_finalize = seg
                seg.active = False
                self._part_counter += 1
                new_seg = _VideoSegment(
                    part_number=self._part_counter,
                    output_path=self._segment_path(self._part_counter),
                    frame_size=self.frame_size,
                    target_fps=self.target_fps,
                    has_audio=self._has_audio,
                    audio_channels=self._audio_channels,
                    audio_samplerate=self._audio_samplerate,
                )
                self._active_segment = new_seg
                seg = new_seg

            try:
                seg.video_queue.put_nowait((now, frame.copy()))
            except queue.Full:
                pass

        if seg_to_finalize is not None:
            fut = self._export_pool.submit(self._finalize_segment, seg_to_finalize, True)
            self._export_futures.append(fut)

    def _finalize_segment(
        self,
        seg: _VideoSegment,
        notify_callback: bool,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Optional[SegmentResult]:
        """Đóng file tạm của 1 phân đoạn, cắt viền đen + chỉnh màu + tăng nét và xuất MP4."""
        def report(msg: str) -> None:
            if progress_callback:
                progress_callback(msg)

        try:
            duration = seg.close_writers()
            if seg.writer_error:
                raise RuntimeError(seg.writer_error)
            if not os.path.exists(seg.temp_video_path) or seg.frames_written == 0:
                return None

            crop_box: Optional[CropBox] = None
            if self.auto_crop:
                report(f"Đang phân tích viền đen (Phần {seg.part_number})...")
                crop_box = detect_video_crop_box(
                    seg.temp_video_path,
                    threshold=self.black_threshold,
                    trim=self.crop_trim,
                )

            report(f"Đang xuất MP4 bằng FFmpeg (Phần {seg.part_number})...")
            audio_ready = (
                seg.has_audio
                and os.path.exists(seg.temp_audio_path)
                and os.path.getsize(seg.temp_audio_path) > 44
            )
            self._mux_with_ffmpeg(
                seg=seg,
                crop_box=crop_box,
                include_audio=audio_ready,
                duration_sec=max(duration, seg.frames_written / max(1.0, seg.target_fps)),
            )

            result = SegmentResult(
                part_number=seg.part_number,
                output_path=seg.output_path,
                duration_sec=duration,
                crop_box=crop_box,
                had_audio=audio_ready,
            )
            self._completed_segments.append(result)
            if notify_callback and self.on_segment_saved is not None:
                try:
                    self.on_segment_saved(result)
                except Exception:
                    pass
            return result
        except Exception as exc:
            self._export_errors.append(f"Phần {seg.part_number}: {exc}")
            raise
        finally:
            seg.cleanup_temp()

    def stop_and_finalize(
        self,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> RecordingResult:
        """
        Dừng quay, đóng micro, hoàn tất đoạn video cuối cùng và chờ các đoạn trước xuất xong.
        """
        total_duration = max(0.0, time.perf_counter() - self._session_start_time)

        with self._segment_lock:
            self._is_recording = False
            last_seg = self._active_segment
            self._active_segment = None
            if last_seg is not None:
                last_seg.active = False

        if self._audio_stream is not None:
            try:
                self._audio_stream.stop()
                self._audio_stream.close()
            except Exception:
                pass
            self._audio_stream = None

        if last_seg is not None:
            fut = self._export_pool.submit(
                self._finalize_segment,
                last_seg,
                False,
                progress_callback,
            )
            self._export_futures.append(fut)

        # Chờ toàn bộ các phân đoạn 2 phút xuất MP4 xong
        for fut in self._export_futures:
            fut.result()

        self._export_pool.shutdown(wait=True)

        segments = sorted(self._completed_segments, key=lambda s: s.part_number)
        if not segments:
            raise RuntimeError("Không có khung hình video nào được ghi lại.")

        # Nếu cả phiên quay chỉ có duy nhất 1 đoạn (< 2 phút), bỏ hậu tố _part001 cho tên file gọn đẹp
        if len(segments) == 1:
            only = segments[0]
            if only.output_path != self.base_output_path and os.path.exists(only.output_path):
                try:
                    os.replace(only.output_path, self.base_output_path)
                    only.output_path = self.base_output_path
                except OSError:
                    pass

        return RecordingResult(
            output_paths=[s.output_path for s in segments],
            segments=segments,
            total_duration_sec=total_duration,
            had_audio=any(s.had_audio for s in segments),
        )

    def _mux_with_ffmpeg(
        self,
        seg: _VideoSegment,
        crop_box: Optional[CropBox],
        include_audio: bool,
        duration_sec: float = 0.0,
    ) -> None:
        """Gọi FFmpeg qua subprocess để cắt viền đen + chỉnh màu + tăng nét + ghép âm thanh thành MP4."""
        ffmpeg_exe = self._ffmpeg_exe or find_ffmpeg_executable()
        if not ffmpeg_exe:
            raise RuntimeError("Không tìm thấy FFmpeg để xuất file MP4.")

        Path(seg.output_path).parent.mkdir(parents=True, exist_ok=True)

        cmd = [ffmpeg_exe, "-y", "-i", seg.temp_video_path]
        if include_audio:
            cmd.extend(["-i", seg.temp_audio_path])

        vf_filters: List[str] = []
        if crop_box is not None and crop_box.is_cropped:
            vf_filters.append(crop_box.to_ffmpeg_filter())
            out_w, out_h = crop_box.width, crop_box.height
        else:
            vf_filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
            out_w = max(2, (seg.frame_size[0] // 2) * 2)
            out_h = max(2, (seg.frame_size[1] // 2) * 2)

        # 1. Chỉnh màu sắc theo thanh trượt của người dùng
        vf_filters.extend(build_ffmpeg_color_filters(self.color_settings))

        # 2. Tăng sáng & tăng độ nét (nếu bật)
        if self.enhance:
            vf_filters.extend(
                build_ffmpeg_enhance_filters(
                    alpha=self.enhance_alpha,
                    beta=self.enhance_beta,
                    sharpen=True,
                )
            )

        # 3. Gắn đồng hồ chạy theo từng giây (phía trên tên bác sĩ) + thông tin bác sĩ/bệnh nhân ở góc trên trái
        overlay_raw_path = os.path.join(seg.temp_dir, "info_overlay_1fps.rgba")
        overlay_size = write_clock_overlay_rawvideo(
            self.overlay_info,
            overlay_raw_path,
            start_wall_time=seg.start_wall_time,
            duration_sec=duration_sec,
            frame_height=out_h,
            max_width=max(64, out_w - 16),
        )
        has_overlay = overlay_size is not None

        if has_overlay and overlay_size is not None:
            ov_w, ov_h = overlay_size
            overlay_idx = 2 if include_audio else 1
            cmd.extend([
                "-f", "rawvideo",
                "-pix_fmt", "rgba",
                "-s", f"{ov_w}x{ov_h}",
                "-r", "1",
                "-i", overlay_raw_path,
            ])
            if include_audio:
                filter_complex = (
                    f"[0:v]{','.join(vf_filters)}[vbase];"
                    f"[vbase][{overlay_idx}:v]overlay=8:8:format=auto:eof_action=repeat[vout];"
                    f"[1:a]aresample=async=1:first_pts=0[aout]"
                )
                cmd.extend(["-filter_complex", filter_complex, "-map", "[vout]", "-map", "[aout]"])
            else:
                filter_complex = (
                    f"[0:v]{','.join(vf_filters)}[vbase];"
                    f"[vbase][{overlay_idx}:v]overlay=8:8:format=auto:eof_action=repeat[vout]"
                )
                cmd.extend(["-filter_complex", filter_complex, "-map", "[vout]"])
        else:
            cmd.extend(["-vf", ",".join(vf_filters)])

        cmd.extend([
            "-c:v", "libx264",
            "-preset", "faster",
            "-crf", "25",
            "-maxrate", "2200k",
            "-bufsize", "4400k",
            "-pix_fmt", "yuv420p",
        ])

        if include_audio:
            cmd.extend([
                "-c:a", "aac",
                "-b:a", "96k",
            ])
            if not has_overlay:
                cmd.extend(["-af", "aresample=async=1:first_pts=0"])
            cmd.append("-shortest")

        cmd.extend(["-movflags", "+faststart", seg.output_path])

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
