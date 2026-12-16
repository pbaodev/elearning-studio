# Rà soát Phase 1: Course Domain Refactoring

Ngày: 16/12/2026. Cấu trúc: **Course → Lesson → Learning Item**. Không có Module, không có Master Content.
Thiết kế chi tiết: [STUDIO.md §5](STUDIO.md).

## 1. Vấn đề tìm thấy khi rà soát

| # | Vấn đề | Hậu quả |
|---|---|---|
| 1 | Item `qr` (Bài đọc) vẫn chứa `content.lessons` (danh sách bài con) và `content.quiz` | Một item là một "khóa thu nhỏ": Lesson nằm trong Learning Item; trình soạn có danh sách bài, nút "Mở bài học", "Thêm bài học" |
| 2 | Bài đọc là nguồn để soạn slide, video, tình huống trong bài | Bài đọc thành Master Content của bài; bài không có Bài đọc thì các item khác thiếu căn cứ |
| 3 | Item chỉ có type, title, summary | Không phân biệt dạng nội dung với mục đích sư phạm; không có bắt buộc, mục tiêu phục vụ, căn cứ kiến thức |
| 4 | Bài kiểm tra lồng trong Bài đọc; đề kiểm tra chỉ ở cuối khóa | Không có Kiểm tra nhanh / Kiểm tra cuối bài là item riêng; SCORM không biết Quiz nào tính điểm |
| 5 | Release chỉ ghim `{itemId: version}` | Đổi thứ tự bài, đổi thứ tự item, chuyển item sang bài khác không được ghi nhận; gói SCORM luôn dựng theo cấu trúc hiện tại |
| 6 | Máy chủ nhận nội dung bất kỳ | Schema cũ vẫn lưu được qua API dù giao diện đã đổi |

## 2. Thay đổi

**Learning Item theo đúng schema từng dạng** (`courses/items.py`): `text {blocks}`, `deck {slides}`, `video {slides, chapters, transcript, checkpoints…}`, `scenario {scenes…}`, `guide {steps}` (Thực hành), `exam {quiz}`. Máy chủ từ chối khóa lạ (`400 bad_content`), kể cả `lessons` trong Bài đọc.

**Metadata item**: `role` (mục đích sư phạm), `required`, `objectiveIds`, `knowledgeRefs`, `durationMinutes`, cùng `type`, `title`, `summary` (mục đích), vị trí (`lessonId`, `ord`). Mục tiêu bài thành `[{id, text}]` để item tham chiếu.

**Tổ chức kiến thức**: các item trong bài ngang hàng. Mỗi item được soạn từ tài liệu nguồn theo tên, mục đích và ý chính của chính nó; prompt nêu các item cùng bài để AI bổ sung chứ không lặp. Bài không bắt buộc có Bài đọc. Không có tài liệu nguồn thì dùng nội dung đã soạn của bài làm dự phòng. Dàn ý cho chọn 1–4 dạng item mỗi bài.

**Đánh giá**: Kiểm tra nhanh (`knowledge_check`, không tính điểm), Kiểm tra cuối bài (`lesson_quiz`), Đánh giá cuối khóa (`final_assessment`, chỉ ở bài Đánh giá cuối khóa), Question Bank (ngân hàng câu đã duyệt của từng Quiz; Kho đề gom mọi Quiz, kể cả đề đứng riêng). Tạo Quiz cho từng bài; chuyển Quiz giữa bài thường và bài Đánh giá cuối khóa thì role tự đổi.

**Course Release**: chụp cả cấu trúc (thứ tự bài, thứ tự item, phiên bản nội dung, role, bắt buộc) và ghi thay đổi so với lần trước. Gói SCORM của từng release dựng đúng cấu trúc đã ghim; lần gửi sang LMS lưu snapshot để gửi lại vẫn đúng.

