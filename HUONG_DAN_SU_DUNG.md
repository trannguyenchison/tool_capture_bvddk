# HƯỚNG DẪN SỬ DỤNG PHẦN MỀM CHỤP ẢNH & QUAY VIDEO Y KHOA
**Đơn vị:** Bệnh viện Đa khoa Kiên Giang  
**Thông tin liên hệ:** Trần Sơn - Phòng CNTT - BVĐK Kiên Giang

---

## 1. Giới thiệu tổng quan
Phần mềm **BVDK_KienGiang_Capture (Auto-Crop Capture Studio)** hỗ trợ bác sĩ và kỹ thuật viên:
- Xem trực tiếp hình ảnh từ **Capture Card / Máy nội soi / Máy siêu âm / Camera** với độ trễ thấp.
- **Mặc định chụp ảnh & quay video ở độ phân giải `480p`** (nhẹ, rõ nét, tối ưu lưu trữ; có thể chuyển sang `720p`, `1080p` hoặc `Auto` bất kỳ lúc nào).
- **Chụp ảnh tức thì** bằng nút bấm, phím tắt bàn phím hoặc bàn đạp chân (Foot Pedal) — ngay cả khi đang quay video.
- **Phản hồi khi chụp ảnh thành công:** màn hình nhá sáng trắng + phát tiếng **bíp bíp** để bác sĩ nhận biết ngay mà không cần nhìn sát màn hình.
- **Tự động cắt viền thừa** quanh khung hình nội soi/siêu âm và **tăng độ sáng / độ sắc nét**.
- **Quay video liên tục:** tùy chọn tự động tách file theo thời lượng **`1 phút`, `2 phút`, `3 phút` hoặc `5 phút`/file** không bị ngắt quãng, tránh mất dữ liệu khi quay ca dài.
- **Nhắc bíp mỗi 20 giây khi đang quay:** trong suốt thời gian quay video, phần mềm phát 1 tiếng bíp nhẹ mỗi **20 giây** để người dùng biết hệ thống vẫn đang ghi hình.
- **Tự động ghi nhớ cấu hình:** mọi thiết lập (Camera, Micro, độ phân giải, thời lượng file quay, thư mục lưu, phím tắt, màu sắc) đều được tự động lưu lại cho các lần mở máy sau.

---

## 2. Khởi động phần mềm
- **Trên máy trạm Windows (bản đóng gói `.exe`):** Mở thư mục `BVDK_KienGiang_Capture` và nhấp đúp vào **`BVDK_KienGiang_Capture.exe`** (hoặc biểu tượng ngoài màn hình Desktop).
- **Chạy từ mã nguồn Python:**
  ```bash
  python main.py
  ```

---

## 3. Thiết lập thiết bị ban đầu (Bảng điều khiển bên phải)

1. **Chọn Camera / Capture Card:**
   - Bấm vào ô **Camera / Capture Card** để chọn đúng thiết bị thu hình (ví dụ: `[0] USB Video` hoặc `[1] Capture Card`).
   - Nếu vừa cắm dây thiết bị mới, bấm nút **`↻ Quét lại`** ở góc trên Bảng Điều Khiển.
2. **Chọn Độ phân giải (Chụp & Quay):**
   - Mặc định phần mềm chọn sẵn **`480p`** cho cả chụp ảnh và quay video.
   - Có thể đổi nhanh sang **`720p`**, **`1080p`** hoặc **`Auto`** (chuẩn gốc của thiết bị).
3. **Chọn Micro thu âm (khi quay video):**
   - Chọn Micro muốn thu tiếng bác sĩ hoặc chọn **`Không thu âm (Chỉ quay hình)`** nếu chỉ cần quay hình.
4. **Chọn Thời lượng file quay:**
   - Chọn mức tự động tách file: **`1 phút`**, **`2 phút`** (mặc định), **`3 phút`** hoặc **`5 phút`**.
5. **Chọn Định dạng ảnh & Thư mục lưu:**
   - **Định dạng ảnh:** chọn **`JPG`** (nhẹ, chất lượng 100%) hoặc **`PNG`** (không nén).
   - **Thư mục lưu:** bấm nút **`📁 Thư mục`** để chọn nơi lưu ảnh chụp và video trên máy tính (mặc định lưu tại `Videos\BVDK_KienGiang_Capture`).

---

