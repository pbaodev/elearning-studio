# LMS Studio: phạm vi và quyết định

> Nhánh `feat/lms-studio`, tách từ `feat/lms-app` ngày 26/11/2026.

## 1. Mục tiêu

Chỉ làm ra khóa học, không vận hành việc học: soạn khóa bằng AI, mời người review, xuất sang LMS sẵn có của công ty. Người học học và thi trên LMS công ty.

## 2. Giữ, bỏ, thêm

| | Nội dung |
|---|---|
| Giữ | Tài liệu nguồn, luồng tạo khóa (chi tiết → dàn ý → AI soạn), các trình soạn (Tài liệu nhanh, Slide, Tình huống, Video, Đề kiểm tra), ảnh, video AI, xuất bản có phiên bản, xuất SCORM 1.2, đề QTI 2.1, trang demo LMS công ty |
| Bỏ | Vai người học, Khóa học của tôi, trình học trên web, tiến độ học, AI Tutor, thi và giám sát, chấm bài, kế hoạch đào tạo (KPI, khoảng cách kỹ năng, đội ngũ, trợ lý giám đốc), phân tích học tập, giao khóa, đường dẫn chia sẻ, xAPI, webhook |
| Thêm | Vai admin và reviewer, quản trị người dùng, review khóa học (mời, góp ý theo vị trí, kết luận, nhiều vòng), trang xem câu hỏi kèm đáp án, cấu trúc Khóa → Bài học → Learning Item, Kho đề, dạng câu Đúng/Sai, thông báo (chuông + email), gửi gói sang LMS công ty qua API |

Bảng bị bỏ khỏi CSDL: `departments`, `positions`, `user_skills`, `skill_events`, `kpis`, `evidence`, `assignments`, `progress`, `attempts`, `tutor_messages`, `content_chunks`, `outbox`. Bảng `skills` giữ lại làm danh mục kỹ năng để gắn khóa học. Bảng mới: `kit_reviews`, `review_comments`, `notifications`, `lms_exports`.

## 3. Phân quyền

| Việc | admin | author | reviewer |
|---|:-:|:-:|:-:|
| Tạo, soạn, xóa khóa học; tài liệu nguồn; ảnh; video | ✓ | ✓ | |
| Xuất bản, xuất SCORM, tải đề QTI kèm đáp án, gửi gói sang LMS | ✓ | ✓ | |
| Mời / bỏ reviewer, gửi lại review | ✓ | ✓ | |
| Xem bản nháp, câu hỏi và đáp án | mọi khóa | mọi khóa | khóa được mời |
| Góp ý, trả lời | ✓ | ✓ | khóa được mời |
| Đánh dấu góp ý đã xử lý | ✓ | ✓ | góp ý của mình |
| Kết luận Duyệt / Cần sửa | | | ✓ (khóa được mời) |
| Người dùng, đổi hạn mức AI, nhật ký | ✓ | | |
| Thông báo của mình | ✓ | ✓ | ✓ |

Chặn ở API: `require_editor` (author, admin), `require_admin`; reviewer qua kiểm tra lời mời (`kit_reviews`) ở từng route review và route xem tài liệu `/api/view/:id`. Quản trị không tự hạ quyền hay khóa chính mình, và luôn còn ít nhất một quản trị đang hoạt động.

## 4. Quyết định

