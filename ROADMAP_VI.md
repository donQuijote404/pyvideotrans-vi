# pyVideoTrans bản tiếng Việt: kế hoạch và trạng thái

Cập nhật: 01/12/2026. Nhánh `vi-windows`, repo private `donQuijote404/pyvideotrans-vi`.
Nền tảng: Windows trước; Mac để sau.

Ký hiệu: ✅ xong và đã có trong bản build · 🟡 đã làm, chưa build · ⬜ chưa làm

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
| Mục 8: NVENC cho bản CPU | Thử bộ mã hóa NVIDIA khi máy có card NVIDIA (dò qua NVML hoặc `nvidia-smi`), không cần torch bản CUDA (`videotrans/util/_ffmpeg_hwcodec.py`) | 🟡 |
| Mục 5: nút Dừng dừng thật | ffmpeg chạy qua vòng chờ có kiểm tra lệnh dừng; lệnh nào chứa uuid của việc đã dừng thì bị tắt. Mô hình AI chạy trong tiến trình con: tắt đúng tiến trình đang làm việc đó, việc còn xếp hàng thì tự bỏ (`videotrans/util/_task_stop.py`) | 🟡 |
| Mục 6: làm chậm video mã hóa một lần | Không cắt và mã hóa lại từng đoạn nữa. Bước căn chỉnh chỉ tính thời gian của từng đoạn (`video_speed.json`); lúc ghép video cuối, một biểu thức `setpts` theo từng đoạn làm chậm cả video trong cùng lần mã hóa với phụ đề. Mỗi đoạn dài đúng thời lượng đích, không tốn file tạm, chất lượng chỉ giảm một lần (`videotrans/util/video_speed.py`) | 🟡 |

## 2. Sửa lỗi và cải thiện cho Windows (chưa làm)

| # | Vấn đề | Ảnh hưởng | Ước lượng |
|---|---|---|---|
| 9 | Mỗi kênh dịch/TTS tự xử lý thử lại theo một kiểu | Lỗi vặt khi dùng dịch vụ trực tuyến | 2–3 ngày |
| 10 | Thư mục tạm không giới hạn dung lượng | Đầy ổ đĩa khi làm nhiều video | 1 ngày |
| 11 | Chưa có test end-to-end bằng video mẫu trên CI | Lỗi chỉ lộ ra khi người dùng chạy | 2–3 ngày |

Mục 5, 6, 8 đã làm (xem phần 1), chờ build.

## 3. Lồng tiếng phim

Đã chốt (01/12/2026): làm F1 + F2 + F4, bỏ F6. Sau đó làm tiếp F3, F5, F7 (chưa build).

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
| F3 🟡 | Bảng nhân vật | Đặt tên nhân vật cho từng người nói, chọn giọng cho từng nhân vật. Lưu thành file để dùng lại cho các tập sau của cùng bộ phim. Có cả ở chế độ làm hàng loạt. | 2–3 ngày |
| F4 ✅ (build-9) | Dịch thoại giữ xưng hô nhất quán | Gửi cho LLM nhãn người nói và danh sách nhân vật (giới tính, quan hệ) để anh/em/chị/cậu/tôi/ta nhất quán suốt phim; giữ nguyên tên riêng theo bảng thuật ngữ. | 2–3 ngày |
| F5 🟡 | Giữ chất giọng gốc | Tự cắt đoạn giọng sạch của từng nhân vật (sau khi tách nhạc) làm mẫu cho TTS nhân bản giọng. | 3–5 ngày |
| F6 ✖ (bỏ) | Mix âm thanh kiểu phim | Chuẩn hóa độ to (loudness), hạ nhạc nền khi có thoại (ducking), không để giọng gốc còn sót. | 1–2 ngày |
| F7 🟡 | Phim dài 1–2 giờ | Chạy tiếp sau khi lỗi hoặc tắt máy thay vì làm lại từ đầu. Cần làm mục 5 và 6 trước. | 2 ngày (+ mục 5, 6) |

