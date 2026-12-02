<!-- Authors: Le Ha Thanh Chuong (23120195). External source: project slides, specifications, source code and reports cited below. -->

# Lời thuyết trình của Chương — Key optimizations and lessons learned

## 1. Quay màn hình nào, từ slide nào?

Kịch bản này đối chiếu bản `project.pdf` Chương cung cấp ngày 29/11/2026 và bản minh họa lại slide 21–27 được build từ `slides/project.tex`, đều gồm **28 trang**. Bản dùng để quay là `build/slides/project.pdf`. Số trang PDF trùng số slide ở chân trang.

**Chương quay slide là đủ cho phần được phân công.** Yêu cầu môn học áp dụng cho video chung: phải có phần chạy code trực tiếp 6–9 phút; [kịch bản nhóm](video-outline.md) giao phần đó cho Thành. Chương phụ trách giải thích tối ưu và bài học 4–6 phút, không cần chạy lại benchmark hoặc chuyển qua notebook. Nếu phần Thành chưa có live demo, nhóm vẫn phải bổ sung phần đó vào video chung; clip slide của Chương không thay thế nó.

Mở slide 20 trước khi thu, giữ 2–3 giây để dựng video. Chuyển sang 21 sau câu nhận phần. Trình bày lần lượt 21–27, rồi kết trên 28. Mốc dưới đây là mục tiêu luyện tập, không phải thời lượng đã đo bằng giọng đọc của Chương. Tập một lượt có bấm giờ; không tăng tốc đọc để ép đúng từng giây.

| Mốc trong clip | Slide | Việc cần làm |
|---|---|---|
| 0:00–0:20 | 20 → 21 | Nhận phần từ Đế, nêu cách nhóm chọn tối ưu. |
| 0:20–0:45 | 22 | Giải thích vì sao S5 được ưu tiên và V2 thay đổi gì. |
| 0:45–1:05 | 23 | Giải thích V3 giảm chi phí bên trong block. |
| 1:05–2:10 | 24 | Trọng tâm S6 V4: một pixel/thread, phép lấy mẫu và cách giữ đúng. |
| 2:10–3:30 | 25 | Vì sao chọn pre-S4; prefix/suffix, buffer riêng, join, sort và đối chứng. |
| 3:30–4:20 | 26 | Ba bài học: chọn đúng phần, đo đúng phạm vi, xét Total. |
| 4:20–4:55 | 27 | Thứ tự kiểm chứng, giới hạn và khả năng tái lập. |
| 4:55–5:00 | 28 | Lời kết; giữ slide thêm vài giây. |

## 2. Lời nói để luyện và thu âm

Chỉ đọc phần trích dẫn. Các câu in nghiêng là thao tác, không đọc thành tiếng. Cách xưng hô dùng “em” với giảng viên và “nhóm” khi mô tả công việc chung.

**S5 là Stage 5, đọc “giai đoạn năm”. V5 là Version 5, đọc “phiên bản năm”.** Vì vậy, “S5 V3” nghĩa là “giai đoạn năm ở phiên bản ba”, không phải hai cách gọi cùng một phiên bản. Bảng cách đọc ở mục 7 dùng để luyện trước khi thu.

### Slide 20 → 21 · 0:00–0:20

*Slide 20: nhận phần; chuyển ngay sang 21 sau câu đầu. Không đọc lại mục lục.*

> Cảm ơn Đế. Em là Chương, xin trình bày các lựa chọn tối ưu và bài học của nhóm.
>
> Nhóm làm theo chu trình APOD: đo để tìm điểm nghẽn, triển khai tối ưu, rồi kiểm tra lại kết quả. Sau mỗi phiên bản, nhóm đo lại để chọn phần cần xử lý tiếp.

### Slide 22 · 0:20–0:45

*Chỉ dòng căn cứ ở đầu, rồi đi theo sơ đồ: các cặp điểm → nhiều giả thuyết → chấm điểm/chọn → refit. Đọc RANSAC gần như “RAN-sắc”; DLT: “đi–eo–ti”; SVD: “es–vi–đi”.*

> S5 được ưu tiên vì ở V1, bước này chiếm hơn chín mươi phần trăm thời gian trên các ca chuẩn. Vì vậy, tối ưu những stage nhỏ trước sẽ ít tác động đến tổng thời gian.
>
> Ở V2, nhóm cho GPU đánh giá nhiều giả thuyết RANSAC song song. Phần tổng hợp điểm, đếm inlier và bước khớp lại ma trận từ các inlier cũng được xử lý trên GPU. Mục tiêu là khai thác công việc độc lập giữa các giả thuyết.

