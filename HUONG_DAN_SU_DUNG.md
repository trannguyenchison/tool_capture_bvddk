# HƯỚNG DẪN SỬ DỤNG PHẦN MỀM CHỤP ẢNH & QUAY VIDEO Y KHOA
**Đơn vị:** Bệnh viện Đa khoa Kiên Giang  
**Thông tin liên hệ:** Trần Sơn - Phòng CNTT - BVĐK Kiên Giang

---

## 1. Giới thiệu tổng quan
Phần mềm **BVDK_KienGiang_Capture (Auto-Crop Capture Studio)** hỗ trợ bác sĩ và kỹ thuật viên:
- Xem trực tiếp hình ảnh từ **Capture Card / Máy nội soi / Máy siêu âm / Camera** với độ trễ thấp.
- **Cố định độ phân giải `720p`** cho cả chụp ảnh và quay video, và **định dạng ảnh cố định `JPG`** (nhẹ, chất lượng cao, tối ưu lưu trữ).
- **Đồng hồ + Thông tin Bác sĩ & Bệnh nhân gắn trực tiếp góc trên bên trái màn hình:** hiển thị đồng hồ thời gian thực (`DD/MM/YYYY HH:MM:SS`) ngay phía trên **Tên bác sĩ** (lưu được vào danh sách để chọn lại lần sau), **Mã bệnh nhân** và **Tên bệnh nhân** (không lưu sau khi tắt app). Nhãn nhỏ gọn xuất hiện trên cả Live Preview, ảnh chụp `.jpg` và video `.mp4` (đồng hồ chạy theo từng giây).
- **Tự động gắn tiền tố tên file theo bệnh nhân:** nếu có nhập Mã và Tên bệnh nhân, file ảnh và video tự động có tiền tố `<Mã> - <Tên bệnh nhân> - ...`; nếu bỏ trống thì giữ nguyên tên mặc định.
- **Chụp ảnh tức thì** bằng nút bấm, phím tắt bàn phím hoặc bàn đạp chân (Foot Pedal) — ngay cả khi đang quay video.
- **Phản hồi khi chụp ảnh thành công:** màn hình nhá sáng trắng + phát tiếng **bíp bíp** để bác sĩ nhận biết ngay mà không cần nhìn sát màn hình.
- **Tự động cắt viền đen & Tăng sáng / Tăng nét luôn bật mặc định** (tự động xử lý ngầm, gọn giao diện).
- **Quay video liên tục:** tùy chọn tự động cắt file theo thời lượng **`3 phút`, `5 phút` (mặc định) hoặc `10 phút`/file** không bị ngắt quãng, tránh mất dữ liệu khi quay ca dài.
- **Thông báo giọng nói khi ghi hình:** đọc **"Bắt đầu ghi"** khi bắt đầu quay và đợi xuất xong file mới đọc **"Kết thúc ghi"** (áp dụng cho cả dừng quay thủ công lẫn tự động cắt file).
- **Nhắc bíp mỗi 20 giây khi đang quay:** trong suốt thời gian quay video, phần mềm phát 1 tiếng bíp nhẹ mỗi **20 giây** để người dùng biết hệ thống vẫn đang ghi hình.
- **Tự động ghi nhớ cấu hình:** mọi thiết lập (Camera, Micro, danh sách tên bác sĩ đã lưu, thời lượng file quay, thư mục lưu, phím tắt, màu sắc) đều được tự động lưu lại cho các lần mở máy sau (Mã và Tên bệnh nhân không lưu).

---

## 2. Khởi động phần mềm
- **Trên máy trạm Windows (bản đóng gói `.exe`):** Mở thư mục `BVDK_KienGiang_Capture` và nhấp đúp vào **`BVDK_KienGiang_Capture.exe`** (hoặc biểu tượng ngoài màn hình Desktop).
- **Chạy từ mã nguồn Python:**
  ```bash
  python main.py
  ```

---

## 3. Nhập thông tin ca khám & Thiết lập thiết bị (Bảng điều khiển bên phải)

1. **Thông tin Bác sĩ & Bệnh nhân (gắn góc trên trái màn hình):**
   - **Tên bác sĩ:** nhập tên bác sĩ mới rồi bấm nút **`Lưu`** (hoặc nhấn `Enter`) để lưu vào danh sách chọn lại cho các lần mở sau; bấm **`✕`** để xóa tên bác sĩ khỏi danh sách (nếu cần).
   - **Mã bệnh nhân & Tên bệnh nhân:** nhập theo từng ca khám (phần mềm không tự lưu lại khi tắt). Bấm **`↺ Xóa BN`** để xóa nhanh thông tin bệnh nhân trước khi sang ca mới.
   - Thông tin đã nhập sẽ hiển thị **nhỏ gọn ở góc trên bên trái** trực tiếp trên màn hình xem trước, ảnh chụp `.jpg` và video `.mp4`.
   - **Quy tắc đặt tên file:** nếu có nhập Mã và Tên bệnh nhân, tên file tự động có tiền tố **`<Mã> - <Tên bệnh nhân> - ...`** (ví dụ: `BN001 - Nguyễn Văn A - snapshot_20261218_001.jpg`, `BN001 - Nguyễn Văn A - video_20261218_120000.mp4`). Nếu không nhập, giữ nguyên tên mặc định.