| Vấn đề | Chọn | Vì sao |
|---|---|---|
| Admin có soạn được không | Có, là người soạn cộng quyền quản trị | Đội nhỏ thường một người kiêm. Tách hẳn thì quản trị phải đổi tài khoản để sửa một lỗi chính tả |
| Reviewer xem bản nào | Bản nháp hiện tại | Review diễn ra trước khi xuất bản. Bản chụp cố định cần thêm bảng phiên bản review; để sau nếu cần đối chiếu |
| Góp ý gắn vào đâu | Tài liệu + vị trí (bài, slide, chương, cảnh, bước, câu hỏi) chọn từ danh sách | Không phụ thuộc vào cách vẽ của từng trình xem; người soạn bấm "Sửa chỗ này" mở đúng bài |
| "Cần sửa" | Bắt buộc có nhận xét chung hoặc ít nhất một góp ý còn mở | Người soạn luôn biết phải sửa gì |
| Vòng review | Gửi lại đặt người "Cần sửa" về "Đang chờ", tăng số vòng; góp ý ghi vòng | Thấy được góp ý thuộc lần nào, không mất lịch sử |
| Xuất có cần đã duyệt không | Không chặn, chỉ hiện tình trạng review trên thẻ khóa và trang khóa | Có khóa không cần review (cập nhật nhỏ); chặn cứng sẽ cần thêm luồng ngoại lệ |
| Đổi vai reviewer sang vai khác | Bỏ các lời mời review đang có, giữ góp ý | Không để lời mời "mồ côi"; góp ý vẫn là lịch sử của khóa |
| Migration | Alembic. `0001_baseline` tạo bảng từ SQL nền khi DB trống, bỏ qua khi đã có bảng (giữ nguyên dữ liệu `lms_studio` tạo từ bản Node trước); `0002_master_title`, `0003_notifications_lms_exports`, `0004_notification_grouping`. DB riêng `lms_studio` | Chuyển backend không phải tạo lại dữ liệu. Các bước sau chỉ thêm, không xóa |
| Backend | Python 3.12 + FastAPI, thay hẳn bản Node/Fastify, giữ nguyên hợp đồng API (đường dẫn, dữ liệu, mã lỗi) nên web không phải sửa | Hệ sinh thái AI và xử lý tài liệu của Python; chia module nghiệp vụ + adapter rõ ràng ([C4](C4.md)) |
| Việc chạy nền | Background Worker là tiến trình riêng, hàng đợi trong bảng `jobs` | API khởi động lại không mất việc đang chạy; chưa cần Redis |
| Thông báo | Lưu trong CSDL, chuông ở góc trên bên phải (polling 30 giây); email gửi bằng job nền. Reviewer nhận lời mời và nhắc hạn; người soạn nhận kết luận, góp ý (gộp theo người khi chưa đọc), kết quả gửi LMS | Request không chờ SMTP; lỗi email không làm hỏng thao tác chính. Email kiểm lại lời mời còn hiệu lực trước khi gửi |
| Gửi sang LMS | Ghim phiên bản lúc người soạn xác nhận; worker dựng gói từ đúng các phiên bản đó | Xuất bản lại sau khi bấm gửi không làm đổi gói đang gửi. Gửi lại dùng cùng `Idempotency-Key` nên LMS không nhận trùng |
| Cổng chạy | 4100 / 5194 / 5196 | Chạy song song với bản đầy đủ (4000 / 5190 / 5192) |

## 5. Luồng tạo khóa: nội dung trước, định dạng sau

**Vấn đề của luồng cũ** (chi tiết → chọn 3–5 định dạng → dàn ý từng định dạng → AI soạn tất cả song song):
- Mỗi định dạng tự đọc lại tài liệu nguồn nên dễ lệch nhau (thuật ngữ, số liệu, ý có ở slide mà không có ở bài học).
- Reviewer phải soát cùng một kiến thức ở nhiều định dạng; sửa một ý phải sửa nhiều chỗ.
- Chọn định dạng trước khi biết nội dung; soạn sai thì tốn AI cho cả bộ.

**Luồng hiện tại (Phase 1): Course → Lesson → Learning Item**

Không có Module, không có Master Content. Các item trong một bài là ngang hàng, tiếp nối hoặc bổ sung cho nhau; bài không bắt buộc có Bài đọc.

| Bước | Ai làm | Kết quả |
|---|---|---|
| 1. Chi tiết | AI đề xuất, người soạn sửa | Đối tượng, mục tiêu, kỹ năng và mức |
| 2. Kế hoạch (Plan workspace, Phase 3) | AI hỏi lại, đề xuất; người soạn sửa hoặc ra lệnh | Tối đa 12 bài; mỗi bài có mục tiêu (Bloom, gắn đơn vị kiến thức), các item (dạng, tên, mục đích, số phút) và Quiz cuối bài. Xem mục 5b |
| 3. Soạn khóa (Duyệt kế hoạch) | AI | Mỗi bài kế hoạch thành một Lesson; mỗi item kế hoạch thành một item, AI soạn từ các đoạn chứa đơn vị kiến thức của bài, độ dài theo số phút; Quiz cuối bài sinh theo ma trận |
| 4. Course Workspace | Người soạn | Cây bài học: thêm, đổi tên, đổi thứ tự, xóa bài; mục tiêu bài; thêm item (AI soạn hoặc tạo trống), Tạo Quiz cho bài; thiết lập item; bấm item mở thẳng trình soạn của dạng đó |
| 5. Phát hành | Người soạn | Xuất bản item sẵn sàng, chụp cả cấu trúc khóa (`course_releases.snapshot`) và ghi thay đổi so với lần trước |

**Schema nội dung theo dạng item** (`app/modules/courses/items.py`, máy chủ từ chối khóa lạ với lỗi `bad_content`):

| type | Tên | content |
|---|---|---|
| `text` | Bài đọc | `{blocks}`: khối nội dung trực tiếp; khối `kc` là câu hỏi nhanh trong bài |
| `deck` | Slide | `{slides}` |
| `video` | Video | `{slides, chapters, transcript, checkpoints, duration, voice, ai}` |
| `scenario` | Tình huống | `{scenes, character, learner, intro, experience, frame}` |
| `guide` | Thực hành | `{steps, source}` |
| `exam` | Quiz | `{quiz: {mode, pick, matrix, passScore, attempts, minutes, skill, level, proctor, questions}}` |

