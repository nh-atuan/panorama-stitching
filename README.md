<!-- Authors: Nguyen Ho Anh Tuan (23120185), Tran Huu Kim Thanh (23120166). External source: none. -->

# CSC14120 - Ghép ảnh Panorama song song trên GPU (Nhóm 16)

Đồ án cuối kỳ môn Lập trình song song (CSC14120), Khoa Công nghệ Thông tin, Trường Đại học Khoa học Tự nhiên, ĐHQG-HCM.

Chương trình `stitch` ghép hai ảnh chồng lấn (ảnh A và ảnh B) thành một ảnh panorama trong hệ tọa độ ảnh A. Cả sáu phiên bản từ `V0` (tuần tự CPU) đến `V1`–`V5` (CUDA trên GPU) chia sẻ cùng một pipeline 6 stage, cùng bộ tham số thuật toán và cùng file thực thi duy nhất thông qua cờ `--version`. Toàn bộ quá trình biên dịch, kiểm chứng đúng đắn, kiểm tra bộ nhớ và đo hiệu năng chính thức được thực hiện trên Google Colab GPU NVIDIA Tesla T4 (`sm_75`).

## 1. Thành viên Nhóm 16

| Thành viên | MSSV | Stage phụ trách |
|---|---|---|
| Nguyễn Hồ Anh Tuấn | 23120185 | S1 Preprocessing |
| Trần Hữu Kim Thành | 23120166 | S2 Keypoint Detection, S3 Feature Description |
| Lê Thượng Đế | 23120232 | S4 Feature Matching, S5 Homography Estimation |
| Lê Hà Thanh Chương | 23120195 | S6 Warping and Blending |

## 2. Tổng quan pipeline và các phiên bản (V0–V5)

```mermaid
flowchart LR
    IN["Ảnh trái (A) & Ảnh phải (B)"] --> H2D["H2D Transfer"]
    H2D --> S1["S1 Preprocessing<br/>Grayscale + Gaussian Blur"]
    S1 --> S2["S2 Keypoint Detection<br/>FAST-9 + 3x3 NMS + Top-K"]
    S2 --> S3["S3 Feature Description<br/>256-bit BRIEF"]
    S3 --> S4["S4 Feature Matching<br/>Brute-force Hamming + Lowe Ratio"]
    S4 --> S5["S5 Homography Estimation<br/>MSAC RANSAC + 4-pt DLT + Jacobi SVD"]
    S5 --> S6["S6 Warping & Blending<br/>Backward Bilinear + 50/50 Blend"]
    S6 --> D2H["D2H Transfer"]
    D2H --> OUT["Ảnh Panorama"]
```

Từ `V1` trở đi, toàn bộ bộ đệm trung gian được giữ trên bộ nhớ GPU (`device-resident`): chỉ truyền hai ảnh đầu vào (`H2D`) ở đầu pipeline và sao chép ảnh kết quả về Host (`D2H`) sau `S6`.

| Phiên bản | Thay đổi cài đặt chính |
|---|---|
| `V0` | Cài đặt C/C++ tuần tự thuần (đóng băng làm chuẩn kiểm chứng và tính speedup). |
| `V1` | CUDA cơ bản cho cả 6 stage với bộ đệm trung gian `device-resident`. |
| `V2` | Song song hóa `S5`: chấm điểm RANSAC song song, rút gọn inlier và refit trên GPU. |
| `V3` | Tối ưu vi kiến trúc `S5`: MSAC dùng warp-shuffle, giải DLT/SVD trên shared memory và chia batch. |
| `V4` | Tối ưu `S6`: gộp xóa nền, chép ảnh A và lấy mẫu/hòa trộn ảnh B thành một lượt kết xuất canvas. |
| `V5` | Tối ưu cuối cùng nhanh nhất cùng phiên trên Tesla T4: chạy bất đồng bộ hai CUDA stream cho nhánh `H2D` + `S1`–`S3` của hai ảnh A và B. |

