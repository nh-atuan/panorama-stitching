<!-- Authors: Nguyen Ho Anh Tuan (23120185), Le Thuong De (23120232), Le Ha Thanh Chuong (23120195). External source: none. -->

# Kịch bản phân cảnh video thuyết trình (20–30 phút) — Nhóm 16

Kịch bản phân cảnh chi tiết (cue sheet) cho video thuyết trình chính thức dài **24 phút 30 giây** (nằm gọn trong khung **20–30 phút** theo yêu cầu đề cuối kỳ CSC14120, chuẩn 1080p, thu âm rõ ràng, có hình người trình bày).

## 1. Phân vai và phân bổ thời lượng

| Mốc thời gian | Thời lượng | Phần nội dung (theo đề bài) | Phụ trách | Khung đề bài |
|---|---:|---|---|---|
| 00:00 – 05:00 | 5 phút | **Phần 1:** Problem overview and approach | **Tuấn** | 4–6 phút |
| 05:00 – 12:00 | 7 phút | **Phần 2:** Live demonstration of running code | **Thành** | 6–9 phút |
| 12:00 – 19:30 | 7 phút 30 giây | **Phần 3:** Performance results and analysis | **Đế** | 6–9 phút |
| 19:30 – 24:30 | 5 phút | **Phần 4:** Key optimizations and lessons learned | **Chương** | 4–6 phút |

## 2. Phân cảnh chi tiết từng phút (tuyến tính Slide 1 → 28)

### Phần 1: Tổng quan bài toán và hướng tiếp cận (00:00 – 05:00 · Tuấn)

| Mốc | Slide / Màn hình | Nội dung trình bày |
|---|---|---|
| 00:00 – 00:45 | Slide 1–3 (Bìa, Mục lục, Chuyển mục 1) | Giới thiệu Nhóm 16 (4 thành viên), bài toán Parallel Panorama Stitching và bố cục 4 phần của video. |
| 00:45 – 02:00 | Slide 4 (Từ hai ảnh chồng lấn đến một ảnh panorama) | Trình bày đầu vào (2 ảnh RGB chồng lấn A, B), đầu ra (canvas theo hệ tọa độ ảnh A), minh họa bằng `site2/large` (7676×4348) và mục tiêu giữ nguyên thuật toán + hành vi lỗi của V0. |
| 02:00 – 03:45 | Slide 5–6 (Sáu giai đoạn, Khớp đặc trưng/Hình học/Kết xuất) | Giải thích pipeline 6 stage: S1–S3 độc lập cho từng ảnh (Grayscale + Gaussian, FAST-9 + NMS + Top-K, 256-bit BRIEF); S4–S6 kết hợp hai ảnh (Hamming + Lowe ratio, MSAC RANSAC + 4-pt DLT + SVD refit, Inverse warping + manual bilinear + 50/50 average blending). Nêu giả định homography và giới hạn thị sai/hoa văn lặp. |
| 03:45 – 05:00 | Slide 7 (Một pipeline, sáu phiên bản V0–V5) | Tóm tắt kiến trúc `Device-resident` từ V1 và lộ trình 6 phiên bản V0–V5 chạy từ cùng CLI `build/stitch --version <0..5>`, giới thiệu tối ưu V4 (gộp S6 một lượt) và V5 (chạy bất đồng bộ hai CUDA stream), chuyển sang Thành demo. |

### Phần 2: Live Demo chạy code trên Colab Tesla T4 (05:00 – 12:00 · Thành)

| Mốc | Slide / Màn hình | Nội dung trình bày |
|---|---|---|
| 05:00 – 06:00 | Slide 8 + Terminal Colab | Xác nhận phần cứng `nvidia-smi -L` (Tesla T4), kiểm tra `dataset/` và biên dịch `python3 scripts/build.py --compiler nvcc --require-t4 --target stitch`. |
| 06:00 – 08:30 | Terminal Colab + `scripts/live_demo.py` | Chạy `python3 scripts/live_demo.py --dataset dataset --site site2 --size small --versions 0 4 5 --runs 1`. Chỉ rõ log GPU, warm-up, thời gian từng stage S1–S6 và chênh lệch tốc độ trực quan giữa V0, V4 và V5 (`--v5-schedule dual`). |
| 08:30 – 10:15 | Slide 9–10 + Gallery output | Tóm tắt kiểm chứng đúng đắn (Slide 9: 6 ca synthetic RMSE ≤ 0,10 px, 10/10 ca thực Max RGB = 0, `compute-sanitizer` 0 lỗi, 0 byte rò rỉ), giới thiệu kết quả ảnh ghép đạt chuẩn `site1` và `site3` (Slide 10) và đối chiếu ảnh đầu ra V0/V4/V5. |
| 10:15 – 12:00 | Slide 11 + Terminal log `challenge/medium` | Phân tích trực quan ca thất bại trên cặp khó `de-challenge1` (Slide 11: ảnh S5 matches `challenge/medium` với outlier đỏ chằng chịt và 8 inlier xanh, ảnh ghép lệch `challenge/small`); giải thích hoa văn lặp lan can/trần gỗ gây suy biến $H$ và trả `[NumericalFailure] S6 warp_blend failed` đồng nhất ở V0–V5. Chuyển sang Đế phân tích hiệu năng. |

### Phần 3: Kết quả và phân tích hiệu năng (12:00 – 19:30 · Đế)

*(Chi tiết lời dẫn từng đoạn xem tại [video-performance-notes.md](video-performance-notes.md).)*