2. **Chọn Camera / Capture Card:**
   - Bấm vào ô **Camera / Capture Card** để chọn đúng thiết bị thu hình (ví dụ: `[0] USB Video` hoặc `[1] Capture Card`).
   - Nếu vừa cắm dây thiết bị mới, bấm nút **`↻ Quét lại`** ở góc trên Bảng Điều Khiển.
3. **Độ phân giải & Định dạng ảnh (Cố định):**
   - Phần mềm cố định độ phân giải **`720p`** cho cả chụp ảnh và quay video, và cố định định dạng ảnh **`JPG`** (chất lượng 100%).
4. **Chọn Micro thu âm (khi quay video):**
   - Chọn Micro muốn thu tiếng bác sĩ hoặc chọn **`Không thu âm (Chỉ quay hình)`** nếu chỉ cần quay hình.
5. **Chọn Thời lượng cắt file quay:**
   - Chọn mức tự động cắt file: **`3 phút`**, **`5 phút`** (mặc định) hoặc **`10 phút`**.
6. **Chọn Thư mục lưu:**
   - Bấm nút **`📁 Thư mục`** để chọn nơi lưu ảnh chụp và video trên máy tính (mặc định lưu tại `Videos\BVDK_KienGiang_Capture`).

---

## 4. Tự động cắt viền đen & Tăng sáng/Tăng nét (Mặc định)
Tính năng **Tự động cắt viền đen** (ngưỡng chuẩn `12`) và **Tăng sáng & Tăng nét** được **bật sẵn mặc định** và xử lý tự động cho mọi ảnh chụp `.jpg` và video `.mp4` (ẩn khỏi bảng điều khiển để giao diện gọn gàng, tránh chỉnh nhầm).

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

## 7. Cách Quay Video (Tự cắt 3/5/10 phút/file, Giọng nói thông báo & Bíp nhắc mỗi 20 giây)

1. **Chọn thời lượng mỗi file:**
   - Trước khi quay, chọn **`3 phút`**, **`5 phút`** (mặc định) hoặc **`10 phút`** ở mục **Thời lượng cắt file quay**.
2. **Bắt đầu quay:**
   - Bấm nút màu xanh dương **`⏺ Bắt đầu quay (Tách X phút/file)`**.
   - Phần mềm lập tức đọc giọng nói **"Bắt đầu ghi"**.
   - Góc trên bên trái màn hình sẽ chuyển sang đồng hồ đỏ hồng: `● ĐANG QUAY 00:00:15 (Phần 1)`.
   - Cứ mỗi **20 giây**, phần mềm sẽ phát một tiếng **bíp nhẹ** để nhắc người dùng biết quá trình quay vẫn đang diễn ra.
3. **Chụp ảnh ngay trong lúc đang quay:**
   - Trong khi đang quay video, bác sĩ vẫn có thể nhấn phím tắt (`F2`) hoặc bấm **`📷 Chụp ảnh`** bất kỳ lúc nào.
   - Ảnh sẽ được cắt viền, lưu riêng và phát tiếng **bíp bíp** mà **không làm gián đoạn video đang quay**.
4. **Tự động tách file theo thời lượng đã chọn:**
   - Khi quay liên tục vượt quá thời lượng đã chọn (`3`, `5` hoặc `10 phút`), phần mềm tự động đóng gói và xuất ngầm `Phần 1`, đồng thời chuyển mượt sang `Phần 2`, `Phần 3`... không mất khung hình nào.
   - Ngay khi file phân đoạn đã **xuất xong hoàn toàn**, phần mềm sẽ đọc giọng nói **"Kết thúc ghi"**.
5. **Dừng quay:**
   - Bấm nút màu đỏ **`⏹ Dừng quay (Stop)`**.
   - Hộp thoại thông báo **"Chờ xử lý video, không tắt. Khi nào xong sẽ thông báo"** sẽ hiện ra trong lúc phần mềm cắt viền & xuất file `.mp4`.
   - Sau khi xuất xong hoàn toàn, hộp thoại chờ tự đóng, phần mềm đọc giọng nói **"Kết thúc ghi"** và hiện thông báo **"Đã xử lý video xong!"**.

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