Số liệu đo thời gian, speedup và kết quả profiling Nsight chi tiết nằm trực tiếp trong các cell đầu ra của notebook báo cáo `Group16_Final.ipynb`.

## 3. Cấu trúc kho mã nguồn

| Đường dẫn | Nội dung |
|---|---|
| `README.md` | Hướng dẫn cài đặt, biên dịch, chạy chương trình và danh sách tài nguyên nộp bài. |
| `Group16_Final.ipynb` | Notebook báo cáo cuối kỳ đầy đủ 10 mục theo yêu cầu đề bài, chạy trực tiếp bằng `Runtime -> Run all` trên Google Colab Tesla T4. |
| `src/` | Toàn bộ mã nguồn C/C++/CUDA của chương trình `stitch` (`main.cu`, `versions.h`, `common/`, `v0/` đến `v5/`). |
| `scripts/` | Script hỗ trợ biên dịch (`build.py`), tải và chuẩn hóa dữ liệu (`fetch_and_prepare_dataset.py`), chạy benchmark đa phiên bản (`run_benchmark.py`), vẽ biểu đồ (`plot_benchmark.py`) và hàm phụ trợ cho notebook (`notebook/`). |
| `tests/` | Bộ kiểm thử tự động cho `V0`, các stage/pipeline GPU `V1`–`V5` và script Python (`run_tests.py`). |
| `slides/` | Mã nguồn slide thuyết trình LaTeX Beamer (`project.tex`, `performance.tex`) và hình ảnh minh họa. |

## 4. Yêu cầu phần cứng và môi trường

- Phần cứng đích: GPU NVIDIA Tesla T4 (16 GB GDDR6, Compute Capability 7.5, kiến trúc `sm_75`) trên Google Colab. Chương trình cũng chạy được trên các GPU NVIDIA hỗ trợ `sm_75` trở lên khi điều chỉnh cờ `-arch`.
- Trình biên dịch: `nvcc` (CUDA Toolkit 12.x hoặc 13.x) cho bản đầy đủ `V0`–`V5`; `g++` (hỗ trợ C++11) nếu chỉ biên dịch và kiểm thử `V0` trên CPU.
- Thư viện C/C++/CUDA: chỉ sử dụng thư viện chuẩn C/C++, `stb_image.h` và `stb_image_write.h` (đi kèm trong `src/common/`), CUDA Runtime API, intrinsics phần cứng và NVTX v3 (liên kết `-ldl` trên Linux). Không sử dụng `Thrust`, `CUB`, `cuBLAS`, `cuSOLVER` hay `NPP`.
- Python (tùy chọn cho các script hỗ trợ và notebook): Python 3.11+ cùng `numpy`, `matplotlib`, `Pillow` (đã có sẵn trên Google Colab). Script profiling dùng `hashlib.file_digest` nên cần Python 3.11 trở lên.
- Công cụ kiểm tra và profiling trên Colab T4: `compute-sanitizer`, `nsys` (Nsight Systems) và `ncu` (Nsight Compute).

## 5. Hướng dẫn cài đặt, biên dịch và chạy

### 5.1. Chuẩn bị bộ dữ liệu

Bộ dữ liệu cuối kỳ gồm 3 địa điểm chuẩn (`site1`, `site2`, `site3`) và 1 cặp khó (`challenge`), mỗi cặp gồm 3 độ phân giải `small` (1280x720), `medium` (1920x1080) và `large` (3840x2160) cùng `manifest.csv`.

Có hai cách chuẩn bị thư mục `dataset/`:
- Tải trực tiếp thư mục `dataset_final` từ Google Drive (link ở Mục 7) và đặt thành thư mục `dataset/` ở gốc dự án.
- Hoặc tải ảnh gốc và tự động cắt 16:9, đổi kích thước kèm kiểm tra SHA-256 bằng script:

