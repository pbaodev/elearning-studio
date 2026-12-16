# Phase 4: Đánh giá + SCORM, báo cáo

Ngày 16/12/2026. Phạm vi lấy từ [GAP-ANALYSIS.md](GAP-ANALYSIS.md) §9 và §14 (Phase 4). Các quyết định áp dụng:

- **Q2:** mặc định một SCO cho cả khóa, có thể chọn mỗi bài một SCO.
- **Q3:** đề chính thức chỉ đi qua QTI; Quiz cuối bài không tính điểm khóa.
- **Q10:** AI không sinh Thực hành.

Thiết kế chi tiết nằm ở [STUDIO.md](STUDIO.md) §6b.

## 1. Thay đổi

**Dữ liệu (migration `0009_question_bank`)**

- Bảng mới `questions` (Question Bank), gồm các cột:
  - `org_id`, `kit_id`, `lesson_id`, `origin_id` (đề đã tạo ra câu).
  - `type`, `level` (độ khó 1–3), `q`, `body` (toàn bộ câu), `objective_ids`, `unit_ids`, `src`, `approved`.
  - `status`: `active` hoặc `archived`.
- Trong đề, `content.quiz.questions` vẫn là bản chụp có phiên bản; mỗi câu mang thêm `bankId`.
- Seed đưa câu của các đề mẫu vào ngân hàng và gắn `bankId` cho cả bản đã xuất bản, nên phát hành lần đầu không tạo phiên bản mới.

**Question Bank (`app/modules/exams/bank.py`)**

Mỗi lần lưu nội dung đề, ngân hàng được đồng bộ như sau:

| Trường hợp | Kết quả |
|---|---|
| Câu mới | Tạo dòng mới, `originId` là đề này |
| Câu của chính đề bị sửa | Cập nhật dòng |
| Câu lấy từ đề khác bị sửa | Tách thành câu mới, câu gốc giữ nguyên |
| Đề gốc bỏ câu | Câu chuyển `archived` |

Trình soạn tự lưu nhưng không nhận lại `bankId`, nên câu của đề gốc cũng được nhận ra theo `id` câu. Nhờ vậy không sinh dòng trùng.

**API**

- `GET /api/exams/questions`: lọc theo `kitId`, `lessonId`, `type`, `level`, `approved`, `q` (tìm không dấu). Mỗi câu kèm `usedIn`: các đề đang dùng câu đó.
- `POST /api/exams/:id/questions/import {questionIds}`: chép câu vào đề, tối đa 50 câu. Câu đã có trong đề thì bỏ qua.

**Đề rút từ ngân hàng**

- `ExamSpec.fromBank`: tạo Đánh giá cuối khóa theo ma trận. Mỗi ô lấy trước câu đã duyệt của khóa (tối đa số câu × hệ số dự phòng, không lấy câu của chính đề). AI chỉ soạn phần còn thiếu.
- QTI xuất theo ma trận như cũ, nên câu rút từ ngân hàng vào thẳng `assessmentSection`.

**SCORM (`lms_export/scorm.py`)**

- Đánh giá cuối khóa không bao giờ vào gói SCORM. Mục "bỏ qua" ghi lý do: làm trên LMS qua QTI.
- Lesson Quiz có `offlineQuiz.mustPass` (thay `graded`), được chấm tại chỗ trong trình học. Phải đạt thì mục mới tính là xong, nhưng điểm không báo về LMS.
- Gói không có `masteryscore` và không báo `cmi.core.score`; LMS chỉ nhận completed / incomplete.
- Mỗi item có `key` ổn định (8 ký tự đầu của id) và `minutes`. Tiến độ lưu theo `key`, nên đổi thứ tự bài vẫn giữ đúng tiến độ.
- Có hai chế độ, chọn bằng `?sco=single|lesson` trên cả tải gói lẻ lẫn tải gói của release:

| Chế độ | Manifest | Ghi chú |
|---|---|---|
| `single` (mặc định) | Một item | Cây bài nằm trong trình học |
| `lesson` | Mỗi bài một item, `parameters="?lesson=<id>"` | Tên tệp có `-theo-bai` |

**Trình học SCORM (`apps/web/src/scorm`)**

- Đọc `?lesson` để chỉ hiện bài của SCO đó. Mục lục có tiêu đề từng bài, số mục đã xong và số phút.
- Tiến độ lưu dạng v2 theo `key`; bản lưu cũ (mảng) vẫn đọc được.
- Ghi `cmi.core.lesson_location` khi mở mục. Lần sau, nút **Học tiếp** trỏ đúng mục đang dở.
- Kho lưu tạm trong trình duyệt (khi không có LMS) tách riêng theo từng SCO.

**Studio (`apps/web`)**

- Hộp **Xuất SCORM** có lựa chọn "Một SCO / Mỗi bài một SCO" và ghi rõ Đánh giá cuối khóa không có trong gói.
- Trình soạn Quiz có nút **Thêm từ ngân hàng câu** (`BankPicker.jsx`):
  - Lọc theo khóa hoặc cả công ty, dạng câu, độ khó, chữ, chỉ câu đã duyệt.
  - Câu đã có trong đề bị khóa.
  - Câu chép vào đề kèm `bankId` ngay trên máy, nên lần tự lưu sau không ghi đè.
- Hộp tạo đề có ô **Lấy câu đã duyệt từ ngân hàng**, bật sẵn cho Đánh giá cuối khóa trong khóa.
- Mô tả vai trò Quiz cuối bài và Đánh giá cuối khóa được viết lại theo Q3.

