# HƯỚNG DẪN SỬ DỤNG PHẦN MỀM CHỤP ẢNH & QUAY VIDEO Y KHOA
**Đơn vị:** Phòng khám Đa khoa Trung Cang  
**Hỗ trợ kỹ thuật (IT):** Mr. Sơn (`0973 003 173`) – Mr. Thành (`0907 87 2255`)

---

## 1. Giới thiệu tổng quan
Phần mềm **TrungCang_Capture (Auto-Crop Capture Studio)** hỗ trợ bác sĩ và kỹ thuật viên:
- Xem trực tiếp hình ảnh từ **Capture Card / Máy nội soi / Máy siêu âm / Camera** với độ trễ thấp.
- **Chụp ảnh tức thì** bằng nút bấm, phím tắt bàn phím hoặc bàn đạp chân (Foot Pedal) — ngay cả khi đang quay video.
- **Phản hồi khi chụp ảnh thành công:** màn hình nhá sáng trắng + phát âm thanh giọng nói **"Okê"** để bác sĩ nhận biết ngay mà không cần nhìn sát màn hình.
- **Tự động cắt viền thừa** quanh khung hình nội soi/siêu âm và **tăng độ sáng / độ sắc nét**.
- **Quay video liên tục:** tự động tách thành từng file **2 phút/file** không bị ngắt quãng, tránh mất dữ liệu khi quay ca dài.
- **Tự động ghi nhớ cấu hình:** mọi thiết lập (Camera, Micro, thư mục lưu, phím tắt, màu sắc) đều được tự động lưu lại cho các lần mở máy sau.

---

## 2. Khởi động phần mềm
- **Trên máy trạm Windows (bản đóng gói `.exe`):** Mở thư mục `TrungCang_Capture` và nhấp đúp vào **`TrungCang_Capture.exe`** (hoặc biểu tượng ngoài màn hình Desktop).
- **Chạy từ mã nguồn Python:**
  ```bash
  python main.py
  ```

---

## 3. Thiết lập thiết bị ban đầu (Bảng điều khiển bên phải)

1. **Chọn Camera / Capture Card:**
   - Bấm vào ô **Camera / Capture Card** để chọn đúng thiết bị thu hình (ví dụ: `[0] USB Video` hoặc `[1] Capture Card`).
   - Nếu vừa cắm dây thiết bị mới, bấm nút **`↻ Quét lại`** ở góc trên Bảng Điều Khiển.
2. **Chọn Độ phân giải:**
   - Chọn **`Auto`** (khuyên dùng để lấy chuẩn gốc của máy), hoặc chọn **`1080p`**, **`720p`**, **`480p`**.
3. **Chọn Micro thu âm (khi quay video):**
   - Chọn Micro muốn thu tiếng bác sĩ hoặc chọn **`Không thu âm (Mute)`** nếu chỉ cần quay hình.
4. **Chọn Định dạng ảnh & Thư mục lưu:**
   - **Định dạng ảnh:** chọn **`JPG`** (nhẹ, chất lượng 100%) hoặc **`PNG`** (không nén).
   - **Thư mục lưu:** bấm nút **`📁 Thư mục`** để chọn nơi lưu ảnh chụp và video trên máy tính (mặc định lưu tại `Videos\TrungCang_Capture`).

---

## 4. Cài đặt Tự động cắt viền & Tăng nét
Trong khung màu xanh lá bên cột phải:
- **Công tắc `Tự động cắt viền`:**
  - Khi **Bật**: phần mềm tự động nhận diện vùng hình ảnh thực tế và cắt bỏ toàn bộ phần viền thừa xung quanh cho cả ảnh chụp và video.
  - **Thanh trượt `Ngưỡng đen (Threshold)` (5 – 50):** mặc định là **`12`**. Nếu viền xung quanh hơi xám và chưa cắt hết, kéo tăng nhẹ lên `15 – 25`.
- **Công tắc `Tăng sáng & Tăng nét`:**
  - Khi **Bật**: tự động làm rõ chi tiết mô/niêm mạc và tăng nhẹ độ sáng cho hình ảnh xuất ra.

---

## 5. Điều chỉnh màu sắc trực tiếp & Khóa màu
Ngay bên dưới khung xem trước (Live Preview) có 4 thanh trượt chỉnh màu theo thời gian thực:
1. **Độ sáng (`-50` đến `+50`):** tăng/giảm độ sáng tổng thể.
2. **Tương phản (`0.50` đến `1.80`):** làm rõ độ tách bạch sáng/tối.
3. **Bão hòa màu (`0.00` đến `2.00`):** tăng/giảm độ đậm đà của màu sắc.
4. **Tông Đỏ/Xanh (`-30` đến `+30`):** kéo sang phải (`+`) để ấm/hồng hơn, kéo sang trái (`-`) để lạnh/xanh hơn.