### Slide 23 · 0:45–1:05

*Chỉ lần lượt ba cột: các lane trong warp, scratch DLT/SVD và batch giả thuyết. Đây là sơ đồ khái niệm, không phải timeline hay ảnh đo GPU. Warp-shuffle: “wo(r)p SHẮ-phồ”; shared memory: “she(r)d ME-mờ-ri”.*

> Sang V3, nhóm giảm chi phí bên trong bước tính toán này. Warp-shuffle dùng để cộng dồn kết quả giữa các thread trong một warp; shared memory phục vụ giải DLT và SVD. Các giả thuyết được tổ chức theo batch để sử dụng GPU hiệu quả hơn.
>
> Khi S5 giảm thời gian, S6 trở thành phần đáng chú ý tiếp theo.

### Slide 24 · 1:05–2:10

*Chỉ chuỗi ba thao tác của V3, xuống kernel V4, rồi sang bảng bốn trường hợp bên phải. Bilinear: “bai-LI-ni-ờ”. Có thể nói “nội suy song tuyến tính” nếu thấy dễ hơn.*

> Đây là phần kết xuất S6 mà em phụ trách. Ở V3, canvas được xử lý qua ba thao tác: xóa nền, chép ảnh A, rồi lấy mẫu và trộn ảnh B.
>
> V4 gộp ba thao tác thành một lượt. Mỗi thread phụ trách một pixel đầu ra, xác định tọa độ trong ảnh A và chiếu ngược về ảnh B bằng ma trận nghịch đảo. Màu B được lấy bằng nội suy bilinear tự cài đặt.
>
> Nếu chỉ A hợp lệ thì lấy A; chỉ B hợp lệ thì lấy B; cả hai hợp lệ thì trộn năm mươi–năm mươi; không ảnh nào hợp lệ thì ghi nền đen. Tính hợp lệ dựa vào tọa độ, nên pixel đen trong ảnh gốc vẫn được tính là dữ liệu thật.
>
> Nhóm giữ nguyên canvas, offset, kiểm tra biên và làm tròn. Thay đổi nằm ở cách thực thi. Một lượt kết xuất giảm thao tác riêng, nhưng chưa đủ để kết luận lưu lượng DRAM toàn stage giảm; phần này phải kiểm tra bằng profiler.

### Slide 25 · 2:10–3:30

*Đọc ý lựa chọn ở đầu trước khi đi vào sơ đồ. Con trỏ đi theo prefix A/B → suffix → chờ cả hai → S4. Sau đó chỉ hai phần đối chứng/sort. Không mô tả độ dài hình vẽ như thời gian đo.*

> Sau V4, ở ca chính S6 vẫn chiếm tỷ trọng lớn. Nhóm chọn pre-S4 vì đây cũng là phần chi phí đã đo được, và hai ảnh còn bị xử lý lần lượt dù độc lập dữ liệu. Trong probe T01, phần này chiếm khoảng hai mươi mốt phần trăm ở ca chính. Vì vậy, V5 thử khai thác sự độc lập này; nhóm không khẳng định pre-S4 là bottleneck lớn nhất hay S6 đã hết dư địa.
>
> Như trên sơ đồ, A và B có stream, vùng nhớ tạm và bộ đếm riêng. Prefix gồm chép ảnh lên GPU, tiền xử lý và tìm ứng viên. Khi count_ready hoàn tất, host phát suffix: chọn top-K rồi tạo descriptor.
>
> Trước S4, stream điều phối chờ cả hai nhánh hoàn tất để matching không đọc đặc trưng còn đang ghi.
>
> Sort mới ở S2 dùng shared memory cho các bước trong tile; merge vượt tile vẫn cần global memory.
>
> Nhóm so sequential và dual trên cùng kernel, cùng cấu trúc bộ đệm để xét riêng lịch chạy. Còn V5 so với V4 bao gồm cả thay đổi sort. Mức cải thiện cuối cùng phải dựa vào Total đo được.

### Slide 26 · 3:30–4:20

*Chỉ ba cột từ trái qua phải: Amdahl, số lượt và DRAM, rồi overlap và Total. Không đọc công thức thành một chuỗi ký hiệu; chỉ giải thích ý nghĩa p và s nếu cần.*