**Giao diện**:
- Bấm item trong Workspace mở thẳng trình soạn của dạng đó.
- Bài đọc dùng trình soạn khối, không còn cấp bài con. Đã bỏ danh sách bài, nút "Mở bài học", "Thêm bài học", AddLesson.
- Workspace hiện chip mục đích và chip "không bắt buộc". Có hộp Thiết lập item, mục tiêu bài, Tạo Quiz cho bài, thêm item trống hoặc item AI soạn, và Lịch sử phát hành.
- Trình học SCORM nhóm item theo bài.

**Tương thích**:
- Migration `0006_item_schema` chuyển dữ liệu cũ:
  - Bài đọc: `qr` → `text` (cả các phiên bản đã xuất bản).
  - Quiz lồng trong Bài đọc tách thành item riêng.
  - Neo góp ý `lesson:` → `block:`.
  - Mục tiêu bài, role mặc định.
  - Bảng release.
- Đã cập nhật: seed, API, test, preview, neo review, tuần tự hóa SCORM. Không giữ schema cũ phía sau giao diện mới.

## 3. File chính

Backend (`apps/api/app/modules/`):
- `courses/items.py` (mới): schema và role.
- `courses/releases.py` (mới): snapshot và diff.
- `courses/lessons.py`: mục tiêu, vị trí, `exam_placement`.
- `courses/knowledge.py`: căn cứ kiến thức, knowledge refs.
- `courses/{drafts, jobs, content, kit_routes, lesson_routes, artifact_routes, validate, view, duration, source_changes, service}.py`
- `exams/{spec, bank_routes}.py`
- `lms_export/{scorm, routes}.py`
- `db/seed.py`, `db/seed_exam.py`
- `migrations/versions/0006_item_schema.py`

Frontend (`apps/web/src/`):
- `pages/CourseEditor.jsx`: TextEditor, QuizEditor.
- `pages/LessonTree.jsx`: thiết lập item, mục tiêu.
- `pages/Releases.jsx` (mới).
- `pages/{KitPage, KitFlow, KitShare, Preview, Review, Common, Editor}.jsx`
- `scorm/{main, Quiz}.jsx`
- `data.js`: dạng item, role.
- `hooks.js`: không gửi metadata vào nội dung.
- `ui.jsx`

## 4. Tiêu chí nghiệm thu

| # | Tiêu chí | Kiểm chứng |
|---|---|---|
| AC1 | Không item nào chứa bài con; API từ chối `content.lessons` và khóa lạ của từng dạng | `test_content_schema_rejects_legacy_lessons`, `test_seeded_course_is_organised_into_lessons` |
| AC2 | Bài đọc cũ chuyển đúng sang `text {blocks}`, Quiz lồng thành Lesson Quiz riêng, góp ý chuyển neo về khối | `test_item_migration.py` |
| AC3 | Item soạn từ tài liệu nguồn, ghi `knowledgeRefs`; bài không cần Bài đọc; dạng item theo dàn ý | `test_details_outline_then_lessons_with_cited_reading`, `test_outline_formats_create_peer_items`, `test_items_in_a_lesson_are_peers_grounded_in_sources` |
| AC4 | Metadata item lưu và kiểm tra được: role hợp dạng / bài, mục tiêu thuộc bài, thời lượng ghi đè ước lượng | `test_item_metadata_roles_and_objective_refs` |
| AC5 | Kiểm tra nhanh / cuối bài / cuối khóa; role tự đổi khi chuyển bài; bài Đánh giá cuối khóa chỉ chứa Quiz | `test_quiz_roles_follow_the_lesson`, `test_seeded_final_exam_is_final_assessment` |
| AC6 | Release chụp cấu trúc; đổi thứ tự bài, item và chuyển item sang bài khác đều được ghi; release cũ giữ cấu trúc cũ | `test_course_release_snapshots_structure_and_detects_moves`, `test_first_release_of_untouched_seed_keeps_published_versions` |
| AC7 | SCORM nhóm theo bài, Lesson Quiz luyện tập vào gói và tính điểm, gói của release đúng cấu trúc đã ghim | `test_scorm_groups_items_by_lesson_and_grades_lesson_quiz`, `test_release_scorm_rebuilds_the_released_structure` |
| AC9 | Khóa chỉ có mô tả mục tiêu (không tài liệu nguồn) vẫn lập được dàn ý và soạn được item; khối không có nguồn bị đánh dấu để rà; dàn ý rỗng thì job báo lỗi chứ không quay vòng | `test_prompt_only_course_without_sources_is_drafted_and_flagged_for_review`, `test_empty_outline_fails_the_job_instead_of_looping` |
| AC8 | Bấm item mở thẳng trình soạn; Bài đọc không còn danh sách bài; tự lưu không bị máy chủ từ chối | Kiểm tra trên trình duyệt (mục 5) |