## 4. Cài đặt Tự động cắt viền & Tăng nét
Trong khung màu hồng nhạt bên cột phải:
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
- **Cách 1:** Bấm nút màu hồng **`📷 Chụp ảnh [F2]`** trên giao diện.
- **Cách 2:** Nhấn phím tắt trên bàn phím (mặc định là **`F2`**) hoặc đạp **Bàn đạp chân (Foot Pedal)** đã gán phím.
- **Dấu hiệu chụp thành công:**
  1. Toàn bộ cửa sổ **nhá sáng trắng** trong tích tắc.
  2. Loa phát âm thanh **bíp bíp** ngay khi ảnh đã được cắt viền và lưu vào ổ cứng.
  3. Góc trên khung hình hiển thị thông báo: `📸 Đã chụp: snapshot_YYYYMMDD_001.jpg (...)`.
- *Lưu ý:* Tên file ảnh được đánh số thứ tự tự động tăng dần theo từng ngày (`snapshot_20261204_001.jpg`, `002.jpg`, ...).

### B. Đổi phím tắt chụp ảnh
1. Bấm nút **`⌨ Đổi phím`** trong mục **Phím tắt chụp**.
2. Nhấn phím bất kỳ trên bàn phím (ví dụ: `Space`, `F1`–`F12`, `Enter`...) hoặc đạp bàn đạp chân USB.
3. Phần mềm tự động lưu phím mới (nhấn `Esc` nếu muốn hủy thao tác đổi phím).

---

## 7. Cách Quay Video (Tùy chỉnh 1/2/3/5 phút/file & Bíp nhắc mỗi 20 giây)

1. **Chọn thời lượng mỗi file:**
   - Trước khi quay, chọn **`1 phút`**, **`2 phút`**, **`3 phút`** hoặc **`5 phút`** ở mục **Thời lượng file quay**.
2. **Bắt đầu quay:**
   - Bấm nút màu xanh dương **`⏺ Bắt đầu quay (Tách X phút/file)`**.
   - Góc trên bên trái màn hình sẽ chuyển sang đồng hồ đỏ hồng: `● ĐANG QUAY 00:00:15 (Phần 1)`.
   - Cứ mỗi **20 giây**, phần mềm sẽ phát một tiếng **bíp nhẹ** để nhắc người dùng biết quá trình quay vẫn đang diễn ra.
3. **Chụp ảnh ngay trong lúc đang quay:**
   - Trong khi đang quay video, bác sĩ vẫn có thể nhấn phím tắt (`F2`) hoặc bấm **`📷 Chụp ảnh`** bất kỳ lúc nào.
   - Ảnh sẽ được cắt viền, lưu riêng và phát tiếng **bíp bíp** mà **không làm gián đoạn video đang quay**.
4. **Tự động tách file theo thời lượng đã chọn:**
   - Khi quay liên tục vượt quá thời lượng đã chọn (`1`, `2`, `3` hoặc `5 phút`), phần mềm tự động đóng gói và lưu ngầm `Phần 1`, đồng thời chuyển mượt sang `Phần 2`, `Phần 3`... không mất khung hình nào.
5. **Dừng quay:**
   - Bấm nút màu đỏ **`⏹ Dừng quay (Stop)`**.
   - Chờ vài giây để phần mềm hoàn tất cắt viền & xuất file `.mp4` chuẩn (`video_YYYYMMDD_HHMMSS.mp4`).

---

## 8. Xử lý sự cố thường gặp

| Tình huống | Cách khắc phục |
| :--- | :--- |
| **Báo "Không tìm thấy camera"** | Kiểm tra dây cáp USB của Capture Card / Camera, sau đó bấm nút **`↻ Quét lại`**. |
| **Không nghe tiếng bíp chụp ảnh / nhắc quay 20s** | Kiểm tra loa máy tính có đang bị tắt tiếng (Mute) hoặc âm lượng = 0 hay không. |
| **Không kéo được thanh chỉnh màu** | Thanh màu đang ở chế độ **`🔒 Đã khóa`**. Bấm vào nút **`🔒 Đã khóa`** và chọn **Yes** để mở khóa. |
| **Muốn xem lại ảnh/video đã chụp** | Mở thư mục đã chọn ở mục **`📁 Thư mục`** (mặc định là `C:\Users\<Tên_Máy>\Videos\BVDK_KienGiang_Capture`). |

---
*Thông tin liên hệ: **Trần Sơn - Phòng CNTT - BVĐK Kiên Giang**.*
