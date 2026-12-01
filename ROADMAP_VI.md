# pyVideoTrans bản tiếng Việt: kế hoạch và trạng thái

Cập nhật: 01/12/2026. Nhánh `vi-windows`, repo private `donQuijote404/pyvideotrans-vi`.
Nền tảng: Windows trước; Mac để sau.

Ký hiệu: ✅ xong và đã có trong bản build · 🟡 đã làm, chưa commit/build · ⬜ chưa làm

## 1. Đã xong

| Hạng mục | Nội dung | Trạng thái |
|---|---|---|
| Lỗi nặng 1 | Bỏ `CUDA_LAUNCH_BLOCKING=1` (làm chậm GPU NVIDIA) | ✅ |
| Lỗi nặng 2 | faster-whisper trên CPU dùng đủ số nhân (trước chỉ 1 luồng) | ✅ |
| Lỗi nặng 3 | Thoát app tắt hết `ffmpeg`, `audiocpp` và các worker giữ RAM/VRAM | ✅ |
| Lỗi nặng 4 | WebUI mặc định chỉ nghe `127.0.0.1` | ✅ |
| Việt hóa | Desktop (1.292 chuỗi), WebUI (551), CLI; dọn ~12 chuỗi Trung viết cứng; sửa lỗi nạp ngôn ngữ và `--lang` | ✅ |
| TTS tiếng Việt | Đọc số, ngày, giờ, tiền, %, đơn vị, viết tắt kiểu Việt (`videotrans/util/vi_tn.py`) | ✅ |
| Phụ đề | Chuẩn hóa Unicode NFC | ✅ |
| Build Windows | Spec PyInstaller, GitHub Actions, bản GPU và CPU, `cli.exe --selftest`, ffmpeg 8.1, rubberband, hướng dẫn tiếng Việt | ✅ |
| Che sub gốc | Tự dò sub có sẵn trong video, chỉ làm mờ hoặc phủ đen lúc sub hiện, đặt sub mới đè lên đúng chỗ (`videotrans/util/hardsub_cover.py`) | ✅ (build-9) |
| Mục 7: lưu cấu hình an toàn | Ghi `params.json`, `cfg.json`, `ass.json` qua file tạm rồi thay thế một lần, có khóa giữa các luồng, bỏ qua lần ghi không đổi nội dung, giữ bản `.bak` để nạp lại khi file hỏng (`videotrans/configure/_atomic_json.py`) | ✅ (build-9) |

## 2. Sửa lỗi và cải thiện cho Windows (chưa làm)

| # | Vấn đề | Ảnh hưởng | Ước lượng |
|---|---|---|---|
| 5 | Bấm **Dừng** nhưng ffmpeg và mô hình AI vẫn chạy tiếp | Hay "dừng không được", tốn tài nguyên | 1–2 ngày |
| 6 | Bước căn tiếng–hình mã hóa lại **mọi** đoạn video rồi mã hóa cả video thêm lần nữa (`videotrans/task/_rate.py`) | Video dài rất chậm, file tạm khổng lồ, chất lượng giảm hai lần | 2–3 ngày |
| 8 | Bản CPU không thử NVENC dù máy có card NVIDIA | Ghép video chậm hơn mức cần | 1 giờ |
| 9 | Mỗi kênh dịch/TTS tự xử lý thử lại theo một kiểu | Lỗi vặt khi dùng dịch vụ trực tuyến | 2–3 ngày |
| 10 | Thư mục tạm không giới hạn dung lượng | Đầy ổ đĩa khi làm nhiều video | 1 ngày |
| 11 | Chưa có test end-to-end bằng video mẫu trên CI | Lỗi chỉ lộ ra khi người dùng chạy | 2–3 ngày |

Thứ tự gợi ý: 8 → 5 → 6, gộp vào cùng một lần build để tiết kiệm phút GitHub Actions.

## 3. Lồng tiếng phim

Đã chốt (01/12/2026): làm F1 + F2 + F4, bỏ F6. F3, F5, F7 để sau.

### App đã có sẵn

- Phân biệt người nói (diarization) và hộp thoại gán giọng cho từng người nói. Hộp thoại này chỉ có ở chế độ làm từng video một.
- Tách giọng nói và nhạc nền (UVR, Roformer), rồi ghép lại nhạc nền sau khi lồng tiếng.
- Các kênh TTS nhân bản giọng: F5-TTS (có model tiếng Việt), CosyVoice, OmniVoice…
- Prompt dịch tiếng Việt đã yêu cầu chọn đại từ xưng hô phù hợp, nhưng không biết ai đang nói với ai.