- **Nút `🔓 Khóa màu` / `🔒 Đã khóa`:** Sau khi chỉnh màu ưng ý, bấm vào nút này để **khóa cứng 4 thanh trượt**, tránh trường hợp vô tình chạm chuột làm lệch màu trong lúc khám.
- **Nút `↺ Mặc định`:** Đưa toàn bộ màu sắc về trạng thái gốc ban đầu (chỉ bấm được khi đang mở khóa).

---

## 6. Cách Chụp Ảnh & Đổi Phím Tắt (hoặc Bàn đạp chân)

### A. Chụp ảnh
- **Cách 1:** Bấm nút màu xanh lá **`📷 Chụp ảnh [F2]`** trên giao diện.
- **Cách 2:** Nhấn phím tắt trên bàn phím (mặc định là **`F2`**) hoặc đạp **Bàn đạp chân (Foot Pedal)** đã gán phím.
- **Dấu hiệu chụp thành công:**
  1. Toàn bộ cửa sổ **nhá sáng trắng** trong tích tắc.
  2. Loa phát âm thanh **"Okê"** ngay khi ảnh đã được cắt viền và lưu vào ổ cứng.
  3. Góc trên khung hình hiển thị thông báo: `📸 Đã chụp: snapshot_YYYYMMDD_001.jpg (...)`.
- *Lưu ý:* Tên file ảnh được đánh số thứ tự tự động tăng dần theo từng ngày (`snapshot_20261129_001.jpg`, `002.jpg`, ...).

### B. Đổi phím tắt chụp ảnh
1. Bấm nút **`⌨ Đổi phím`** trong mục **Phím tắt chụp**.
2. Nhấn phím bất kỳ trên bàn phím (ví dụ: `Space`, `F1`–`F12`, `Enter`...) hoặc đạp bàn đạp chân USB.
3. Phần mềm tự động lưu phím mới (nhấn `Esc` nếu muốn hủy thao tác đổi phím).

---

## 7. Cách Quay Video (Tự động tách 2 phút/file & Chụp ảnh khi đang quay)

1. **Bắt đầu quay:**
   - Bấm nút màu xanh dương **`⏺ Bắt đầu quay (Tách 2 phút/file)`**.
   - Góc trên bên trái màn hình sẽ chuyển sang đồng hồ đỏ: `● ĐANG QUAY 00:00:15 (Phần 1)`.
2. **Chụp ảnh ngay trong lúc đang quay:**
   - Trong khi đang quay video, bác sĩ vẫn có thể nhấn phím tắt (`F2`) hoặc bấm **`📷 Chụp ảnh`** bất kỳ lúc nào.
   - Ảnh sẽ được cắt viền, lưu riêng và phát tiếng **"Okê"** mà **không làm gián đoạn video đang quay**.
3. **Tự động tách file mỗi 2 phút:**
   - Khi quay liên tục quá 2 phút, phần mềm tự động đóng gói và lưu ngầm `Phần 1`, đồng thời chuyển sang `Phần 2`, `Phần 3`... liên tục không mất khung hình nào.
4. **Dừng quay:**
   - Bấm nút màu đỏ **`⏹ Dừng quay (Stop)`**.
   - Chờ vài giây để phần mềm hoàn tất cắt viền & xuất file `.mp4` chuẩn (`video_YYYYMMDD_HHMMSS.mp4`).

---

## 8. Xử lý sự cố thường gặp

| Tình huống | Cách khắc phục |
| :--- | :--- |
| **Báo "Không tìm thấy camera"** | Kiểm tra dây cáp USB của Capture Card / Camera, sau đó bấm nút **`↻ Quét lại`**. |
| **Chụp ảnh không nghe tiếng "Okê"** | Kiểm tra loa máy tính có đang bị tắt tiếng (Mute) hoặc âm lượng = 0 trên Windows hay không. |
| **Không kéo được thanh chỉnh màu** | Thanh màu đang ở chế độ **`🔒 Đã khóa`**. Bấm vào nút **`🔒 Đã khóa`** và chọn **Yes** để mở khóa. |
| **Muốn xem lại ảnh/video đã chụp** | Mở thư mục đã chọn ở mục **`📁 Thư mục`** (mặc định là `C:\Users\<Tên_Máy>\Videos\TrungCang_Capture`). |

---
*Mọi yêu cầu hỗ trợ kỹ thuật vui lòng liên hệ IT Phòng khám Đa khoa Trung Cang: **Mr. Sơn (0973 003 173)** – **Mr. Thành (0907 87 2255)**.*