`plan` và `render` do máy chủ quản lý, trình duyệt không ghi đè. `qr` (Tài liệu nhanh, có `lessons` lồng trong item) đã bỏ hẳn.

**Metadata item** (cột của `artifacts`): `type` (dạng nội dung), `title`, `summary` (mục đích), `role` (mục đích sư phạm), vị trí (`lessonId` + `ord`), `required`, `durationMinutes` (để trống: ước lượng theo nội dung, trả về `estimatedMinutes` và `minutes`), `objectiveIds` (id mục tiêu của bài, `lessons.objectives = [{id, text}]`), `knowledgeRefs` (`[{sourceId, chunkId, section, version}]`, ghi khi AI soạn từ các đoạn nguồn đã dùng).

| role | Tên | Dạng dùng được |
|---|---|---|
| `instruction` | Truyền đạt kiến thức | text, deck, video, scenario, guide |
| `practice` | Thực hành | text, scenario, guide |
| `reference` | Tham khảo | text, deck, video, guide |
| `knowledge_check` | Kiểm tra nhanh (không tính điểm) | exam |
| `lesson_quiz` | Kiểm tra cuối bài (tính điểm) | exam |
| `final_assessment` | Đánh giá cuối khóa (tính điểm) | exam, chỉ trong bài Đánh giá cuối khóa |

Question Bank là ngân hàng câu đã duyệt của từng Quiz; Kho đề gom mọi Quiz của công ty, kể cả đề đứng riêng (không thuộc bài nào, `role` rỗng). Chuyển Quiz vào / ra bài Đánh giá cuối khóa thì role tự đổi; chuyển item sang bài khác thì bỏ tham chiếu mục tiêu của bài cũ.

**Course Release**: `snapshot = {lessons: [{id, kind, title, items: [{id, type, role, required, title, version}]}]}` (chỉ item đã xuất bản), `changes` là danh sách thay đổi so với lần trước: thêm / bỏ / đổi tên / đổi thứ tự bài; thêm / bỏ / chuyển bài / đổi thứ tự item; phiên bản nội dung mới; đổi tên, mục đích, bắt buộc. Không có thay đổi thì không tạo release mới. Gói SCORM của một release (`GET /kits/:id/releases/:v/scorm`) và lần gửi sang LMS (`lms_exports.snapshot`) dựng đúng cấu trúc đã ghim.

Quyết định chi tiết:
- Migration `0006_item_schema`: Bài đọc `qr` → `text` (gộp các phần lồng thành một danh sách khối, mỗi phần sau mở bằng khối tiêu đề; áp dụng cả các phiên bản đã xuất bản), bài kiểm tra lồng trong Bài đọc tách thành Quiz `lesson_quiz` đứng ngay sau, góp ý `lesson:<id>` → `block:<id>`, mục tiêu bài chuỗi → `{id, text}`, role mặc định theo dạng và bài. Release cũ (chỉ có trên dữ liệu thử) bị xóa vì không có cấu trúc. Không hạ cấp được.
- Soạn item: tìm đoạn nguồn theo tên + mục đích + ý chính của item (`jobs._hits`); prompt liệt kê các item cùng bài để AI bổ sung chứ không lặp lại. Không có tài liệu nguồn thì dùng nội dung đã soạn của bài (`knowledge.lesson_knowledge`) làm dự phòng. Quiz đánh giá cuối khóa dùng nội dung cả khóa, Quiz trong bài dùng nội dung của bài, đề đứng riêng dùng tài liệu nguồn.
- Khóa tạo chỉ bằng mô tả mục tiêu (không tải tài liệu nguồn): AI dùng kiến thức chung theo quy tắc riêng (`drafts.NO_SOURCE_RULES`), không tự đặt quy định riêng của công ty (ghi vào khối gap); mọi khối không trích được nguồn bị đánh dấu `nosrc` và có cảnh báo khi xuất bản để chuyên gia rà. AI trả dàn ý rỗng thì job báo lỗi kèm hướng dẫn thay vì báo xong.
- Thời lượng (`duration.estimate_minutes`): Bài đọc 200 từ/phút + 1 phút mỗi câu hỏi nhanh, slide theo ghi chú người trình bày 140 từ/phút, video theo độ dài, Quiz theo số câu, tình huống 1,5 phút/cảnh. Người soạn đặt `durationMinutes` thì dùng số đó.
- SCORM: item nhóm theo bài (`COURSE.lessons`); Quiz luyện tập vào gói như một item (`offlineQuiz.graded` theo role), Quiz thi chính thức xuất riêng QTI. Hoàn thành item: Kiểm tra nhanh chỉ cần làm, Quiz tính điểm cần đạt điểm, item khác học hết các phần; hoàn thành khóa chỉ xét item bắt buộc; điểm báo về LMS là trung bình các Quiz tính điểm.
- Tên lưu trữ giữ nguyên cho deck, video, scenario, guide, exam; chỉ đổi tên hiển thị (`guide` = Thực hành, `exam` = Quiz).
- Đề trong Kho đề tạo thẳng từ tài liệu nằm trong một khóa ẩn (`details.bank`) để dùng chung luồng soạn, review, xuất QTI.

