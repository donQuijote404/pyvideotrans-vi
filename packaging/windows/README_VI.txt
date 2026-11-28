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

Giao diện mặc định là tiếng Việt. Đổi ngôn ngữ giao diện trong phần cài đặt,
hoặc chạy: sp.exe --lang en_US