## 5. Kết quả kiểm thử

- `uv run pytest -q`: **104 passed** (trước đợt này 92). Mới hoặc viết lại:
  - `test_kits.py`, `test_lessons.py`, `test_export.py`, `test_reviews.py`, `test_video.py`
  - `test_item_migration.py` (mới)
- `uv run ruff check app tests`: sạch.
- `npm run build -w apps/web`: build được (web và trình học SCORM).
- ESLint: không có lỗi mới. Lỗi còn lại là `react/prop-types` và `no-unescaped-entities` có từ trước, nằm trong `OtherEditors.jsx`.
- Trình duyệt (dữ liệu mẫu tạo lại, khóa Docker và Phản hồi 1-1):
  - Workspace hiện Bài đọc và Quiz "Kiểm tra cuối bài" là item ngang hàng.
  - Bấm Bài đọc mở thẳng trình soạn khối; sửa một khối thì tự lưu thành công, nội dung lưu chỉ có `blocks` và `plan`.
  - Xem trước Bài đọc đúng; trình soạn Quiz hiện nhãn mục đích.
  - Đã phát hành 2 lần, lần sau sau khi đổi thứ tự item: Lịch sử phát hành hiện cấu trúc từng lần và thay đổi "Đổi thứ tự …".
  - Gói SCORM có `lessons`, item mang `lessonId` / `role`; Quiz thi chính thức nằm trong `skipped` kèm lý do.

## 6. Vấn đề còn tồn tại

| Vấn đề | Ghi chú / hướng xử lý |
|---|---|
| Chưa có E2E Playwright | Đã kiểm tra tay trên trình duyệt; nên thêm E2E cho luồng dàn ý → item → phát hành → SCORM |
| Mục tiêu bài lưu trong `lessons.objectives` (jsonb), chưa thành bảng riêng | Đủ cho tham chiếu theo id; tách bảng khi cần Knowledge Map (Phase 3) |
| `knowledgeRefs` chỉ ghi khi AI soạn, không cập nhật khi người soạn sửa tay | Phát hiện nguồn đổi vẫn dựa vào `srcRef` từng khối; đồng bộ hai thứ ở Phase 2 (Document Understanding) |
| Đổi thứ tự hai item sinh hai dòng "Đổi thứ tự" trong thay đổi của release | Đúng nhưng hơi dài; có thể gộp theo bài |
| Hoàn thành khóa trong gói SCORM xét theo item bắt buộc; LMS demo chưa hiện từng bài | Trình học trong gói đã nhóm theo bài |
| Gọi AI thật có lúc treo lâu (một lần seed chờ hơn 20 phút trên một kết nối HTTPS) dù đã đặt `AI_TIMEOUT_SECONDS` | Lỗi mạng một lần, chạy lại thì xong dưới 90 giây; nên thêm thời hạn tổng cho cả lệnh seed và job |
| Chưa làm (đúng phạm vi): OCR, Knowledge Map, Lesson Plan, AI chọn dạng item, AI Slide Builder | Phase 2, 3, 5 |
| Bảo mật (RLS, che PII) | Hoãn theo yêu cầu |
| Migration không hạ cấp được | Có chủ ý: không ghép lại Quiz đã tách; sao lưu DB trước khi nâng cấp môi trường thật |