| Mốc | Slide / Màn hình | Nội dung trình bày |
|---|---|---|
| 12:00 – 13:30 | Slide 12–13 (Môi trường đo, Tổng hợp hiệu năng V0–V5) | Điều kiện đo chuẩn trên Tesla T4 (V0: 1 warm-up + 5 runs; GPU V1–V5: 4 warm-up + 5 runs để ổn định xung nhịp, toàn bộ đo trong cùng một phiên duy nhất). Bảng tổng hợp duy nhất cho cả 6 phiên bản trên đủ 3 độ phân giải: V0 → V1 (3,99×) → V2 (25,06×) → V3 (43,67×) → V4 (45,07×) → V5 (46,52× GM; `site2/large` từ 5897,7 xuống 60,0 ms, đều khớp V0). |
| 13:30 – 15:00 | Slide 14–15 (Dịch chuyển điểm nghẽn, Vì sao tối ưu S6 sau V3?) | Phân tích dịch chuyển điểm nghẽn: S5 chiếm 90–99% ở V1, giảm mạnh ở V2–V3, làm lộ diện S6 chiếm 45,9% tại `site2/large` (29,15 / 63,51 ms). Giải thích giới hạn Amdahl cho S6 (~1,30×). |
| 15:00 – 17:00 | Slide 16–17 (NSYS V4, NCU V4) | Phân tích V4: đối chiếu bảng NSYS V4 (3 pass → 1 renderer; S6 giảm 29,15 → 27,49 ms trên `site2/large`, GM 9 ca: S6 1,06×, tổng 1,03×, nhanh hơn 6/9 ca; lưu ý overhead profiler) với NCU (DRAM đọc+ghi tăng +26,0%, L2 hit giảm 76,2% → 70,8%, lưu ý `cudaMemset` V3 nằm ngoài counter). |
| 17:00 – 19:30 | Slide 18–19 (Đối chứng V5 theo độ phân giải, NSYS V5 & đánh đổi) | Phân tích V5 theo 3 độ phân giải: Pre-S4 tăng tốc ổn định 1,26–1,29× (GM **1,28×**, `site2/large` giảm 11,75 → 9,45 ms), nhanh hơn V4 ở **9/9** ca chuẩn (GM **1,03×**) khi warm-up 4 lượt, đối chứng Dual/Seq đạt **1,01×** GM (8/9 ca). Hình `nsys-v5.png` xác nhận overlap **16,6–24,5%** (2,05–2,89 ms) vs 0,0% ở V4/V5 seq và Peak VRAM tăng **+64,3 MiB** (nằm gọn trong 16 GB của T4, Max RGB = 0, 0 B rò rỉ); chuyển sang Chương. |

### Phần 4: Các tối ưu chính và bài học rút ra (19:30 – 24:30 · Chương)

| Mốc | Slide / Màn hình | Nội dung trình bày |
|---|---|---|
| 19:30 – 20:35 | Slide 20–23 (Chuyển mục, APOD, S5 V2/V3) | Đi theo vòng APOD, sơ đồ giả thuyết song song và ba nhóm cải tiến V3; giải thích lựa chọn thay vì đọc lại bảng số đo của Đế. |
| 20:35 – 21:40 | Slide 24 (S6 V4) | Chỉ sơ đồ ba thao tác → một lượt kết xuất và bảng bốn trường hợp nguồn hợp lệ. Giữ inverse warp, bilinear, average 50/50 và làm tròn; pixel đen vẫn là dữ liệu. Ít pass không chứng minh DRAM toàn S6 giảm. |
| 21:40 – 23:00 | Slide 25 (V5 hai nhánh) | Giải thích pre-S4 không lớn nhất nhưng có chi phí đã đo và A/B độc lập; tỷ trọng 21,44% thuộc probe T01. Chỉ prefix/suffix, ready, join trước S4; phân biệt đối chứng Dual/Seq với thay đổi sort. Sơ đồ không phải timeline đo. |
| 23:00 – 24:30 | Slide 26–28 (Bài học, kiểm chứng và kết) | Giải thích Amdahl, phạm vi counter và Total; đi theo status → H → canvas/offset → RGB. Nêu giới hạn homography và evidence đúng source. Kết trên slide 28. |

Lời nói chốt của Chương, cue theo từng slide và cách đọc thuật ngữ: [video-chuong-script.md](video-chuong-script.md). Slide 21–27 đã đổi từ bullet dài sang sơ đồ; tổng deck vẫn 28 slide. Mốc thời gian là mục tiêu tập nói, cần bấm giờ khi thu thử.

## 3. Danh mục tư liệu chuẩn bị trước khi quay

| Tư liệu | Nguồn trong repo | Dùng ở phần |
|---|---|---|
| Slide Beamer 16:9 chính thức | `slides/project.tex` → `build/slides/project.pdf` | Cả 4 phần |
| Ảnh A/B cho demo | `dataset/site2/small_left.jpg`, `small_right.jpg` | Phần 2 (Thành) |
| Panorama mẫu | `slides/assets/site2-large-panorama.jpg` | Phần 1 & 2 |
| Script Live Demo | `scripts/live_demo.py` | Phần 2 (Thành) |
| Bảng hiệu năng V4 & V5 | `slides/generated/v4-table.tex`, `v5-table.tex` | Phần 3 (Đế) |
| Hình profiling Nsight | `slides/generated/ncu-v4.png`, `nsys-v5.png` | Phần 3 (Đế) |
| Notebook báo cáo chính thức | `Group16_Final.ipynb` | Đối chiếu tổng thể |

Sau khi quay và biên tập, nhóm đăng video lên YouTube (Unlisted) và cập nhật đường dẫn vào `Group16_Final.ipynb` và `README.md`.