**LMS demo (`apps/company-lms`)**

- Đọc manifest nhiều SCO. Cổng kiểm tra gói có dòng "Mục lục theo bài".
- Mỗi SCO có bản ghi riêng (`pkgId#scoId`). Trạng thái khóa được gộp từ các SCO: xong khi mọi SCO xong.
- Trang "Khóa của tôi" hiện mục lục bài kèm trạng thái từng bài. Nút chính mở bài tiếp theo chưa xong.
- Xóa gói hoặc đặt lại tiến độ thì xóa luôn bản ghi của các SCO.

## 2. Acceptance criteria

| AC | Kết quả | Kiểm chứng |
|---|---|---|
| Gói nhập được vào LMS demo, hiện mục lục theo bài | Đạt | Nhập gói `-theo-bai` của khóa "Phản hồi 1-1" trên trình duyệt: cổng kiểm tra báo 3 SCO, "Khóa của tôi" hiện 3 bài, mỗi SCO chỉ hiện bài của nó. Test `test_lesson_sco_manifest_lists_each_lesson` |
| Tiến độ resume đúng | Đạt | Gói một SCO: mở mục 3, thoát, vào lại thì **Học tiếp: Bài đọc** mở đúng "Buổi 1-1 hiệu quả". Gói nhiều SCO: bài đã mở chuyển "Đang học", nút đổi thành **Học tiếp**. Test `test_keys_survive_a_new_release_order` |
| Lesson quiz chấm cục bộ | Đạt | Làm "Kiểm tra cuối bài" trong LMS demo: chấm 100% ngay trong gói, mục chuyển "Đã xong", LMS không nhận điểm. Test `test_scorm_groups_items_by_lesson_and_lesson_quiz_must_pass` |
| Final assessment theo Q3 | Đạt | Không có trong gói SCORM, có lý do bỏ qua; xuất QTI theo ma trận. Test `test_final_assessment_never_goes_into_scorm`, `test_final_assessment_is_skipped_with_qti_reason`, `test_final_assessment_drawn_from_bank_exports_qti` |
| Câu dùng lại được giữa hai đề | Đạt | Nhập câu từ đề A sang đề B: hai đề chung `bankId`, `usedIn` liệt kê cả hai; B sửa câu thì tách thành câu mới, câu của A giữ nguyên. Test `test_question_reused_between_two_exams` |

## 3. Kết quả kiểm thử

- `npm test`: **173 test pytest đều qua** (163 test cũ và 10 test mới trong `test_assessment.py`).
  - `check_manifest` kiểm cấu trúc `imsmanifest.xml` bằng ElementTree theo namespace: organization mặc định, item trỏ đúng resource, resource là `sco` có `href`, tệp khai báo có trong gói.
  - Các test khác: không có masteryscore; giữ đúng thứ tự bài; key ổn định và duy nhất; seed có ngân hàng; reviewer bị chặn (403); đồng bộ không sinh câu trùng và lưu trữ câu bị bỏ; dùng lại và tách câu; đề `fromBank` xuất QTI với `selection select`.
  - `test_export.py` cập nhật theo `mustPass`.
  - Sửa một lỗi lộ ra khi chạy cả bộ test: seed gắn `bankId` làm bản nháp lệch bản đã xuất bản, khiến phát hành lần đầu tạo phiên bản mới (`test_first_release_of_untouched_seed_keeps_published_versions`).
- Lint và build:
  - `ruff check`: sạch.
  - Web: `eslint` sạch, trừ quy tắc prop-types mà cả repo không dùng.
  - Đều build được: `npm run build` và `build:scorm` cho web, `vite build` cho company-lms.
- Kiểm trên DB dev:
  - Đưa 13 đề có sẵn vào ngân hàng, được 58 câu.
  - Tải gói của 7 khóa ở cả hai chế độ. Không gói nào có masteryscore hay Đánh giá cuối khóa. Chế độ `lesson` có số item bằng số bài, item nào cũng có `key`.
  - Thử tay trên LMS demo (http://localhost:5196) theo các bước ở mục AC.

## 4. Vấn đề còn tồn tại

- **Câu hỏi chưa gắn mục tiêu riêng từng câu:** `objective_ids` lấy theo đề. AI chưa gán mục tiêu cho từng câu, nên chưa lọc ngân hàng theo mục tiêu được.
- **Nhiều SCO mới thử trên LMS demo**, chưa thử trên Moodle hay SCORM Cloud. Một số LMS bỏ qua `parameters` trong manifest. Mặc định vẫn là một SCO (Q2).
- **Đổi chế độ SCO khi cập nhật gói trên LMS thì mất tiến độ cũ:** bản ghi của gói một SCO và gói nhiều SCO khác nhau.
- **Chưa có Playwright.** E2E hiện là test mức API cộng thử tay trên trình duyệt.
- **QTI vẫn xuất theo từng đề**, chưa xuất cả ngân hàng thành item bank. Ngân hàng hiện chỉ dùng để cấp câu cho đề.
- **Dùng lại ở phạm vi cả công ty sẽ chép câu sang khóa khác:** câu chép giữ `bankId` gốc, sửa thì tách thành câu mới. Chưa có quyền riêng cho ngân hàng; ai soạn được đề thì xem được câu của cả công ty.
- **Ngân hàng chưa có màn quản lý riêng:** chưa sửa, lưu trữ hay duyệt câu ngay trong ngân hàng. Thao tác vẫn qua trình soạn đề.
- Chưa làm security (RLS, PII), theo yêu cầu.
