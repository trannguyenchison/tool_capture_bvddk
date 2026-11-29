# Auto-Crop Video & Snapshot Studio

Ứng dụng Desktop bằng Python hỗ trợ **Live Preview**, **Chụp ảnh (hỗ trợ phím tắt cấu hình được & chụp ngay khi đang quay video)**, **Quay video có thu âm thanh đồng bộ (A/V Sync)** và **Tự động cắt bỏ viền đen (Letterbox / Pillarbox)** bằng OpenCV, NumPy, sounddevice và FFmpeg.

## Cấu trúc mã nguồn

- `main.py`: Giao diện hiện đại (`CustomTkinter`), hiển thị Live Preview, cấu hình phím tắt chụp ảnh (lưu vào `settings.json`), cho phép chụp ảnh kể cả khi đang quay video.
- `recorder.py`: Phát hiện đúng tên thiết bị camera trên macOS (FaceTime HD / Capture Card), tự động tìm FFmpeg (hệ thống hoặc `imageio-ffmpeg`), ghi hình đồng bộ trục thời gian thực (CFR pacing) + thu âm PCM 16-bit qua `sounddevice` + ghép file & cắt viền đen bằng `FFmpeg`.
- `autocrop.py`: Thuật toán phát hiện vùng nội dung thực tế chống nhiễu hạt và tự động cắt viền đen cho cả ảnh tĩnh và video (đảm bảo kích thước chẵn cho H.264 `yuv420p`).
- `requirements.txt`: Danh sách các thư viện Python cần thiết (đã kèm `imageio-ffmpeg`).

---

## 1. Cài đặt thư viện Python

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Thư viện `imageio-ffmpeg` đã đi kèm sẵn bản thực thi FFmpeg nên bạn **không cần cài FFmpeg thủ công** vẫn quay và xuất `.mp4` được ngay.

*(Tùy chọn: nếu muốn cài thêm FFmpeg toàn hệ thống trên macOS, có thể chạy `brew install ffmpeg`).*

---

## 2. Chạy ứng dụng

```bash
source .venv/bin/activate
python main.py
```

### Tính năng nổi bật
- **Chọn đúng camera laptop / Capture Card**: Hiển thị tên thiết bị thật trên macOS (ví dụ `[0] FaceTime HD Camera`).
- **Phím tắt chụp ảnh tùy chỉnh**: Mặc định là `F2`, bấm nút **⌨ Đổi phím** để gán phím bất kỳ (`Space`, `F1`–`F12`, `s`, `Cmd+S`, ...). Tự động lưu lại cho các lần mở sau.
- **Chụp ảnh trong lúc quay video**: Bấm nút **Chụp ảnh** hoặc nhấn phím tắt bất kỳ lúc nào đang quay — ảnh sẽ được lưu song song kèm cắt viền đen mà không làm gián đoạn video.