Cách làm F1 + F2 + F4 (`videotrans/util/film_cast.py`, `videotrans/task/_stage_film.py`):
- Bật "Lồng tiếng phim" thì tự bật tách nhạc nền và phân biệt người nói, kể cả khi làm hàng loạt.
- Giới tính đoán theo trung vị cao độ giọng (dưới 165 Hz là nam), đo trên tối đa 40 giây giọng của mỗi người.
- Gán giọng theo giới tính từ danh sách giọng của kênh TTS; người dùng chung giọng được lệch cao độ (Edge-TTS, Azure). Câu đã gán giọng bằng tay được giữ nguyên.
- Dịch bằng LLM: thêm danh sách nhân vật (giới tính, số câu) và người nói của từng khối phụ đề vào prompt; khóa cache dịch có tính đến phần này.
- Video kết quả có 2 track âm thanh: lồng tiếng (mặc định) và tiếng gốc (AAC). Không giữ tiếng gốc khi bật làm chậm video.

Cách làm F3 + F5 + F7:
- F5 (`film_cast.build_samples`): với mỗi người nói, chọn các câu dài 1,5–12 giây không sát câu của người khác, chấm điểm theo tỷ lệ khung có cao độ rõ (giọng sạch, ít nhạc/ồn), ghép khoảng 8 giây thành giọng mẫu kèm lời thoại. Khi giọng đọc là "clone" trên kênh nhân bản giọng, mọi câu của nhân vật dùng chung mẫu này thay cho đoạn cắt từng câu.
- F3 (`videotrans/util/film_series.py`, hộp thoại `component/film_cast_dialog.py`, nút "Nhân vật..."): file bảng nhân vật JSON cho cả bộ phim, gồm tên, giới tính, đặc trưng giọng nói (speaker embedding từ mô hình nhận người nói có sẵn), giọng theo từng kênh TTS và giọng mẫu. Mỗi tập: so đặc trưng giọng với nhân vật đã lưu (cosine, ngưỡng `film_match_threshold` 0,6, ghép một-một). Người nói trùng thì lấy tên và giọng của nhân vật; người nói mới (từ 3 câu) được thêm thành "Nhân vật N". Giọng tự chọn cũng được lưu lại để các tập sau giữ nguyên. Tên nhân vật được đưa vào prompt dịch. Dùng được cả khi làm hàng loạt (`--film_cast_file` ở CLI, ô "Bảng nhân vật" ở WebUI).
- F7 (`videotrans/task/_resume.py`): thư mục tạm của video chuyển từ `tmp/<pid>/<uuid>` (bị xóa khi thoát app) sang `tmp/tasks/<uuid>`. File chỉ được dùng lại khi đã đánh dấu là hoàn chỉnh. Mỗi câu lồng tiếng xong được chép ngay vào bộ nhớ đệm lồng tiếng, nên tắt máy giữa chừng cũng không mất. "Xóa kết quả" chỉ xóa kết quả của video đã làm xong; video dang dở thì được làm tiếp (tắt được trong Cài đặt nâng cao). Thư mục không dùng sau 7 ngày thì bị xóa.

### Sửa sau khi dùng thử build-9/10 (02/12/2026, chưa build)

| Vấn đề người dùng gặp | Nguyên nhân | Cách sửa |
|---|---|---|
| Lồng tiếng trễ dần so với giọng gốc | Câu tiếng Việt dài hơn câu gốc; khi không bật tăng tốc, câu dài đẩy lùi mọi câu sau. Ở chế độ tăng tốc, câu không rút ngắn đủ cũng làm cả phần sau trễ theo, không bù lại | Chế độ phim tự bật "Tăng tốc lồng tiếng". Khi ghép, mỗi câu được kéo về đúng mốc thời gian gốc, nên câu quá dài chỉ làm trễ vài câu ngay sau nó. Prompt dịch phim yêu cầu câu ngắn, nói vừa thời gian nhân vật nói (`videotrans/task/_rate.py`, `_stage_film.py`, `util/film_cast.py`) |
| Lồng tiếng phim mất hẳn giọng gốc | Chế độ phim chỉ giữ nhạc nền tách được, bỏ giọng gốc | Trộn giọng gốc (phần giọng đã tách, hoặc cả âm thanh gốc nếu tách lỗi) ở âm lượng `film_original_volume`, mặc định 0,2. Đặt 0 để bỏ như cũ (`_stage_audio._film_original_voice`) |
| Vùng làm mờ quá to | Một dải duy nhất cho cả phim, rộng bằng câu sub dài nhất | Mỗi câu một ô vừa khít câu đó, mép mờ dần. Mặt nạ (mask) đổi vị trí theo từng câu qua sendcmd, vẫn chỉ mã hóa một lần (`util/hardsub_cover.py`: `build_segments`) |
| Font phụ đề vỡ, xấu | Chưa chỉnh kiểu phụ đề thì dùng Arial mảnh của ffmpeg; trên Windows ffmpeg có thể không tìm ra font và lấy font thiếu dấu | Đóng gói font Be Vietnam Pro SemiBold (OFL) và truyền `fontsdir` cho ffmpeg; kiểu mặc định dùng font này, cỡ 18, viền 1 |