### Còn thiếu cho phim

| Mã | Tính năng | Mô tả | Ước lượng |
|---|---|---|---|
| F1 ✅ (build-9) | Chế độ "Lồng tiếng phim" một nút | Bật sẵn tách nhạc nền, phân biệt người nói, căn thời gian, giữ nhạc và hiệu ứng. Xuất MKV nhiều track âm thanh (tiếng Việt mặc định + tiếng gốc) và phụ đề tùy chọn. | 2–3 ngày |
| F2 ✅ (build-9) | Tự nhận nam/nữ và tự gán giọng | Đoán giới tính từng người nói theo cao độ giọng, tự gán giọng Việt nam/nữ khác nhau. Edge-TTS chỉ có 2 giọng Việt nên khi nhiều nhân vật thì đổi cao độ/tốc độ cho từng người, hoặc dùng TTS nhân bản giọng. | 2–3 ngày |
| F3 | Bảng nhân vật | Đặt tên nhân vật cho từng người nói, chọn giọng cho từng nhân vật. Lưu thành file để dùng lại cho các tập sau của cùng bộ phim. Có cả ở chế độ làm hàng loạt. | 2–3 ngày |
| F4 ✅ (build-9) | Dịch thoại giữ xưng hô nhất quán | Gửi cho LLM nhãn người nói và danh sách nhân vật (giới tính, quan hệ) để anh/em/chị/cậu/tôi/ta nhất quán suốt phim; giữ nguyên tên riêng theo bảng thuật ngữ. | 2–3 ngày |
| F5 | Giữ chất giọng gốc | Tự cắt đoạn giọng sạch của từng nhân vật (sau khi tách nhạc) làm mẫu cho TTS nhân bản giọng. | 3–5 ngày |
| F6 ✖ (bỏ) | Mix âm thanh kiểu phim | Chuẩn hóa độ to (loudness), hạ nhạc nền khi có thoại (ducking), không để giọng gốc còn sót. | 1–2 ngày |
| F7 | Phim dài 1–2 giờ | Chạy tiếp sau khi lỗi hoặc tắt máy thay vì làm lại từ đầu. Cần làm mục 5 và 6 trước. | 2 ngày (+ mục 5, 6) |

Cách làm F1 + F2 + F4 (`videotrans/util/film_cast.py`, `videotrans/task/_stage_film.py`):
- Bật "Lồng tiếng phim" thì tự bật tách nhạc nền và phân biệt người nói, kể cả khi làm hàng loạt.
- Giới tính đoán theo trung vị cao độ giọng (dưới 165 Hz là nam), đo trên tối đa 40 giây giọng của mỗi người.
- Gán giọng theo giới tính từ danh sách giọng của kênh TTS; người dùng chung giọng được lệch cao độ (Edge-TTS, Azure). Câu đã gán giọng bằng tay được giữ nguyên.
- Dịch bằng LLM: thêm danh sách nhân vật (giới tính, số câu) và người nói của từng khối phụ đề vào prompt; khóa cache dịch có tính đến phần này.
- Video kết quả có 2 track âm thanh: lồng tiếng (mặc định) và tiếng gốc (AAC). Không giữ tiếng gốc khi bật làm chậm video.

## 4. Bản Mac (để sau)

- Sửa các thư viện chỉ có bản dựng sẵn cho Windows (`pynini`, `WeTextProcessing`).
- Lưu dữ liệu ra thư mục người dùng thay vì bên trong `.app`.
- Build `.app`, ký số và notarize (cần tài khoản Apple Developer).
- ASR nhanh trên Apple Silicon (mlx-whisper hoặc whisper.cpp dùng Metal).

Ước lượng: 2–3 tuần.

## 5. Tái cấu trúc (tùy chọn)

- Đặt tên kênh bằng chuỗi thay vì số thứ tự.
- Dùng chung một pipeline cho GUI, WebUI và CLI.

Ước lượng: 3–4 tuần. Chỉ đáng làm nếu tách hẳn khỏi upstream.

## 6. Quyết định đã chốt

- Build bằng GitHub Actions trên repo private riêng; build cả GPU và CPU.
- Giữ tất cả các kênh; không rút gọn chỉ còn kênh hỗ trợ tiếng Việt.
- Giao diện mặc định tiếng Việt; ngôn ngữ đích và giọng đọc chọn khi tạo dự án.
- Che sub gốc: phương án tự dò, chỉ che lúc sub hiện, đặt sub mới đè lên.