Kết quả rà soát Phase 1, vấn đề còn tồn tại và tiêu chí nghiệm thu: [PHASE1-REVIEW.md](PHASE1-REVIEW.md).

## 5a. Tài liệu nguồn: Document Understanding (Phase 2)

Pipeline (mỗi bước một job `source.step`, trạng thái và điểm khôi phục trong `sources.pipeline`, code ở `app/modules/sources/`):

| Bước | Làm gì | Điểm khôi phục |
|---|---|---|
| ingest | Đếm trang, chặn quá `SOURCE_MAX_PAGES` (500), tệp có mật khẩu / hỏng báo ngay (không thử lại) | — |
| parse | PDF (pdfplumber: dòng chữ, cỡ chữ / chữ đậm → tiêu đề, bảng kẻ ô), trang không có lớp chữ → OCR Tesseract (pypdfium2 kết xuất ảnh); DOCX (kiểu Heading N, bảng, ngắt trang Word); PPTX (mỗi slide một trang, bảng, ghi chú); XLSX (mỗi trang tính một bảng); TXT / MD; ảnh PNG / JPG → OCR | `doc_pages`: mỗi job đọc 25 trang chưa có |
| structure | Nối đoạn / bảng bị cắt ngang trang (tr. 3–4), dựng cây tiêu đề → đoạn / danh sách / bảng (`doc_nodes`) | — |
| chunk | Cắt theo mục, ~450 token (tối đa 800), overlap ≤ 80 token chỉ lấy chữ; bảng không bao giờ bị cắt, bảng quá lớn chia theo nhóm dòng lặp dòng tiêu đề; nhãn "mục 2 Rollback · tr. 3–4"; `spans` ghi trang của từng phần | — |
| index | Vector (pgvector) từng lô 192 đoạn; `tsv` (`to_tsvector('simple', f_unaccent(...))`, GIN) do CSDL tự tính. Xong bước này tài liệu **Sẵn sàng** | đoạn chưa có vector |
| enrich | Tóm tắt từng mục cấp 1 (map) → tóm tắt tài liệu + từ khóa (reduce); dùng trong prompt chi tiết khóa và dàn ý (`source_digest`) | — |
| extract | Đơn vị kiến thức (khái niệm, định nghĩa, quy trình, quy định, dữ kiện, cảnh báo), 6 đoạn mỗi lần gọi AI. Câu trích phải khớp nguyên văn đoạn (chuẩn hóa NFC + khoảng trắng), không khớp thì bỏ và đếm `rejected`; trang lấy theo vị trí câu trích | `done` = thứ tự đoạn cuối đã xử lý |
| map | Đơn vị gần nghĩa (≥ 0.95) và cùng con số → cùng `cluster_id`; gần nghĩa (≥ 0.80) khác tài liệu, khác con số → AI xét mâu thuẫn → `knowledge_conflicts`. Người soạn chọn A đúng / B đúng / cả hai / không phải mâu thuẫn; bên thua thành `superseded` | `done` = số đơn vị đã đối chiếu |

- Lỗi tạm (mạng, AI) thì job tự chạy lại một lần; vẫn lỗi thì bước đó `failed`, nút **Thử lại** (`POST /api/sources/:id/retry`) chạy tiếp từ phần chưa xong. Trang scan chưa đọc được (máy chủ thiếu OCR) được ghi lại; cài OCR xong bấm Thử lại thì chỉ đọc lại các trang đó.
- Tìm kiếm lai `hybrid_search`: vector + từ khóa (bắt mã lỗi, tên riêng, gõ không dấu), gộp bằng Reciprocal Rank Fusion (k = 60). `gather` và `search_sources` đều dùng.
- Trích dẫn trong nội dung khóa (`srcRef`) mang `pageStart` / `pageEnd`.
- Tệp trùng nội dung (sha256) bị từ chối (409). Tải bản mới: đơn vị kiến thức của bản cũ thành `archived`, đoạn của bản cũ giữ lại để báo phần đổi.
- OCR cấu hình bằng `.env`: `OCR_ENGINE=tesseract|off`, `OCR_LANG=vie+eng`, `OCR_DPI=300`, `TESSERACT_CMD`. Cài: `brew install tesseract tesseract-lang` (macOS), `apt install tesseract-ocr tesseract-ocr-vie` (Ubuntu).
- API: `GET /api/sources` (kèm `steps`), `GET /api/sources/:id` (đoạn có trang, tóm tắt), `GET /:id/structure`, `GET /:id/units`, `POST /:id/retry`, `GET /api/sources/conflicts`, `POST /api/sources/conflicts/:id/resolve`.