```bash
python3 scripts/fetch_and_prepare_dataset.py --out dataset
```

### 5.2. Chạy báo cáo trên Google Colab

Mở `Group16_Final.ipynb` trên Google Colab và chọn `Runtime -> Change runtime type -> T4 GPU`. Notebook hỗ trợ hai cách chạy với `Runtime -> Run all`:

- Cách 1 (tự động, không cần tải mã nguồn thủ công): chạy thẳng `Runtime -> Run all`. Khi thư mục làm việc của Colab (`/content`) chưa có `scripts/build.py`, cell khởi tạo sẽ tự động kéo đúng revision đã ghim từ kho Git công khai của Nhóm (`https://github.com/nh-atuan/panorama-stitching.git`), tải bộ dữ liệu từ Google Drive, biên dịch `build/stitch`, chạy kiểm chứng, benchmark `V0`–`V5` và hiển thị toàn bộ bảng, biểu đồ, ảnh kết quả.
- Cách 2 (thủ công, dùng trực tiếp mã nguồn từ gói bài nộp): tải hai thư mục `src/` và `scripts/` lên thư mục gốc làm việc của Colab (`/content/src/` và `/content/scripts/`), sau đó chạy `Runtime -> Run all`. Cell khởi tạo sẽ nhận diện sẵn `scripts/build.py` và chạy bằng chính mã nguồn cục bộ vừa tải lên (không kéo lại từ GitHub).

### 5.3. Biên dịch chương trình `stitch`

Chạy từ thư mục gốc bằng `scripts/build.py`:

```bash
# Biên dịch đầy đủ V0-V5 trên Google Colab Tesla T4
python3 scripts/build.py --compiler nvcc --require-t4

# In ra lệnh nvcc đầy đủ (không cần script để biên dịch thủ công)
python3 scripts/build.py --print-command
```

Nếu biên dịch trực tiếp bằng `nvcc` trên Linux/Colab không qua `scripts/build.py`:

```bash
mkdir -p build
nvcc -arch=sm_75 -std=c++11 -O2 --fmad=false \
  -Xcompiler=-ffp-contract=off,-fno-tree-vectorize,-fno-tree-slp-vectorize \
  -DPANORAMA_V5_IMAGE_API_AVAILABLE -Isrc \
  src/main.cu src/common/*.cpp src/v0/*.cpp \
  src/v1/common/*.cu src/v1/s*/*.cu src/v1/*.cu \
  src/v2/s5/*.cu src/v2/*.cu src/v3/s5/*.cu src/v3/*.cu \
  src/v4/s6/*.cu src/v4/*.cu src/v5/*.cu \
  -ldl -o build/stitch
```

File thực thi sau khi biên dịch nằm tại `build/stitch`.

### 5.4. Chạy ghép ảnh từ dòng lệnh (CLI)

Cú pháp chung:

```bash
./build/stitch <left_image> <right_image> <output_image> --version <0|1|2|3|4|5> [--runs N] [--debug] [--v5-schedule sequential|dual] [--v5-detail-csv path]
```

Mặc định `--runs` là `5`. Chương trình luôn chạy warm-up không tính giờ (1 lượt cho `V0`; với `V1`–`V5` chạy ít nhất 4 lượt và lặp tiếp đến khi đủ 300 ms, tối đa 32 lượt) trước khi đo `N` lượt chính thức, và không tính thời gian đọc/ghi ảnh đĩa vào thời gian pipeline. Bảng thời gian CSV được in ra `stdout`; thông tin chẩn đoán (khi bật `--debug`) được in ra `stderr`.

Ví dụ chạy ghép cặp `site1/large` với `V0`, `V4` và `V5`:

