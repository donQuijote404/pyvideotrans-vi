pyVideoTrans - bản tiếng Việt cho Windows 10/11
================================================

CÀI ĐẶT
1. Giải nén TOÀN BỘ tệp nén ra một thư mục, ví dụ D:\pyVideoTrans
   - Nếu tệp tải về gồm nhiều phần (.7z.001, .7z.002, ...), đặt chung một thư mục
     rồi dùng 7-Zip giải nén tệp .7z.001.
   - Nên dùng đường dẫn không dấu, không khoảng trắng (một số mô hình AI không đọc được
     đường dẫn có ký tự đặc biệt).
2. Chạy sp.exe. Không chạy trực tiếp bên trong tệp nén.

BẢN GPU HAY CPU?
- Bản GPU: dành cho máy có card NVIDIA. Cần driver NVIDIA mới (hỗ trợ CUDA 12.8).
  Nhận dạng giọng nói và lồng tiếng bằng mô hình cục bộ nhanh hơn nhiều.
- Bản CPU: chạy trên mọi máy, nhẹ hơn, nhưng mô hình cục bộ chạy chậm hơn.
  Các dịch vụ trực tuyến (Edge-TTS, Google, Gemini, OpenAI...) không bị ảnh hưởng.

THƯ MỤC
- models\   mô hình AI tải về lần đầu sử dụng (có thể rất lớn)
- output\   kết quả mặc định
- logs\     nhật ký lỗi, gửi kèm khi báo lỗi
- ffmpeg\   ffmpeg/ffprobe đi kèm
- cli.exe   chạy bằng dòng lệnh: cli.exe --help

CHE SUB GỐC
- Video gốc đã có phụ đề in sẵn (ví dụ sub tiếng Trung): tích "Che sub gốc" cạnh ô chọn
  kiểu phụ đề. App tự dò vị trí sub gốc, chỉ làm mờ lúc sub gốc hiện, mỗi câu một ô vừa
  khít với câu đó. Nếu chọn nhúng phụ đề cứng, sub tiếng Việt được đặt vào giữa vùng che.
- Phụ đề cứng dùng font Be Vietnam Pro đi kèm app (đủ dấu tiếng Việt, không phụ thuộc
  font cài trên máy). Đổi font và cỡ chữ ở phần chỉnh kiểu phụ đề; bấm "Nhập font..." để
  thêm font .ttf/.otf của bạn (font được chép vào videotrans\styles\fonts, không cần cài).
- Đổi cách che (blur = làm mờ, box = dải đen) trong Cài đặt nâng cao > Video.
- Việc dò cần quét lại video một lượt: khoảng 5-10 phút với video 1 giờ (tùy máy).

LỒNG TIẾNG PHIM
- Tích "Lồng tiếng phim" cạnh ô chọn giọng đọc. App sẽ:
  + tách giữ nhạc nền và hiệu ứng âm thanh;
  + nhận ai nói câu nào, đoán nam/nữ theo cao độ giọng, gán cho mỗi nhân vật một giọng
    riêng (Edge-TTS chỉ có 1 giọng nam và 1 giọng nữ tiếng Việt, nên các nhân vật dùng chung
    giọng được đổi cao độ cho dễ phân biệt);
  + khi dịch bằng LLM, gửi kèm danh sách nhân vật để xưng hô (anh/em, chị/em...) nhất quán;
  + tự chỉnh tốc độ từng câu lồng tiếng cho khớp lúc nhân vật nói: câu dài thì đọc nhanh
    hơn, câu ngắn hẳn thì đọc chậm lại (chậm nhất 0.8 lần, chỉnh trong Cài đặt nâng cao >
    Đồng bộ A/V và phụ đề);
  + giữ giọng gốc nhỏ bên dưới lồng tiếng: kéo thanh "Giọng gốc" cạnh nút "Nhân vật..."
    (mặc định 20%, kéo về 0% để bỏ hẳn giọng gốc);
  + giữ tiếng gốc làm track âm thanh thứ hai trong video kết quả.
- Giọng bạn chọn được dành cho nhân vật nói nhiều nhất nếu đúng giới tính.
- Bảng nhân vật và giọng đã gán nằm trong film_cast.json ở thư mục kết quả.
- Khi làm từng video, ở bước sửa phụ đề trước khi lồng tiếng vẫn có thể chọn giọng
  cho từng nhân vật bằng tay; giọng chọn tay được ưu tiên.
- Giữ chất giọng gốc: chọn kênh nhân bản giọng (F5-TTS, CosyVoice...) và giọng "clone".
  App cắt một đoạn giọng sạch (khoảng 8 giây) của từng nhân vật làm mẫu, nên mỗi nhân vật
  nói tiếng Việt bằng giọng của chính mình.
- Bảng nhân vật cho phim nhiều tập: bấm "Nhân vật..." cạnh ô "Lồng tiếng phim", bấm
  "Tạo mới..." để tạo file bảng nhân vật (JSON) cho bộ phim. Mỗi tập làm xong, các nhân vật
  mới được tự thêm vào (Nhân vật 1, 2...) kèm giọng mẫu. Mở lại hộp thoại, nghe mẫu, đặt tên
  và chọn giọng; các tập sau tự nhận ra nhân vật qua giọng nói và giữ nguyên tên, giọng.
  Ngưỡng nhận diện chỉnh trong Cài đặt nâng cao > Lồng tiếng.

CHẠY TIẾP KHI BỊ DỪNG, LỖI HOẶC TẮT MÁY
- Chạy lại đúng video đó: app làm tiếp từ chỗ dừng (dùng lại video không tiếng, phần tách
  nhạc nền, phụ đề, bản dịch và các câu đã lồng tiếng) thay vì làm lại từ đầu.
- File tạm nằm trong thư mục tmp\tasks, tự xóa khi video làm xong hoặc sau 7 ngày không dùng
  (đổi trong Cài đặt nâng cao > Chung).
- Nút Dừng giờ dừng ngay cả ffmpeg và mô hình AI đang chạy.

Giao diện mặc định là tiếng Việt. Đổi ngôn ngữ giao diện trong phần cài đặt,
hoặc chạy: sp.exe --lang en_US