## 5b. Kế hoạch khóa: Plan workspace (Phase 3)

Luồng: Brief → câu hỏi lại → Kế hoạch (bài, mục tiêu, item, thời lượng) → Duyệt → Soạn item → Quiz → QA → Review. Code: `planning.py` (hàm thuần), `plan_ai.py` (AI + mock), `plan_service.py`, `units.py`, `qa.py`, `plan_routes.py`; giao diện `KitPlan.jsx`, `KitQa.jsx`.

- **Câu hỏi lại:** sau bước chi tiết, AI hỏi tối đa 3 câu cho điều còn thiếu (thời lượng, đối tượng, trình độ, trọng tâm), có lựa chọn sẵn. Thời lượng / đối tượng đã chọn ở trang chủ thì không hỏi. Trả lời thời lượng → `details.targetMinutes`, đối tượng → `audience`, còn lại ghi vào `details.notes` và đi vào brief.
- **Thời lượng:** mặc định 60 phút (Q4). Số bài ≈ thời lượng / 12 phút, 2–12 bài, và không quá số đơn vị kiến thức / 2. Phút khởi điểm mỗi item: Bài đọc 8, Slide 6, Video 5, Tình huống 6, Quiz 5; co giãn theo tỷ lệ trong giới hạn từng dạng (Bài đọc 3–25, Slide 3–20, Video 2–12, Tình huống 3–15, Quiz 3–15) cho tổng nằm trong ±20% mục tiêu, còn dư thì bỏ bớt item phụ (không bỏ Quiz). Sửa tay trên canvas không bị co giãn, chỉ cảnh báo.
- **Chọn định dạng** theo loại đơn vị kiến thức của bài: khái niệm / định nghĩa / dữ kiện → Bài đọc (≥ 4 thì thêm Video, trừ khi luyện tập "Ít"); quy trình → Slide; quy định / cảnh báo ≥ 2 (hoặc luyện tập "Nhiều") → Tình huống; tối đa 3 dạng + Quiz cuối bài. Không sinh Thực hành bằng AI (Q10); Quiz cuối bài là luyện tập, không tính điểm khóa (Q3).
- **Cảnh báo kế hoạch:** đơn vị kiến thức chưa thuộc bài nào, mục tiêu không có căn cứ, bài chưa có mục tiêu, tổng lệch quá 20%, tài liệu quá ít kiến thức cho thời lượng (≈ 4 phút nội dung mỗi đơn vị; AI không viết thêm ngoài tài liệu).
- **Chat là lệnh, kế hoạch là nguồn sự thật:** mỗi lệnh tạo một đề xuất `plan_messages.proposal = {base, baseTarget, outline, targetMinutes, ops (JSON Patch), changes}`; giao diện hiện danh sách thay đổi, chỉ ghi khi bấm Áp dụng. Kế hoạch đã đổi sau khi đề xuất (sửa tay, áp dụng đề xuất khác) thì đề xuất cũ hiện "stale" và áp dụng trả 409 `stale_proposal`. Lệnh mock hỗ trợ: rút / tăng còn N phút, thêm bài (thực hành → Tình huống + Quiz), gộp bài, xóa bài, đổi tên bài.
- **Trích dẫn:** item soạn từ các đoạn chứa đơn vị kiến thức của bài (`unit_hits`); `knowledgeRefs[].unitIds` và `srcRef.unitIds` ghi đơn vị nào đã dùng. `lessons.unit_ids` lưu đơn vị của bài.
- **QA** (`GET /api/kits/:id/qa`, nút QA trong Course Workspace): mục tiêu chưa có item dạy / chưa có Quiz kiểm tra, item không trích đơn vị kiến thức, khối không nguồn, trùng tên, thời lượng item lệch kế hoạch > 20%, tổng lệch mục tiêu. Chỉ quy tắc, chưa dùng AI.
- **API:** `GET /api/kits/:id/plan`, `PUT /api/kits/:id/plan {sections, targetMinutes}`, `POST /api/kits/:id/clarify {answers, skip}`, `POST /api/kits/:id/plan/commands {text}`, `POST /api/kits/:id/plan/messages/:mid/apply|discard`, `GET /api/kits/:id/qa`; `POST /api/kits` nhận thêm `targetMinutes`, `audience`. `/kit/:id/outline` chuyển sang `/kit/:id/plan`.

