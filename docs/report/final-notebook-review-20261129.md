<!-- Authors: Le Ha Thanh Chuong (23120195). External source: repository code, project specifications, and evidence cited below. -->

# Rà soát notebook cuối kỳ — 29/11/2026

## 1. Kết luận và phạm vi

`Group16_Final.ipynb` đã được cập nhật theo source `71e32aaeb9223046b52969fab20681541c67bdab`, gồm shared-memory bitonic sort và scheduler V5 không gọi `std::this_thread::yield()`. Notebook có thể hoàn thiện mô tả implementation, cấu trúc trình bày và các bảng đã có nguồn ngay. Việc xác nhận correctness, tốc độ và mức overlap của revision mới vẫn cần evidence tương ứng; bảng tổng hợp trong slide không thay thế raw CSV, regression log hoặc timeline.

Đợt sửa này không thay đổi production CUDA, số liệu trong evidence cũ hoặc kết quả chạy T4 đã lưu. Notebook nguồn giữ output rỗng; bản nộp cần chạy lại và lưu output. Nhánh làm việc: `codex/final-notebook-sync`, base `71e32aa`.

## 2. Hai link Drive cung cấp bằng chứng gì?

- [File evidence](https://drive.google.com/file/d/1daQlLmHDgAadRPFRcJGxXVJm59xcmlyG/view): `Group16_P10_T05_Evidence.zip`, 4.479.862 byte, SHA-256 `e80a7e9ed2932139a13271264a631c9ba3e2171a36b6e6cf20528e614f41ade7`.
- [Thư mục V5](https://drive.google.com/drive/folders/1QSOvwk8Xjp9x5udyOj-a-Sy83ux4p6TG): thư mục con benchmark chứa cùng ZIP; thư mục profiling chưa có file tại thời điểm kiểm tra.
- Archive có source `26c8f241e056a7cf5e0c5bb0d85f036d9eafd9e1`, hoàn tất lúc `2026-11-23T06:47:04.144019+00:00`. Hash trùng [báo cáo P10-T05](p10-t05-v5-apod.md).

Hai link đúng với bằng chứng P10-T05 ngày 23/11, trước thay đổi sort. Chưa thấy raw evidence ngày 25/11 trong các link này hoặc những file Git đã kiểm tra.

Cell mới kiểm hash trước khi đọc ZIP, không giải nén hoặc thực thi nội dung archive. Cell đối chiếu summary với 45 log timing, 18 sidecar Pre-S4 và 10 log paired-block. Nó kiểm Average/Minimum và số lượt đo bằng parser CSV của dự án, rồi tính lại thống kê cho chín cấu hình chuẩn; challenge được tách riêng.

| Chỉ số từ archive 23/11 | Kết quả tính lại |
|---|---:|
| GM V5/V0 theo định nghĩa summary P10 | 49,876353× |
| GM V5/V4 theo định nghĩa summary P10 | 1,068641× |
| GM dual/sequential | 1,036415× |
| GM Pre-S4 sequential/dual | 1,256450× |
| Median tỉ số V4/V5 của năm paired blocks | 1,066623× |
| Số paired blocks có lợi | 3/5 |

Summary P10 dùng V0/V4 từ benchmark chung và V5 từ lượt đối chứng trong cùng phiên. Cell giữ riêng V5 của benchmark chung, không hoán đổi hai phép đo. Việc tính lại CSV không phải chạy lại GPU; chỉ số NSYS trong báo cáo cũng chưa được phân tích lại độc lập từ SQLite trong đợt này.

## 3. Source và số liệu mới được trình bày thế nào?

[Slide README](../../slides/README.md) ghi phiên đo 25/11/2026, Tesla T4, source `f6dc3ee`, một warm-up V0 và bốn warm-up GPU, sau đó năm lượt đo. Phần production `src/` và `scripts/build.py` của SHA này giống pin `71e32aa`; điều đó xác nhận phạm vi source, không xác nhận số đo.

Cell `v5-slide-results` đọc trực tiếp [performance.tex](../../slides/performance.tex) và [v5-table.tex](../../slides/generated/v5-table.tex), kiểm schema/số hữu hạn, rồi in hash ba file nguồn. Giá trị là bảng đã làm tròn do slide công bố:

| Chỉ số slide 25/11 | Giá trị |
|---|---:|
| GM V4/V0 trên chín ca chuẩn | 45,07× |
| GM V5/V0 trên chín ca chuẩn | 46,52× |
| GM V5/V4 | 1,03× |
| GM dual/sequential | 1,01× |
| GM Pre-S4 sequential/dual | 1,28× |
| V5 Total, site2/large | 60,0 ms |

Không lấy tỉ số hai mean theo độ phân giải để thay GM của các tỉ số từng ca. Các nhãn “khớp V0” trong slide được coi là claim của nguồn khi chưa có regression log đúng SHA. Không dùng timeline 23/11 làm bằng chứng overlap cho sort mới.

Protocol của notebook hiện chạy một warm-up nội bộ và năm lượt đo, đúng CLI hiện hành. Nó không tự nhận đã thực hiện bốn warm-up GPU của phiên slide. Bảng mục 7 lấy dữ liệu cùng batch của chính notebook, không ghép CSV từ hai ngày.

## 4. Những phần notebook đã điều chỉnh

- Giữ 43 cell ID gốc, thứ tự mười mục và các anchor; bổ sung 16 cell, tổng cộng 59 cell với 24 cell code.
- Mô tả V5 theo bottleneck, ý tưởng, cài đặt, kết quả và phân tích. Nêu prefix/suffix từng ảnh, pinned count, sự kiện hội tụ, shared-memory tile sort, các bước merge xa còn dùng global memory và chi phí busy polling.
- Phân biệt lợi ích kernel sort với concurrency: V5/V4 gồm cả hai thay đổi; dual/sequential trên cùng implementation dùng để xét lịch chạy.
- Tách ba nguồn kết quả: archive 23/11, bảng slide 25/11 và batch do notebook đang chạy tạo ra. Kết luận V4 production/V5 case study cũ giữ phạm vi lịch sử.
- Thêm Markdown dẫn trước các cell đọc evidence/code; rút output tổng hợp P10 về những chỉ số cần phân tích.
- Thêm ảnh correspondence lịch sử để giải thích vùng khó. Ảnh được ghi nguồn rõ, không nhận là trace của lần chạy hiện tại.
- Cập nhật pin notebook và wrapper acceptance; đóng gói đủ bảng TeX, README slide và ảnh minh họa để source ZIP chạy được.
- Giữ trích dẫn tại chỗ cho source nhóm và tài liệu NVIDIA về stream/pinned memory. Các thông số của thuật toán, ngưỡng geometry và ngưỡng đối chiếu phiên bản vẫn được phân biệt.

## 5. Đối chiếu yêu cầu nộp

Nguồn bắt buộc: [Final Project specification](../specs/CSC14120_2026_Final%20Project.md), mục 4.2, 5.1, 5.2 và 6.

| Yêu cầu | Trạng thái và việc còn lại |
|---|---|
| Mười mục, đóng góp theo stage/version | Có; giữ cấu trúc và cập nhật phần đóng góp V5. |
| Phương pháp, code, timing và phân tích V0–V5 | Có cell tương ứng; V5 mới chưa có raw evidence độc lập của phiên 25/11. |
| Năm phần cho mỗi bản tối ưu | Đã làm rõ, đặc biệt V5. |
| Timing GPU/CPU, I/O ngoài phép đo, ít nhất năm lần đo | Dùng runner/CLI hiện có; notebook ghi riêng protocol lịch sử và protocol hiện tại. |
| So sánh cùng GPU, cùng phiên | Bảng hiện tại đọc một batch; bảng lịch sử luôn có nhãn phiên/source riêng. |
| Chứng cứ profiling cho bản tối ưu mới | Có profiling các bản cũ; cần trace/counter đúng source cho shared-memory sort/scheduler mới để chốt hiệu quả. |
| Gallery ảnh nhóm và ca thất bại | Có; correspondence bổ sung chỉ là minh họa có nguồn. |
| Panorama của cặp mẫu môn học | Chưa tìm thấy cặp input chính thức trong repo; cần bổ sung input và kết quả thật, không dùng ảnh minh họa thay thế. |
| Run all trên Colab trống, lưu mọi output | Cần chạy lại T4 với notebook đã sửa và pin mới. Lượt nghiệm thu trước không thay thế bước này. |
| Mọi số trong lời văn từ output | Bảng bổ sung được đọc/tính bằng code; cần đối chiếu lần cuối trên bản đã chạy, kể cả lời văn các mục cũ. |
| PDF bản nộp | Đã thử xuất phần sửa trên CPU; PDF toàn bộ cần xuất từ notebook T4 đã chạy đủ. |
| Video 20–30 phút, YouTube Unlisted, link notebook và README | Chưa có URL để điền. |
| Tài liệu tham khảo và khai báo AI | Có phần tham khảo/Codex; nhóm cần xác nhận thêm công cụ thành viên khác thực sự dùng. |

## 6. Kiểm tra cục bộ

- Schema nbformat, cú pháp toàn bộ cell code, cell ID/anchor và đường dẫn tài liệu được kiểm tra; notebook nguồn không có output giả hoặc execution count.
- Bộ test bổ sung chạy thực tế các cell CPU, đọc lại ZIP đúng hash và thay đổi fixture bảng slide để kiểm tra số hiển thị đi theo nguồn. Test cũng bắt thiếu hàng, trùng hàng, giá trị không hợp lệ và ZIP sai hash.
- Source packaging/acceptance được kiểm tra để phát hiện asset hoặc local reference còn thiếu.
- Bản xem trước CPU chỉ gồm các phần sửa đã được thực thi bằng kernel riêng và xuất PDF. Bước này kiểm cách đọc bằng chứng và trình bày, không build/chạy CUDA và không chứng nhận nghiệm thu GPU.
- `build/p11-venv/Scripts/python.exe tests/run_tests.py --group python`: đạt 25 suite, 278 test. Các fixture tạo Git repository tạm cần chạy ngoài sandbox; lượt sandbox ban đầu bị chặn tại `git init`.
- Bản CPU preview thực thi 12 cell rồi xuất PDF 10 trang. Đã render và xem cả 10 trang: tiếng Việt và bảng đọc được, không phát hiện tràn ngang hoặc thiếu bảng. Renderer cũng báo `clipping_candidates: []`. Đây không phải PDF nộp cuối và không thay phép thử T4.
- `git diff --check` đạt; không đưa build log, PDF preview hoặc ZIP raw vào Git.

## 7. Thứ tự hoàn thiện

1. Nhận raw CSV, manifest, regression/memcheck và profiling đúng SHA của phiên 25/11 nếu nhóm còn lưu. Nếu không có, chạy lại trên source đã ghim; giữ bảng slide ở mức tổng hợp có nguồn.
2. Chạy wrapper acceptance trên Colab T4 trống; kiểm tra status, geometry, RGB, CSV và các kết quả mới trước khi kết luận V5.
3. Bổ sung cặp ảnh mẫu môn học, xác nhận khai báo AI và điền link video thật.
4. Đọc notebook có output, đối chiếu mọi số trong lời văn rồi xuất PDF toàn bộ. Đóng gói đúng source, notebook, PDF, README và slide theo yêu cầu nộp.