> Từ các bước đó, nhóm rút ra ba bài học.
>
> Thứ nhất, ưu tiên theo thời gian đo được. S5 chiếm phần lớn ở V1 nên tối ưu S5 có tác động lớn. Khi phần còn lại chiếm tỷ trọng cao hơn, tăng tốc riêng một stage sẽ bị giới hạn theo Amdahl.
>
> Thứ hai, ít lượt xử lý chưa chắc ít truy cập DRAM. Counter đang so sánh chưa gồm memset V3, nên chưa đại diện toàn S6. Nhóm cần đối chiếu thêm timing toàn stage.
>
> Thứ ba, overlap chưa chắc làm Total giảm tương ứng. Hai stream dùng chung tài nguyên; S4 đến S6 và chép về host vẫn sau điểm hội tụ. Vì vậy, phải đo cả Total, chi phí điều phối và bộ nhớ.

### Slide 27 · 4:20–4:55

*Đi theo bốn ô kiểm chứng ở trên rồi chỉ hai phần giới hạn/tái lập bên dưới. Nếu trả lỗi thì đối chiếu mã lỗi, không tiếp tục so output không hợp lệ.*

> Về kiểm chứng, nhóm so theo thứ tự: trạng thái trả về, ma trận H, canvas và offset, rồi mới đến RGB. Nếu hình học đã khác thì cần tìm nguyên nhân trước khi so màu.
>
> Đầu ra khớp V0 vẫn có thể ghép sai ở cảnh khó, vì homography còn hạn chế với thị sai và hoa văn lặp. Do đó, nhóm đánh giá cả ảnh thành công lẫn ca trả lỗi.
>
> Kết quả cần gắn với SHA source, manifest dữ liệu và log để có thể kiểm tra, chạy lại.

### Slide 28 · 4:55–5:00

*Không đọc danh mục tài liệu. Nhìn webcam nếu có; giữ slide sau lời kết.*

> Em xin kết thúc phần trình bày của nhóm. Cảm ơn thầy và các bạn đã theo dõi.

## 3. Slide 21–27 đã đồng bộ và minh họa lại

Đã sửa trực tiếp `project.tex`, giữ tiêu đề, theme, tỷ lệ 16:9 và tổng số 28 slide. Phần 21–27 thay các đoạn bullet dài bằng sơ đồ vector, bảng ngắn và các cột có ý chính. Các slide 1–20 và 28 không đổi nội dung. Sơ đồ phục vụ giải thích thuật toán/phụ thuộc, không được nhận là ảnh profiler hoặc dùng suy ra thời lượng.

| Slide | Nội dung đã sửa |
|---|---|
| 21 | Chu trình APOD bốn bước với mũi tên đo lại; lộ trình V1–V5 ở dưới. |
| 22 | Sơ đồ nhiều giả thuyết RANSAC song song, chọn mô hình và refit. |
| 23 | Ba cột: warp-shuffle, scratch shared-memory DLT/SVD, batch. |
| 24 | Sơ đồ ba thao tác → một lượt kết xuất; bảng bốn trường hợp nguồn hợp lệ. |
| 25 | Ghi rõ pre-S4 không lớn nhất nhưng có chi phí đã đo, hai nhánh độc lập. Sơ đồ A/B hội tụ trước S4 và hai phần đối chứng/sort. Số 21,44% là Total probe T01, không phải Total production. |
| 26 | Ba cột bài học với công thức Amdahl và hai quan hệ không thể suy trực tiếp: ít pass → DRAM, overlap → Total. |
| 27 | Chuỗi status → H → canvas/offset → RGB; hai phần ngắn về chất lượng và tái lập. |

Không đọc phần thuật ngữ hoặc ghi chú build khi quay. Scheduler không yield được giữ ngoài lời nói chính để đủ thời lượng; khi được hỏi có thể giải thích host hiện query event bằng busy polling, không phải GPU tự quyết định phát suffix.

## 4. Cách thu để dễ ghép với ba thành viên