## 6. Đề kiểm tra: ma trận đề

Trước đây đề chọn "mức 1–3", mà mỗi mức lại gắn sẵn dạng câu, nên trùng với ô chọn dạng câu và không nói được câu nào dễ, câu nào khó.

| Vấn đề | Chọn | Vì sao |
|---|---|---|
| Mức của câu hỏi | Độ khó Dễ / Trung bình / Khó (trường `level` 1–3 của câu) | Tách khỏi mức năng lực của khóa (khung kỹ năng). Câu cũ giữ nguyên số, chỉ đổi cách đọc |
| Cấu trúc đề | Ma trận: mỗi dòng là dạng câu × độ khó × số câu mỗi lượt thi; không cho hai dòng trùng ô | Đúng cách người ra đề quen dùng; mọi lượt thi cùng cấu trúc |
| Ngân hàng | Soạn gấp 1–3 lần số câu của ma trận (mặc định gấp đôi) | Mỗi lượt thi rút một bộ khác nhau mà vẫn đúng ma trận |
| Xuất QTI | Mỗi ô một `assessmentSection` có `selection select` bằng số câu của ô; câu ngoài ma trận không vào gói | LMS nhập QTI rút đúng ma trận, không cần cấu hình thêm |
| Thiếu câu | Cảnh báo theo từng ô khi xuất bản; bảng ma trận trong cài đặt đề có cột "Đã duyệt" | Người soạn biết ô nào cần duyệt / thêm câu |
| Giới hạn | Tối đa 50 câu mỗi đề, 100 câu ngân hàng | Giữ thời gian AI soạn và chi phí trong tầm |
| Đề cũ (chưa có ma trận) | Vẫn chạy như trước: rút ngẫu nhiên `pick` câu | Không phải soạn lại |

## 6b. Question Bank và SCORM theo cây bài (Phase 4)

| Vấn đề | Chọn | Vì sao |
|---|---|---|
| Nơi lưu câu | Bảng `questions` là bản gốc; `content.quiz.questions` của đề là bản chụp có phiên bản, mỗi câu mang `bankId` | Đề đã xuất bản không đổi khi câu ở đề khác bị sửa |
| Đồng bộ | Mỗi lần lưu nội dung đề: câu mới → dòng mới (`originId` = đề); câu của đề → cập nhật; câu mượn bị sửa → tách câu mới; đề gốc bỏ câu → `archived`. Câu của đề gốc nhận theo `id` câu vì trình soạn tự lưu không nhận lại `bankId` | Không sinh câu trùng, không sửa ngầm đề khác |
| Dùng lại | Trình soạn Quiz → **Thêm từ ngân hàng câu** (chép câu kèm `bankId` ngay trên máy); API `POST /api/exams/:id/questions/import` | Tự lưu không ghi đè câu vừa thêm |
| Đề rút từ ngân hàng | `fromBank`: mỗi ô ma trận lấy câu đã duyệt của khóa trước, AI chỉ soạn phần thiếu | Đề chính thức dùng câu đã qua duyệt |
| Đánh giá cuối khóa | Không vào gói SCORM, chỉ xuất QTI (Q3) | Giữ bảo mật đáp án, LMS chấm và lưu điểm |
| Lesson Quiz | Chấm trong trình học, phải đạt mới tính xong (`mustPass`), không báo điểm, không có `masteryscore` | Luyện tập, không tính điểm khóa (Q3) |
| Số SCO | Mặc định một SCO; chọn `?sco=lesson` để mỗi bài một item, `parameters="?lesson=<id>"` (Q2) | Nhiều LMS chỉ chạy tốt một SCO |
| Tiến độ | Lưu theo `key` (8 ký tự đầu id item), vị trí đang học ở `cmi.core.lesson_location` | Đổi thứ tự bài không làm lệch tiến độ; Học tiếp mở đúng mục |

API: `GET /api/exams/questions?kitId&lessonId&type&level&approved&q`, `POST /api/exams/:id/questions/import {questionIds}`, `GET /api/kits/:id/export/scorm?sco=single|lesson`, `GET /api/kits/:id/releases/:v/scorm?sco=…`.

## 6c. AI Slide Builder độc lập (Phase 5)

Bộ slide (`presentations`) đứng riêng, không cần thuộc khóa: Thư viện → **Bộ slide** → Tạo bộ slide → dàn ý → AI soạn → Slide Workspace (`/slides/:id`). Ai soạn được khóa thì soạn được bộ slide (Q8: dùng chung vai author).