Đợt góp ý thứ hai (02/12/2026, chưa build):
- Dịch phim: prompt yêu cầu ngắn gọn nhưng rõ và sát nghĩa, không bỏ ý. Câu lồng tiếng ngắn hẳn so với lời gốc được đọc chậm lại cho khớp (không chậm hơn `film_min_speed_rate`, mặc định 0,8); câu dài vẫn được tăng tốc.
- Thanh trượt "Giọng gốc" (0–100%) cạnh nút "Nhân vật..." trên cửa sổ chính, thanh trượt tương tự ở WebUI, `--film_original_volume` ở CLI.
- Sub mới được căn giữa theo chiều dọc trong vùng che (`{\an5\pos}` từng câu, `_srt_ass.apply_ass_center`).
- Chọn và nhập font cho sub: nút "Nhập font..." trong hộp thoại kiểu phụ đề chép file .ttf/.otf vào `videotrans/styles/fonts`. Tên font được đọc từ chính file để ffmpeg tìm đúng (`videotrans/util/sub_fonts.py`). File `ass.json` còn nguyên kiểu mặc định cũ (Arial) được tự nâng lên kiểu mặc định mới.

Giao diện cửa sổ chính (02/12/2026, có trong build-11, `videotrans/ui/_sections_vi.py`):
- Các ô cài đặt gom vào 5 khung đánh số theo thứ tự làm việc: Video nguồn và nơi lưu → Nhận dạng giọng nói (kèm ngôn ngữ nói) → Dịch phụ đề → Lồng tiếng (kèm lồng tiếng phim, giọng gốc) → Đồng bộ và phụ đề. Nhãn thẳng cột, ô chọn giãn theo cửa sổ; khung không dùng ở chế độ hiện tại (ví dụ Lồng tiếng khi chỉ phiên âm) tự ẩn và đánh số lại.
- Không còn chữ đè lên nhau ở màn 1366×768; khi không đủ chiều cao thì phần cài đặt cuộn được.
- "Tùy chọn thêm ▾" chia hai dòng mỗi nhóm; nút "Kiểu phụ đề" đưa ra ngay cạnh ô kiểu phụ đề.
- Nút Bắt đầu to, màu xanh; thanh bên trái các nút cùng cỡ, nút chế độ đang dùng được tô sáng; khung xem trước phụ đề chiếm khoảng 1/4 chiều rộng.
- Hàm dựng widget của upstream (`_setup_rows.py`) giữ nguyên để dễ đồng bộ; chỉ `en.py` gọi phần sắp xếp mới.
- Đợt 2 (cho đẹp hơn): mỗi khung là một thẻ nền sáng hơn, có số tròn và icon màu riêng (xanh dương, tím, ngọc, cam, hồng) cùng một dòng giải thích ngắn bên phải; ô chọn bo góc; thanh "Giọng gốc" màu cam. Icon vẽ bằng code (`videotrans/ui/_icons_vi.py`), không cần file ảnh hay plugin SVG.
- Thanh bên trái thành danh sách có logo, icon, hai nhóm "Chế độ chính" và "Công cụ riêng lẻ", chữ căn trái; nút chế độ đang dùng được tô sáng.
- Nút Bắt đầu nằm cố định dưới phần cài đặt (không bị cuộn mất), danh sách việc ở dưới có dòng gợi ý khi còn trống, kéo được đường chia để đổi chiều cao.
- Kéo thả video hoặc thư mục vào cửa sổ để thêm việc (như nút Chọn video). Mở "Tùy chọn thêm" thì tự cuộn tới, mũi tên đổi ▾/▴; nút "Kiểu phụ đề" trùng lặp trong đó được bỏ.
- Khung xem trước phụ đề có tiêu đề, hai nút nhập SRT xếp dọc nên khung hẹp được.