```bash
# V0 - Tuần tự CPU
./build/stitch dataset/site1/large_left.jpg dataset/site1/large_right.jpg build/pano_v0.png --version 0 --runs 5 --debug > build/v0_site1_large.csv

# V4 - Gộp kết xuất S6 trên GPU
./build/stitch dataset/site1/large_left.jpg dataset/site1/large_right.jpg build/pano_v4.png --version 4 --runs 5 --debug > build/v4_site1_large.csv

# V5 - Hai CUDA stream cho nhánh H2D + S1-S3
./build/stitch dataset/site1/large_left.jpg dataset/site1/large_right.jpg build/pano_v5.png --version 5 --v5-schedule dual --runs 5 --debug --v5-detail-csv build/v5_detail.csv > build/v5_site1_large.csv
```

### 5.5. Chạy benchmark đa phiên bản và kiểm thử

```bash
# Chạy benchmark V0-V5 trên cả 3 địa điểm chuẩn và cặp challenge
python3 scripts/run_benchmark.py --stitch build/stitch --dataset dataset --runs 5 --out results/bench --versions 0 1 2 3 4 5 --include-challenge

# Vẽ biểu đồ từ kết quả benchmark
python3 scripts/plot_benchmark.py --summary results/bench/v0/summary.csv --speedup results/bench/speedup.csv --out results/bench/plots

# Chạy toàn bộ bộ kiểm thử tự động trên Colab Tesla T4
python3 tests/run_tests.py --compiler nvcc --require-t4

# Kiểm tra lỗi truy cập và rò rỉ bộ nhớ GPU
compute-sanitizer --tool memcheck --leak-check full --error-exitcode 99 \
  ./build/stitch dataset/site1/small_left.jpg dataset/site1/small_right.jpg build/memcheck.png --version 5 --runs 1
```

## 6. Kết quả mong đợi

- Ảnh đầu ra: file panorama định dạng `.png`, `.jpg` hoặc `.jpeg` tại đường dẫn `<output_image>`. Trên tất cả 9 cấu hình chuẩn (`site1`–`site3`, cỡ `small`/`medium`/`large`) và `challenge/small`, các bản GPU `V1`–`V5` tạo khung canvas và pixel khớp hoàn toàn với `V0` (`Max RGB error = 0`).
- Bảng CSV đo thời gian trên `stdout`: gồm dòng tiêu đề, `N` dòng cho từng lượt chạy (`1..N`) và 2 dòng tổng hợp `Average`, `Minimum` (đơn vị ms):
  - `V0`: `Run_Index,S1_ms,S2_ms,S3_ms,S4_ms,S5_ms,S6_ms,Total_ms`
  - `V1`, `V3`, `V4`, `V5`: `Run_Index,S1_V<k>_ms,S2_V<k>_ms,S3_V<k>_ms,S4_V<k>_ms,S5_V<k>_ms,S6_V<k>_ms,Total_ms,H2D_ms,D2H_ms,Total_Kernel_ms`
  - `V2`: `Run_Index,S1_ms,S2_ms,S3_ms,S4_ms,S5_ms,S6_ms,H2D_ms,D2H_ms,Total_Kernel_ms,Total_ms`
- Log chẩn đoán trên `stderr` (khi bật `--debug`): hiển thị tên GPU (`GPU=Tesla T4`), cấu hình tham số, số keypoint ở `S2`/`S3`, số match ở `S4`, thống kê RANSAC và ma trận `H(B->A)` ở `S5`, kích thước canvas và offset ở `S6`.
- Hành vi ca thất bại: trên `challenge/medium` và `challenge/large`, mọi phiên bản `V0`–`V5` đều thoát khác 0 với thông báo `Error: [NumericalFailure]` ở `S6` do hoa văn lặp làm ma trận homography suy biến.

## 7. Tài nguyên và Video thuyết trình

- Bộ dữ liệu cuối kỳ (`dataset_final` trên Google Drive): https://drive.google.com/drive/folders/1_J_q5q-K1g7ZNnczTWvXBzwpOsof9ghL
- Video thuyết trình Nhóm 16 (YouTube, Unlisted): https://youtu.be/aFoBHbDtQTc