| Vấn đề | Chọn | Vì sao |
|---|---|---|
| Bảng | `presentations` (brief, outline, `content.slides`, `theme_id`, `brand_kit_id`, `status` outline → generating → ready / failed, `rev`), `presentation_messages` (lệnh chat + đề xuất), `themes` (theme riêng của công ty), `brand_kits` (màu nhấn, bộ font, logo, chân trang, mặc định). Migration `0010` | Bộ slide có vòng đời riêng, không lẫn vào `artifacts` của khóa |
| Theme / brand kit | Không lưu vào từng slide. Lúc vẽ / xuất mới tính `effective_theme(tokens, brand)`: theme cho nền, màu nhấn, font; brand kit thay màu nhấn và font, thêm logo (góc trên phải) và chân trang. 5 theme có sẵn trong code (`classic`, `ocean`, `forest`, `sand`, `plum`), theme riêng ở bảng `themes`. Xóa theme đang dùng thì bộ slide về `classic` | Đổi theme hoặc brand kit là cả bộ slide đổi ngay (AC); định dạng tay của người soạn (`st`, phần tử tự do) vẫn giữ |
| Brand kit mặc định | Kit đầu tiên tự thành mặc định; bộ slide mới tự gắn kit mặc định; chọn "Không dùng brand kit" để bỏ | Bộ slide của công ty đúng nhận diện mà không phải chọn mỗi lần |
| Tạo | Yêu cầu (+ đối tượng, số slide 3–20, tài liệu nguồn) → AI lập dàn ý ngay trong request → người soạn sửa / thêm / bớt / sắp xếp → **Duyệt dàn ý** → job `slides.generate`. Hoặc "Tạo bộ trống, tự soạn" | Duyệt cấu trúc trước khi tốn AI cho cả bộ, như luồng khóa học |
| Sửa bằng chat | Lệnh → AI trả thao tác `insert / delete / move / update` theo số thứ tự slide → đề xuất kèm danh sách thay đổi → **Áp dụng / Bỏ qua**. `apply_ops` là hàm thuần: update cùng bố cục chỉ thay trường AI gửi (bỏ qua trường rỗng vì AI không thấy ghi chú người trình bày), đổi bố cục thì chuyển nội dung sang trường của bố cục mới (`convert_layout`), không xóa slide cuối cùng | Người soạn thấy trước và quyết; AI không lặng lẽ xóa nội dung |
| Ghi đồng thời | Mọi lần ghi gửi `rev`; lệch thì 409 `stale_presentation` (trình soạn báo và tải lại). Đề xuất lập trên `rev` cũ thì thành "cũ", áp dụng trả 409 `stale_proposal` | Hai tab hoặc chat + sửa tay không ghi đè nhau |
| Xuất PDF | Từng slide: SVG (renderer có sẵn của video, thêm theme / brand kit) → PNG bằng resvg (×1,5) → ghép PDF 16:9, 144 dpi | Một renderer cho video, PDF và test ảnh mẫu; PDF giống canvas |
| Xuất PPTX | python-pptx, toạ độ theo khung 1280×720. Bố cục chuẩn (bìa, ý chính, các bước, ảnh, hai cột, bảng, số liệu, trích dẫn, mục) thành chữ thật sửa được: bullet / số thứ tự thật, bảng thật, ghi chú người trình bày, xoay, độ trong suốt. Bố cục lạ hoặc hơn 20 phần tử tự do thì cả slide thành ảnh, kèm cảnh báo (Q9). `GET …/export/check` liệt kê cảnh báo trước khi tải | Người nhận sửa tiếp được trong PowerPoint / Keynote; slide không dựng lại đúng được thì vẫn đúng hình |
| Slide item trong khóa | Item giữ **bản chụp** slide (xuất bản, review, SCORM dùng bản này) và `content.presentation = {id, title, rev}` (thuộc `SERVER_KEYS`, tự lưu của trình soạn không ghi đè). Trình soạn Slide có nút **Bộ slide gốc**: tách item thành bộ slide độc lập, dùng một bộ có sẵn (thay slide của item, có xác nhận), mở, cập nhật từ bộ gốc (chấm vàng khi bộ gốc có bản mới), bỏ liên kết | Khóa đã xuất bản không đổi ngầm khi bộ slide gốc bị sửa |

API (đều `require_editor`): `GET/POST /api/presentations`, `GET/PUT/DELETE /api/presentations/:id`, `PUT …/outline`, `POST …/generate`, `GET …/messages`, `POST …/commands`, `POST …/messages/:mid/apply|discard`, `POST …/ai-edit`, `GET …/export/check`, `GET …/export/pdf|pptx`; `POST /api/artifacts/:aid/presentation {presentationId}`, `POST …/presentation/sync`, `POST …/presentation/extract`, `DELETE …/presentation`; `GET/POST /api/brand-kits`, `PUT/DELETE /api/brand-kits/:id`, `GET/POST /api/slide-themes`, `DELETE /api/slide-themes/:id`.