Tối ưu cho bản GPU (02/12/2026, có trong build-11; từ nay chỉ build bản GPU):
- Dò sub cứng: model dò chữ chạy theo lô (8 dải trên CPU, 16 trên GPU) và chạy trên card NVIDIA. Bản GPU thay `onnxruntime` bằng `onnxruntime-gpu` (dùng DLL CUDA/cuDNN có sẵn trong PyTorch); không có card hoặc lỗi thì tự về CPU. Đo trên video thử 10 phút: model chiếm khoảng 28/35 giây của lượt quét, giải mã video chỉ khoảng 4 giây, nên chạy model trên GPU là chỗ được lợi nhất. Selftest báo lỗi nếu bản GPU thiếu CUDA cho onnxruntime.
- Lồng tiếng song song: không đổi. Edge-TTS đã đọc 10 câu cùng lúc; các model chạy trên máy (F5…) chạy trong một tiến trình GPU riêng; các API trả phí giữ 1 luồng để tránh bị chặn vì gửi quá nhanh (vẫn chỉnh được ở "Số luồng lồng tiếng").
- Câu dịch quá dài (lồng tiếng phim): câu lồng tiếng dài hơn lúc nhân vật nói quá 1,25 lần (`film_shorten_ratio`) được AI viết lại ngắn hơn theo số từ tối đa, giữ nghĩa và xưng hô, rồi lồng tiếng lại; phụ đề đổi theo. Dùng kênh dịch AI của việc, nếu không có thì kênh AI của "Hiệu chỉnh bằng LLM". Tắt được bằng `film_shorten_lines`. Phần còn dư vẫn được tăng tốc như trước.
- Giọng gốc to nhỏ theo thoại (lồng tiếng phim): trong lúc có thoại (câu gốc hoặc câu lồng tiếng) giọng gốc ở mức thanh "Giọng gốc"; giữa các câu lên `film_original_gap_volume` (mặc định 0.8) để giữ tiếng la, cười, thở; chuyển mức có fade 150 ms.

Cập nhật trong app (02/12/2026, chưa build): Trợ giúp > Kiểm tra cập nhật, và tự kiểm tra mỗi ngày một lần khi mở app. Mỗi bản build đăng thêm danh sách tệp (manifest) và gói các tệp đã đổi so với bản trước (patch). App chỉ tải các gói cần thiết, kiểm tra mã sha256, rồi một script PowerShell thay tệp sau khi app đóng và mở lại app. Thư mục models, logs, tmp, output và các tệp cài đặt không bị đụng tới. Mã videotrans giờ đóng gói dạng tệp .py rời (không nằm trong sp.exe/cli.exe), nên sửa code thì gói cập nhật chỉ vài MB. Khi đổi thư viện lớn thì app báo cần tải bản đầy đủ. Bản cài trước build-12 phải tải đầy đủ một lần. Kho riêng tư thì cần nhập GitHub token chỉ đọc (`update_token`). Người dùng chọn cách này (02/12/2026) thay vì dùng một kho công khai riêng để chứa bản build.
Đợt rà soát: nhập token ngay trong cửa sổ cập nhật (có link tạo token). Trước khi thay tệp, các tệp cũ được sao lưu vào `update_backup`, nên có nút "Quay lại bản trước". Nếu bị kẹt tệp thì thử thay lại 4 lần, thất bại thì hiện thông báo và lần mở sau thử tiếp. App kiểm tra dung lượng trống trước khi tải và có nút hủy tải. Mục "Có gì mới" lấy từ `CHANGELOG_VI.md` (gộp cả các bản đã bỏ qua). Khi mở app sau cập nhật sẽ báo "Đã cập nhật lên …". Danh sách bản build được sắp theo ngày phát hành (API của GitHub không trả đúng thứ tự). Có test chạy thật script PowerShell trên máy build Windows.

Gợi ý dùng Gemini quét chữ sub để làm mờ: chưa làm. Mô hình dò chữ cục bộ đã cho vị trí từng câu chính xác, miễn phí và chạy offline; còn Gemini cần gọi API cho hàng nghìn khung hình mỗi phim, chậm, tốn phí và trả tọa độ kém chính xác hơn. Chỉ nên cân nhắc nếu cách mới vẫn che sai trên phim thật.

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