1. Chốt PDF chung trước khi thu. Phần 3 của Đế cũng cần dùng đúng nhãn nguồn của số liệu; lời nói Chương không sửa được claim sai đã xuất hiện ở slide trước.
2. Tập toàn phần một lần, đo thời lượng thật. Nếu quá 5 phút 30 giây, rút slide 22–23 trước; giữ thời gian giải thích S6, đối chứng V5 và kiểm chứng. Nếu ngắn hơn 4 phút, nói chậm và giải thích rõ hơn thao tác pixel ở slide 24.
3. Quay 1080p/30 fps, tắt thông báo. Nếu dùng webcam, đặt ở vùng trống và kiểm tra riêng slide 28 để không che tài liệu tham khảo. Không đặt hộp webcam cố định lên chân trang hoặc chữ.
4. Có thể thu ba đoạn: `Chuong_01_APOD_S5` (20–23), `Chuong_02_S6_V5` (24–25), `Chuong_03_Lessons_Conclusion` (26–28). Giữ 2–3 giây yên ở đầu/cuối mỗi đoạn. Khi ghép, chỉ để câu chào kết ở đoạn cuối.
5. Nghe lại bằng tai nghe: tiếng rõ, không vấp tên thuật toán, không đọc số khác slide, không có màn hình riêng tư lọt vào hình. Kiểm tra đoạn cắt không làm mất quan hệ “vì sao → thay đổi gì → giữ đúng thế nào”.
6. Upload vào thư mục Chương trong [Drive video P12](https://drive.google.com/drive/folders/1jXTXTSCKMdpBjCKTTZO1RJ3P3UOb7wCx?usp=sharing). Đây là bước Chương tự thực hiện; tài liệu này không upload file.

## 5. Các câu nên sẵn sàng giải thích khi bảo vệ

| Câu hỏi | Ý trả lời ngắn |
|---|---|
| Vì sao không dựa vào màu đen để biết canvas đã có ảnh A? | Pixel đen có thể là dữ liệu hợp lệ. Phải xác định bằng miền tọa độ ảnh A. |
| Vì sao warp ngược? | Mỗi thread biết pixel đầu ra cần ghi và tìm ngược vị trí lấy mẫu; tránh việc nhiều pixel nguồn tranh chấp cùng vị trí đầu ra. |
| Gộp S6 có đổi thuật toán không? | Giữ geometry, bilinear, average 50/50 và làm tròn; thay cách đọc/ghi và tổ chức kernel. |
| Vì sao có sequential khi đã làm hai stream? | Là đối chứng dùng cùng API, kernel và cấu trúc buffer, giúp phân biệt lợi ích lịch chạy với các thay đổi implementation khác. |
| Hai stream có chắc chạy nhanh gấp đôi? | Không. Chúng chia sẻ tài nguyên; chỉ một phần pipeline có thể overlap và còn chi phí host, hội tụ, S4–S6, D2H. |
| Vì sao không tiếp tục tối ưu S6 mà chọn pre-S4? | Không khẳng định S6 hết dư địa. T01 đã đo pre-S4 có chi phí đáng kể, A/B độc lập và lịch chạy có thể cải tiến. Đây là một thử nghiệm có căn cứ; cần đo hiệu quả thực tế. |
| Pre-S4 không lớn nhất thì V5 có sai đề? | Đề yêu cầu ý tưởng chính xuất phát từ hạn chế đã đo, không bắt buộc nó lớn nhất; còn cho phép bản sau chậm hơn nếu phân tích trung thực. Vẫn phải giữ tính đúng và phép đo hợp lệ. |
| Max RGB = 0 có nghĩa panorama đúng hoàn toàn? | Chỉ cho biết output khớp baseline trên tập ca đã so. Chất lượng căn chỉnh vẫn phụ thuộc H và dữ liệu. |
| Compute Sanitizer không có lỗi có chứng minh không còn lỗi? | Chỉ xác nhận không phát hiện lỗi trong các đường chạy, tool và cấu hình đã kiểm. Cần lưu đúng lệnh và SHA. |

## 6. Nguồn đối chiếu

- PDF `C:/Users/ASUS/Downloads/project.pdf`, 28 trang; đã đọc nội dung và kiểm tra hình thức trang 20–28.
- [Kịch bản phân vai hiện hành](video-outline.md), Phần 4; [đề cuối kỳ](../docs/specs/CSC14120_2026_Final%20Project.md), mục 5.1: thời lượng, live demo và video chung.
- [Source S6 V4](../src/v4/s6/v4_warp_blend.cu), [scheduler V5](../src/v5/v5_pipeline.cu), [sort V5](../src/v5/v5_image_branch.cu).
- [APOD S6 V4](../docs/report/p9-t05-v4-apod.md), [baseline T01](../docs/report/p10-t01-pres4-baseline.md), [APOD V5 lịch sử](../docs/report/p10-t05-v5-apod.md).
- [Rà soát notebook và provenance 29/11](../docs/report/final-notebook-review-20261129.md): phân biệt archive 23/11 với bảng slide 25/11.
- [Bài gốc RANSAC của Fischler–Bolles](https://graphics.stanford.edu/courses/cs233-20-spring/ReferencedPapers/ransac.pdf) và [giáo trình MIT về homography/DLT](https://visionbook.mit.edu/homography.html) dùng để đối chiếu tên và vai trò thuật toán.

## 7. Cách đọc và nghĩa của thuật ngữ

Phần gợi âm dưới đây dành cho người nói tiếng Việt, **không phải phiên âm IPA hay quy định cách phát âm duy nhất**. Chữ in hoa đánh dấu chỗ nhấn gần đúng. Với từ viết tắt như DLT và SVD, đọc từng chữ cái tiếng Anh. Không cần đọc tên đầy đủ bằng tiếng Anh trong video; hiểu nghĩa rồi dùng tên ngắn hoặc từ tiếng Việt cho tự nhiên.

### 7.1 Các từ cần nắm chắc

| Trên slide/script | Gợi âm để luyện | Nghĩa trong đồ án / cách nói dễ hơn |
|---|---|---|
| S5 / Stage 5 | “giai đoạn năm”; tiếng Anh gần “stâyj fai-v” | Bước ước lượng homography. S6 là bước warp và blend. |
| V3 / Version 3 | “phiên bản ba” | Phiên bản cài đặt; khác số thứ tự stage. |
| RANSAC | **RAN-sắc** | **RANdom SAmple Consensus**: thử mô hình từ các mẫu nhỏ ngẫu nhiên rồi kiểm tra mức phù hợp với dữ liệu, để giảm ảnh hưởng của outlier. Ở đây mỗi giả thuyết H dùng bốn cặp điểm. Không phải phép bảo đảm loại hết điểm sai. |
| MSAC | gần **em-sắc** | Biến thể chấm điểm mô hình bằng tổng sai số đã chặn ngưỡng. Trong code nhóm, cộng `min(sai số chiếu², ngưỡng²)` trên các cặp điểm. |
| DLT | **đi – eo – ti** | **Direct Linear Transform**: lập hệ phương trình tuyến tính từ các cặp điểm để ước lượng H. Cụm Direct Linear Transformation cũng thường được dùng. Trong nhóm, giải hệ đồng nhất bằng SVD. |
| SVD | **es – vi – đi** | **Singular Value Decomposition**: phân rã giá trị kỳ dị. Dùng lấy vector nghiệm tương ứng giá trị kỳ dị nhỏ nhất của hệ DLT. |
| Jacobi SVD | gần **dờ-KÂU-bi**, rồi “es–vi–đi” | Một cách tính SVD bằng các phép quay Jacobi. Có thể nói “thuật toán Jacobi để tính SVD”. |
| bilinear | **bai-LI-ni-ờ** | **Nội suy song tuyến tính**: phối hợp bốn pixel lân cận theo khoảng cách ở hai chiều. Đây là cách nói tiếng Việt nên dùng nếu khó đọc tiếng Anh. |
| homography | gần **hờ-MO-grờ-fi** | Ma trận biến đổi xạ ảnh 3×3; trong hợp đồng nhóm, H ánh xạ tọa độ B về A. Có thể nói “ma trận H” sau lần giới thiệu đầu. |
| H inverse / H⁻¹ | “H nghịch đảo” | Khi H đưa B → A, H⁻¹ dùng để tìm vị trí trong B từ hệ tọa độ A. |
| inlier / outlier | **IN-lai-ờ / AO-tlai-ờ** | Cặp điểm phù hợp / không phù hợp với mô hình theo ngưỡng sai số. Không đồng nhất inlier với điểm chắc chắn đúng trong thực tế. |
| refit | **ri-FÍT** | Ước lượng lại mô hình trên tập inlier đã chọn. Có thể nói “khớp lại ma trận”. |

### 7.2 Các từ GPU và kết xuất

| Thuật ngữ | Gợi âm để luyện | Có thể nói trong video |
|---|---|---|
| APOD | Đọc từng chữ: “ây – pi – âu – đi” | “Chu trình đo, song song hóa, tối ưu và kiểm chứng trước khi chấp nhận.” Đây là cách diễn đạt các bước trong dự án. |
| CUDA | **KU-đa** | “CUDA”. |
| GPU | **dji – pi – iu** | “GPU”; không cần đọc đầy đủ Graphics Processing Unit. |
| kernel | **KƠ-nồ** | “Hàm tính toán chạy trên GPU”. |
| thread / block | **thred / blóc** | “Thread” và “block”; phát âm th nhẹ, không đọc thành “tờ-rét”. Có thể nói “mỗi luồng tính toán phụ trách một pixel” ở lần đầu. |
| pixel / canvas / offset | **PÍC-sồ / CAN-vờs / ÓP-sét** | “Điểm ảnh / khung ảnh đầu ra / độ dịch”. |
| inverse warping | gần **IN-vơrs WO(r)-ping** | “Chiếu ngược” hoặc “warp ngược”. |
| blending | **BLEN-đing** | “Hòa trộn màu”; average blending là trộn trung bình. |
| RGB | **a(r) – dji – bi** | Ba kênh đỏ, lục, lam. Có thể nói “sai khác màu” khi không cần đọc tên kênh. |
| warp-shuffle | gần **wo(r)p SHẮ-phồ** | Trao đổi giá trị giữa các thread trong cùng warp; dùng cho bước cộng dồn. |
| shared memory | gần **she(r)d ME-mờ-ri** | “Bộ nhớ dùng chung trong block”. |
| global memory | **GLÂU-bồ ME-mờ-ri** | “Bộ nhớ global”; không gọi shared memory là bộ nhớ chung của toàn GPU. |
| batch | gần **bét-ch** | “Một lô giả thuyết”. |
| bitonic sort | **bai-TON-ik so(r)t** | Thuật toán sắp xếp bằng các bước so sánh–đổi chỗ; trong V5 dùng khóa score và raster để giữ thứ tự xác định. |
| stream / dual stream | **strim / ĐU-ồ strim** | “Stream / hai stream”. Hai stream không đồng nghĩa hai GPU. |
| prefix / suffix | **PRI-fíchs / SẮ-fíchs** | “Phần đầu / phần sau của mỗi nhánh”. |
| scratch buffer | gần **skrét-ch BẮ-phờ** | “Vùng nhớ tạm riêng”. |
| pinned memory | **pind ME-mờ-ri** | “Bộ nhớ host được ghim trang”, dùng nhận count bất đồng bộ trong thiết kế này. |
| event / join | **i-VENT / djoin** | “Sự kiện / điểm hội tụ”. |
| top-K | “tóp kây” | Chọn K keypoint có thứ tự ưu tiên cao nhất theo khóa của nhóm. |
| sequential / dual | **si-KWEN-shồ / ĐU-ồ** | “Chạy lần lượt / chạy hai nhánh”. |
| overlap / Total | **âu-vờ-LÁP / TÂU-tồ** | “Chồng lấp / tổng thời gian”. |
| end-to-end | “end tu end” | “Thời gian đầu–cuối”; trong benchmark nhóm, không gồm đọc/ghi ảnh trên đĩa. |
| Amdahl | gần **AM-đal** | “Định luật Amdahl”: phần chưa tăng tốc giới hạn mức cải thiện toàn chương trình. |
| profiler / profiling | **PRÂU-fai-lờ / PRÂU-fai-ling** | “Công cụ / quá trình phân tích hiệu năng”. |
| Nsight Compute | **IN-sait kờm-PIUT** | Công cụ đo counter GPU; không phải “en-sai”. |
| DRAM / VRAM | “đi-ram / vi-ram” | “Bộ nhớ DRAM / bộ nhớ đồ họa”. |
| D2H / H2D | “đi-tu-âych / âych-tu-đi” | Dễ nhất nói “chép về host / chép lên device”. |
| SHA / manifest | “sha”, hoặc “es–âych–ây” / **MA-ni-fest** | “Mã định danh source / danh sách ảnh kèm hash”. |
| NumericalFailure | gần **niu-ME-ri-cồ FÂY-liờ** | “Lỗi số học”. Không cần đọc nguyên tên enum khi nói về ca lỗi. |

### 7.3 Ba câu luyện trước khi quay

1. “Ở **giai đoạn năm**, nhóm dùng **RAN-sắc** để ước lượng ma trận H, sau đó khớp lại bằng **đi–eo–ti** và **es–vi–đi**.”
2. “Ở **giai đoạn sáu**, mỗi thread chiếu ngược về ảnh B và lấy màu bằng **nội suy song tuyến tính**, tức **bai-LI-ni-ờ**.”
3. “Ở **phiên bản năm**, hai **strim** có bộ đệm riêng; nhóm so **chạy lần lượt** với **chạy hai nhánh** để đánh giá riêng hiệu quả lịch chạy.”

Phần này dành cho luyện tập, không chèn nguyên bảng thuật ngữ vào video hoặc vào slide 24–27.