## 7. Kiểm thử

- `npm test`: 193 test pytest (FastAPI TestClient, DB `lms_studio_test`, AI / email / LMS đều giả lập), gồm toàn bộ test chuyển từ bản Node và các phần mới:
  - `test_planning.py`: số bài, quy tắc chọn định dạng, co giãn thời lượng ±20% (30–120 phút), cảnh báo độ phủ / tài liệu mỏng, diff, đọc thời lượng trả lời; câu hỏi lại; kế hoạch có mục tiêu gắn đơn vị kiến thức; lệnh chat → đề xuất → áp dụng / bỏ / stale; sửa tay; duyệt → item trích `unitIds` (E2E mức API); QA liệt kê mục tiêu chưa phủ.
  - `test_kits.py`: kế hoạch → item ngang hàng theo kế hoạch, schema nội dung từ chối `lessons`, knowledge refs, vị trí cảnh báo theo khối, AI thêm khối.
  - `test_lessons.py`, `test_item_migration.py`: bài học, mục tiêu, metadata và role item, Quiz theo bài, release chụp cấu trúc và phát hiện đổi thứ tự / chuyển bài, migration Bài đọc cũ.
  - `test_documents.py`: bộ tài liệu mẫu (PDF có bảng và đoạn qua trang, DOCX, PPTX, XLSX, MD) + ảnh chụp cây cấu trúc; chunker không cắt bảng, bảng lớn chia theo dòng lặp tiêu đề, overlap, ranh giới mục; trang của câu trích; eval trích xuất (precision trích dẫn); PDF scan có / không có OCR rồi thử lại; tài liệu 300 trang lỗi giữa chừng thử lại tiếp từ phần lỗi; giới hạn trang; tìm kiếm lai (mã lỗi, gõ không dấu); trùng / mâu thuẫn và chọn nguồn; bản mới lưu trữ đơn vị cũ; tệp trùng bị từ chối.
  - `test_bank.py`: Kho đề, ma trận đề và gói QTI theo ô, từ chối ma trận trùng ô / quá lớn, đề từ khóa / từ tài liệu, dạng Đúng/Sai.
  - `test_reviews.py`, `test_users.py`: phạm vi xem của reviewer, mời, góp ý, kết luận, vòng mới; chỉ admin quản trị, hết phiên khi đổi vai / khóa.
  - `test_assessment.py`: schema manifest (một SCO / mỗi bài một SCO), Đánh giá cuối khóa không vào SCORM, key ổn định, ngân hàng đồng bộ không trùng, dùng lại câu giữa hai đề, đề `fromBank` xuất QTI.
  - `test_slides.py`: brand kit thay màu / font / logo / chân trang lúc vẽ, `apply_ops` (giữ định dạng, bỏ trường rỗng, không xóa slide cuối) và `convert_layout`; PPTX: khổ 16:9, chữ thật, bullet / số thứ tự thật, bảng, ghi chú, xoay, font, slide lạ thành ảnh kèm cảnh báo; PDF so với ảnh mẫu `tests/golden/slides` (sai khác < 1%, `UPDATE_GOLDEN=1` để vẽ lại); E2E mức API: tạo → dàn ý (409 khi `rev` cũ) → soạn → sửa, đổi theme / brand kit, theme riêng, chat đề xuất / áp dụng / cũ / bỏ, xuất PDF / PPTX, Slide item tách / giữ liên kết khi tự lưu / đồng bộ / bỏ liên kết, xóa, kiểm đầu vào.
  - `test_export.py`: gói SCORM nhóm theo bài, Lesson Quiz phải đạt (chấm cục bộ), gói SCORM của một release, đề QTI.
  - `test_notifications.py`: thông báo khi mời, mời lại, kết luận, góp ý; gộp góp ý liên tiếp tới khi đọc; email qua job nền; không gửi khi lời mời đã bị bỏ; nhắc hạn một lần mỗi vòng; chỉ xem và đánh dấu thông báo của mình.
  - `test_lms_export.py`: gửi đúng phiên bản đã ghim kể cả khi xuất bản v2 sau đó, header và token, LMS từ chối (4xx, không thử lại), LMS lỗi (5xx, thử lại rồi báo lỗi), gửi lại, chưa cấu hình, phân quyền.
- Kiểm tra trên trình duyệt (Chrome không giao diện, hồ sơ tạm, DB riêng, API Python + worker): ba vai, luồng mời → góp ý → kết luận → gửi lại; luồng chi tiết → dàn ý → nội dung → chốt → định dạng; tạo đề theo ma trận; chuông thông báo và email trong Mailpit; gửi khóa sang LMS demo → "LMS đã nhận" → LMS demo **Xem và nhập**.
