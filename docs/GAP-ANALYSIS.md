# Gap Analysis: LMS Studio → AI Learning Content Studio

> Ngày 16/12/2026. Đối chiếu với code trên nhánh `main` (commit `7bb8ad6`), 69 test pytest đều pass. Mọi nhận định về hiện trạng đều đã kiểm trong code, không chỉ dựa vào README. Ngày 16/12/2026 đã duyệt toàn bộ đề xuất ở [mục 13](#13-đã-chốt). Security (RLS, che PII) để sau; trước mắt ưu tiên chạy được và đổi được nhà cung cấp AI.

## 0. Tóm tắt

- **Vấn đề gốc:** đơn vị tổ chức hiện tại là *tài liệu theo định dạng* (`artifacts.type` = master, qr, deck, scenario, video, exam), gắn thẳng vào khóa. Khóa không có cấp bài học, nên không thể có mục tiêu từng bài, thời lượng từng hoạt động, bài kiểm tra cuối bài, hay gói SCORM theo bài.
- **Hướng đi:** đổi đơn vị tổ chức thành `Course → Lesson → Learning Item`. Mỗi Learning Item mang *một* định dạng. Master Content được thay bằng **Knowledge Map + Lesson Plan**, vẫn làm nguồn kiến thức chung (single source of truth) nhưng không hiện ra như một "tài liệu" trên UI.
- **Giữ lại phần lớn hạ tầng:** hàng đợi job, AI Gateway, versioning, review, thông báo, gửi gói sang LMS, các trình soạn khối / slide / tình huống / câu hỏi, renderer SVG→video, QTI. Phần phải viết lại thật sự gồm: pipeline đọc tài liệu, pipeline sinh khóa, data model của khóa, một số màn hình và cách đóng gói SCORM.
- **Lộ trình đề xuất:** 6 phase. Phase 1–2 (data model mới + pipeline tài liệu) là nền cho mọi thứ sau, phải làm trước. Slide Builder độc lập (phase 5) chạy song song được từ phase 2.

## 1. Hiện trạng đã xác minh

Ký hiệu: ✅ đã có · 🟡 một phần · ❌ chưa có.

| Hạng mục | Trạng thái | Bằng chứng trong code |
|---|---|---|
| Cấu trúc khóa | 🟡 | `kits` → `artifacts` (một dòng mỗi định dạng). Bài học chỉ tồn tại *bên trong* JSON `content.lessons` của master / qr (`courses/content.py:qr_content`). Không có bảng lesson, không có thứ tự hay thời lượng |
| Master Content + chốt | ✅ | `courses/master.py`: `require_locked` chặn tạo định dạng (`master_not_locked`); định dạng ghi `plan.basedOn`; KitPage hiện "Soạn từ v1, đã có v2" |
| Đọc tài liệu | 🟡 | `adapters/extract.py`: pypdf (chữ thuần), mammoth (DOCX→MD), TXT/MD. Nhận diện tiêu đề bằng regex; chia khúc cố định 1400 ký tự; mỗi khúc gắn nhãn `mục x · trang n` |
| OCR | ❌ | PDF scan bị đánh `failed` với lỗi "tệp ảnh scan chưa hỗ trợ" (`sources/service.py:process_source`) |
| Bảng, hình, PPTX, XLSX | ❌ | Bảng thành chữ phẳng; hình bị bỏ; chỉ nhận 4 loại tệp (`extract.py:ACCEPTED`) |
| Trích dẫn | 🟡 | Khối nội dung có `src` → một đoạn (chunk) duy nhất. Không có số trang bắt đầu / kết thúc, không có vị trí ký tự, không trích được một ý trải trên nhiều trang |
| Tìm kiếm | 🟡 | Chỉ dùng cosine trên pgvector (`search_by_vector`). Không kết hợp tìm theo từ khóa, không xếp hạng lại. `gather()` giới hạn 10–24 đoạn cho cả khóa |
| Tài liệu dài | ❌ | Toàn bộ chữ lưu ở `sources.text`, embed mọi khúc trong một job, không tóm tắt theo mục. Mỗi lần sinh khóa chỉ đọc tối đa 24 đoạn, nên tài liệu 200 trang sẽ bị bỏ sót phần lớn |
| Knowledge extraction / map | ❌ | Không có. Thứ gần nhất là master content (văn bản, không phải dữ liệu có cấu trúc) |
| Phát hiện tài liệu nguồn đổi | ✅ | `courses/source_changes.py`: so đoạn trích cũ với bản mới, chỉ ra bài, slide, mốc video bị ảnh hưởng |
| Instructional planning | 🟡 | `kit.draft` sinh audience, goals, takeaways, metrics, practice, level. Mục tiêu chỉ có ở cấp khóa, chưa theo Bloom, chưa gắn với bài |
| Dàn ý | 🟡 | `kit.outline`: 3–8 section, mỗi section 3–6 ý (cố định trong prompt `OUTLINE_HINT`), không thích ứng theo lượng kiến thức hay thời lượng mục tiêu |
| Ước lượng thời lượng | ❌ | Không có trường duration ở đâu cả |
| Chọn định dạng | ❌ | Người soạn tự chọn định dạng ở KitPage (`GEN_FORMATS`) |
| Sinh câu hỏi | ✅ | 9 dạng câu, độ khó 1–3, ma trận đề, ngân hàng gấp 1–3 lần (`exams/`, `schemas.Question`) |
| QA | 🟡 | `courses/validate.py`: kiểm tra có tính quy tắc (khối thiếu căn cứ, khối chưa có nguồn, đáp án, rubric, test case, ô ma trận thiếu câu). Chưa có QA bằng AI: độ phủ mục tiêu, độ khớp nguồn, trùng lặp, độ khó đọc |
| Sửa bằng AI | ✅ | `ai_edit.py`: sửa một khối / slide / câu, thêm khối, thêm bài, có tra nguồn |
| Slide editor | ✅ | `SlideKit.jsx`, `SlideTools.jsx`, `slideModel.js`: 8 layout, hộp chữ / ảnh / hình tự do, font, nền, undo/redo, sửa từng slide bằng AI (`SlideAi`) |
| Slide độc lập, template, brand kit | ❌ | Deck luôn thuộc về một kit. Giao diện chỉ có `details.theme` = {accent, font} |
| Xuất PPTX / PDF | ❌ | Không có. Chỉ có SVG→PNG→MP4 (`media/slide_svg.py`, `video.py`) |
| Review | ✅ | Mời, góp ý theo anchor (`lesson:`, `slide:`, `scene:`, `t:`, câu hỏi), kết luận, nhiều vòng, thông báo + email |
| Versioning | ✅ | `artifact_versions` theo từng tài liệu, kèm `sourceVersions`. Không có phiên bản ở cấp khóa |
| SCORM | 🟡 | SCORM 1.2, **một SCO** cho cả khóa (`lms_export/scorm.py:_manifest`). Trình học liệt kê từng định dạng, không theo bài. Bài luyện tập chỉ là quiz trong qr. Đề chính thức bị loại khỏi gói, xuất riêng QTI |
| Kho đề | 🟡 | Là một "khóa ẩn" (`details.bank`) chứa một artifact `exam`, chưa phải một thực thể riêng. Câu hỏi không dùng lại được giữa các đề |
| Multi-tenancy | 🟡 | Mọi truy vấn lọc theo `orgId` trong code. Chưa có Row-Level Security; khóa tệp không có tiền tố org (`sources/{id}`, `videos/{artifactId}`); seed chỉ có một org |
| PII | 🟡 | `looks_sensitive()` dò bằng regex (CCCD, SĐT, thẻ, "mật khẩu", "mật") rồi chỉ cảnh báo. Chữ gốc vẫn gửi nguyên cho OpenAI, không che |
| Theo dõi token | 🟡 | `ai_usage` ghi org, feature, model, tokens; hạn mức tháng theo org. Không ghi người dùng, khóa, job hay chi phí quy ra tiền |
| AI Gateway | 🟡 | Một nhà cung cấp (OpenAI), model chọn theo `.env`, `reasoning.effort=low` cho mọi việc, retry 2 lần. Chưa có fallback, quản lý phiên bản prompt, cache hay eval |
| Worker | ✅ | Hàng đợi trong Postgres, `skip locked`, 3 luồng, thử lại 1 lần, gỡ job treo sau 10 phút. Chưa có ưu tiên, hủy job hay chia job con |
| Observability | 🟡 | Chỉ có `logging` và `audit_logs`. Không có request id, tracing, metrics hay error tracking |
| Storage | 🟡 | Ổ đĩa cục bộ (`shared/storage.py`), chống path traversal. Chưa có S3 hay signed URL |

Phần chạy tốt, nên giữ: luồng review, thông báo, gửi gói sang LMS có idempotency, ma trận đề + QTI, phát hiện tài liệu nguồn đổi, các trình soạn, renderer video, hàng đợi job, unit of work, kiểm quyền ở API, bộ test.

## 2. Tham chiếu: các nền tảng lớn tổ chức khóa học thế nào

Dựa trên kiến thức chung về sản phẩm, chưa kiểm lại trên web lần này:

| Nền tảng | Cấp | Hoạt động (item) | Đánh giá |
|---|---|---|---|
| Coursera | Specialization → Course → **Module** (tuần) → Lesson → **Item** | Video, Reading, Practice Quiz, Graded Assignment, Lab, Peer Review, Discussion | Mỗi module có learning objectives và thời lượng. Có quiz luyện tập (không tính điểm) và bài có điểm. Mỗi item hiện thời lượng |
| LinkedIn Learning | Learning Path → Course → **Chapter** → **Video** (2–5 phút) | Video là chính, có exercise files, Notebook, Transcript | Chapter quiz ở cuối chương; final exam để lấy chứng chỉ. Có Introduction / Conclusion cố định (ảnh 2 bạn gửi) |
| Udemy | Course → **Section** → Lecture | Video, Article, Quiz, Coding exercise, Assignment, Practice test | Practice test tách khỏi section |
| Articulate Rise | Course → **Lesson** → Block | Lesson là một trang cuộn gồm các khối | Knowledge check nằm trong bài; quiz lesson riêng |

**Điểm chung:** có ba cấp (khóa → chương/bài → hoạt động). Mục tiêu học đặt ở cấp giữa. Mỗi hoạt động mang một định dạng và một thời lượng. Quiz luyện tập nằm trong bài; bài có điểm nằm cuối khóa hoặc cuối module.

**Đề xuất:** `Course → Lesson → Learning Item`, giống ảnh 1 và 3 bạn gửi, kèm hai quy ước:
- **Lesson** có 1–3 learning objectives đo được, theo động từ Bloom.
- **Bài kiểm tra cuối khóa** là một Lesson đặc biệt (`kind = assessment`), luôn nằm cuối, chứa Graded Assessment và Project (ảnh 1, bài 05).

Không thêm cấp Module ngay (YAGNI). Nếu cần khóa dài nhiều tuần, có thể thêm `section` mỏng phía trên Lesson mà không phải đổi schema (cần chốt, câu hỏi Q1).

## 3. Kiến trúc đích

```mermaid
flowchart TB
  subgraph apps["Phân hệ"]
    cb["AI Course Builder"]
    sb["AI Slide Builder"]
  end
  subgraph shared["Năng lực dùng chung"]
    du["Document Understanding"]
    km["Knowledge Map"]
    gw["AI Gateway"]
    mg["Media Generation<br/>(ảnh, TTS, video, render slide)"]
    qa["Quality Assurance"]
    am["Asset Management<br/>(tài liệu, ảnh, brand kit, template)"]
    rv["Review & Versioning"]
  end
  subgraph out["Xuất"]
    scorm["SCORM / QTI / LMS API"]
    office["PPTX / PDF"]
  end
  cb --> du & km & gw & mg & qa & am & rv
  sb --> du & km & gw & mg & qa & am & rv
  cb -->|"Slide item tham chiếu deck"| sb
  cb --> scorm
  sb --> office
```

Theo module backend (giữ cấu trúc `app/modules/*` + `app/adapters/*` hiện có):

| Module | Hiện có | Đích |
|---|---|---|
| `sources` → **`documents`** | upload, chunk, embed, search | Pipeline nhiều bước (mục 4); cây cấu trúc; hybrid search |
| **`knowledge`** (mới) | — | Knowledge units, concept map, liên kết với objective và item |
| `courses` | kit, artifact, master, formats | Course, Lesson, Learning Item, Lesson Plan, Course Release |
| **`slides`** (mới, tách từ courses/media) | deck là một artifact | Presentation độc lập, theme, brand kit, xuất PPTX/PDF |
| `exams` → **`assessments`** | đề + ma trận trong artifact | Question Bank là thực thể riêng; Lesson Quiz, Final Assessment rút từ bank |
| **`quality`** (mới, tách từ `validate.py`) | kiểm tra lúc xuất bản | Kiểm tra quy tắc + AI, chạy theo item / lesson / course |
| `reviews`, `notifications`, `identity` | ✅ | Giữ; anchor review mở rộng thêm `lesson:` / `item:` |
| `lms_export` | SCORM 1 SCO | Đóng gói theo cấu trúc mới (mục 9) |
| `media` | ảnh, video | Giữ; thêm render PDF / PPTX dùng chung với `slides` |
| `adapters/ai` | OpenAI | Gateway có định tuyến model, prompt registry, ghi chi phí (mục 10) |

## 4. Domain model đích

Nguyên tắc: **tiến hóa từ bảng cũ, không tạo lại hết.** Giữ `kits` (đổi tên ở tầng code thành Course), giữ `artifacts` làm Learning Item để dùng lại versioning, review anchor, publish và `lms_exports.versions`.

```mermaid
erDiagram
  courses ||--o{ lessons : has
  lessons ||--o{ learning_items : has
  learning_items ||--o{ item_versions : "versions (artifact_versions)"
  courses ||--o{ course_releases : "pins item versions"
  lessons ||--o{ objectives : has
  objectives }o--o{ knowledge_units : "covered by"
  learning_items }o--o{ knowledge_units : cites
  documents ||--o{ doc_nodes : "structure tree"
  doc_nodes ||--o{ chunks : has
  knowledge_units }o--o{ chunks : "evidence (page span)"
  question_bank ||--o{ questions : has
  questions }o--o{ objectives : assesses
  learning_items }o--o| presentations : "slide item → deck"
  presentations }o--|| themes : uses
  themes }o--o| brand_kits : from
```

| Bảng | Đổi gì | Ghi chú |
|---|---|---|
| `kits` | Thêm `target_minutes`, `status`; `details.plan` thôi dùng | Giữ tên bảng để không phải sửa FK ở `kit_reviews`, `review_comments`, `notifications`, `lms_exports` |
| `lessons` (mới) | `id, kit_id, ord, kind (lesson / assessment), title, summary, est_minutes, status` | |
| `objectives` (mới) | `id, lesson_id (null = cấp khóa), ord, text, bloom_level` | Thay `details.goals` |
| `artifacts` → Learning Item | Thêm `lesson_id, ord, est_minutes, item_type`; `type` mở rộng: reading, video, slide, scenario, quiz, assessment, project, hands_on | Bỏ `master`; `qr` đổi thành `reading` |
| `course_releases` (mới) | `kit_id, version, items {itemId: version}, note, by` | Phiên bản cấp khóa. `lms_exports.versions` trỏ vào đây |
| `doc_nodes` (mới) | `source_id, version, parent_id, ord, kind (heading / para / table / figure / list), title, page_start, page_end` | Cây cấu trúc tài liệu |
| `source_chunks` | Thêm `node_id, page_start, page_end, char_start, char_end, tokens, tsv (tsvector)` | Hybrid search, trích dẫn nhiều trang |
| `knowledge_units` (mới) | `id, kit_id or org, kind (concept / definition / procedure / rule / fact / example / warning), statement, evidence [{chunkId, page_start, page_end, quote}], status` | Đây là "Knowledge Map". Thay vai trò nguồn kiến thức chung của Master Content |
| `question_bank`, `questions` (mới) | Câu hỏi thành dòng riêng: `type, level, objective_ids, src, approved` | Thay `content.quiz.questions` và khóa ẩn `details.bank` |
| `presentations`, `themes`, `brand_kits` (mới) | Deck độc lập; theme gồm màu, font, layout master; brand kit gồm logo, màu, font của org | |
| `ai_usage` | Thêm `user_id, kit_id, job_id, cost_usd, prompt_id, latency_ms` | |

**Lesson Plan** không cần bảng riêng: là tập hợp `lesson + objectives + knowledge_units được gán + item plan`. Có thể "chốt" nó bằng một bản chụp trong `course_releases` (kind = plan), thay cho việc chốt master.

## 5. Document Understanding Pipeline

```
Upload → 1 Ingest → 2 Parse/OCR → 3 Structure → 4 Chunk → 5 Enrich → 6 Extract → 7 Map → 8 Index
```

Mỗi bước là một job con, ghi tiến độ riêng. Tài liệu dài chạy tuần tự theo trang hoặc mục, thử lại được từng phần.

| Bước | Làm gì | Hiện có | Cần làm |
|---|---|---|---|
| 1 Ingest | Kiểm loại tệp, dung lượng, hash để chống trùng, đếm số trang | Kiểm loại tệp + dung lượng | Hash, giới hạn số trang, thêm PPTX / XLSX / ảnh |
| 2 Parse + OCR | Lấy chữ kèm bố cục; OCR trang không có lớp chữ | pypdf, mammoth | Parser hiểu bố cục (ứng viên cần spike: **Docling**, PyMuPDF + Tesseract; OCR qua dịch vụ đám mây chỉ khi IT cho phép, xem Q6). OCR theo *từng trang*, không theo cả tệp |
| 3 Structure | Dựng cây heading / đoạn / bảng / hình kèm số trang | Regex heading | `doc_nodes`; bảng giữ thành dạng Markdown; hình có chú thích (caption) và ảnh cắt ra |
| 4 Semantic chunking | Chia theo ranh giới cấu trúc với ngân sách token (khoảng 300–800 token), có overlap; không cắt ngang bảng | 1400 ký tự cố định | Chunk mang `section_path`, `page_start..page_end`, nhờ đó **trích dẫn được ý trải qua nhiều trang** |
| 5 Enrich | Tóm tắt từng mục (map), tóm tắt tài liệu (reduce), từ khóa | — | Dùng để lập kế hoạch khóa từ tài liệu dài mà không nhồi hết vào prompt |
| 6 Knowledge extraction | AI rút ra các unit (khái niệm, định nghĩa, quy trình, quy tắc, số liệu, cảnh báo), mỗi unit kèm trích dẫn chính xác | — | Kiểm trích dẫn: `quote` phải khớp chữ trong chunk, sai thì loại |
| 7 Knowledge mapping | Gộp unit trùng giữa các tài liệu, đánh dấu mâu thuẫn, xếp theo chủ đề | Cảnh báo mâu thuẫn trong prompt | Mâu thuẫn thành dữ liệu (để người soạn chọn), không chỉ là một dòng cảnh báo |
| 8 Index | pgvector + full-text tiếng Việt (`unaccent` + tsvector), xếp hạng gộp (RRF) | Chỉ có vector | Hybrid search; tìm trong phạm vi khóa |
| PII | Dò rồi che trước khi gửi AI | Regex, chỉ cảnh báo | Bước bắt buộc giữa 3 và 5 (mục 10) |

Giữ lại: `define_job`, `source_changes` (đổi sang so theo `knowledge_units` thay vì so chuỗi trích), versioning tài liệu nguồn.

## 6. Course Generation Pipeline

```
Brief → Instructional Plan → Structure → Item Plan → Generate → Assess → QA → Review
```

| Bước | Đầu ra | Quy tắc chính | Hiện có |
|---|---|---|---|
| 1 Brief | Đối tượng, trình độ đầu vào, thời lượng mục tiêu, tài liệu được dùng | AI hỏi lại khi thiếu (mục 7) | 🟡 `kit.draft` (chưa có thời lượng) |
| 2 Instructional plan | Objectives cấp khóa (Bloom), tiêu chí đạt | Mỗi objective phải có knowledge unit làm căn cứ | 🟡 goals / takeaways / metrics |
| 3 Structure (adaptive) | Danh sách Lesson, mỗi bài 1–3 objective và các unit được gán | Số bài phụ thuộc lượng unit và thời lượng mục tiêu, không cố định 3–8. Unit không gán vào đâu → cảnh báo bỏ sót | 🟡 dàn ý cố định |
| 4 Item plan | Mỗi bài có các item, mỗi item có định dạng và thời lượng | Chọn định dạng theo loại unit: khái niệm → reading / video; quy trình → slide / hands-on; quyết định → scenario; mỗi bài kết thúc bằng quiz. Người soạn đổi được | ❌ |
| 5 Generate | Nội dung từng item | Chỉ dùng unit và chunk của bài (không đọc lại toàn bộ tài liệu, giữ nhất quán như master đang làm); mỗi item một job, chạy song song | 🟡 dùng lại `draft_qr`, `draft_deck`, `draft_scenario` |
| 6 Assess | Lesson quiz (luyện tập) theo objective của bài; Final Assessment theo ma trận; mọi câu vào Question Bank | Câu hỏi gắn `objective_ids` | ✅ ma trận, 9 dạng câu |
| 7 QA | Báo cáo theo bài và theo item | Quy tắc (giữ `validate.py`) + AI: objective nào chưa có item / câu hỏi phủ, khối không khớp nguồn, trùng lặp, thời lượng lệch quá ±20% | 🟡 |
| 8 Review | Như hiện tại, anchor theo lesson / item | | ✅ |

**Ước lượng thời lượng** (hằng số đặt tên trong một module, chỉnh được): reading khoảng 200 từ/phút; video / slide theo số từ lời đọc, khoảng 140 từ/phút; quiz khoảng 1 phút/câu; scenario khoảng 1,5 phút/cảnh; hands-on và project do người soạn nhập. Đây là giá trị khởi điểm, cần bạn xác nhận (Q4).

## 7. Workflow tạo khóa và câu hỏi về giao diện chat

**Luồng hiện tại** (đã chạy thử trong code): Dashboard (kéo thả tệp + ô mục tiêu) → `/kit/:id/loading` → `KitDetails` (form chi tiết) → `KitOutline` (dàn ý) → `KitPage` (Nội dung → Chốt → tạo định dạng từng cái) → Editor → Review → Xuất.

Các điểm vướng:
- Phải qua nhiều trang form cố định. Muốn sửa dàn ý theo kiểu "gộp bài 2 và 3, thêm phần thực hành" thì phải tự làm tay.
- Mục tiêu, dàn ý và định dạng tách ở ba nơi, không thấy cả khóa trên một màn hình.
- Không có bước AI hỏi lại khi brief thiếu thông tin (đối tượng, thời lượng).

**Luồng đề xuất:**

```
1 Input → 2 Clarify → 3 Plan (Outline + Objectives) → 4 Generate → 5 Edit → 6 Review → 7 Publish → 8 Export
```

**Có nên chuyển sang dạng chat không?** Đề xuất: **chat làm bảng lệnh, canvas có cấu trúc làm nơi lưu kết quả** (giống ChatGPT Canvas hay Claude Artifacts), không chuyển hẳn sang chat.

| | Chat thuần | Form như hiện tại | **Chat + Canvas (đề xuất)** |
|---|---|---|---|
| Nhập ý tưởng mơ hồ | Tốt | Kém | Tốt |
| Sửa nhiều chỗ cùng lúc ("rút còn 1 giờ") | Tốt | Kém | Tốt: AI trả về một bản diff, người soạn chấp nhận hoặc bỏ |
| Thấy cả cấu trúc khóa | Kém (bị trôi trong luồng chat) | Trung bình | Tốt: outline luôn hiện ở canvas |
| Sửa trực tiếp, chính xác | Kém | Tốt | Tốt: sửa ngay trên canvas |
| Dữ liệu kiểm tra được, tái lập được | Kém (lịch sử chat không phải dữ liệu) | Tốt | Tốt: canvas là nguồn sự thật, chat chỉ là lệnh |

Cụ thể:
- **Màn Input:** một ô soạn kiểu chat, đính kèm tệp hoặc chọn từ Library, kèm các chip tùy chọn (đối tượng, thời lượng, trình độ). Thay cho Dashboard hiện tại.
- **Clarify:** AI hỏi tối đa 3 câu dạng lựa chọn nhanh, chỉ khi thiếu. Bỏ qua được.
- **Plan workspace:** bên trái là chat; bên phải là Course Outline (như ảnh 1) kèm objectives từng bài (như ảnh 3), thời lượng và cảnh báo độ phủ. Mỗi lệnh AI tạo một *đề xuất thay đổi* hiện dạng diff; chấp nhận mới ghi. Trên outline vẫn kéo thả, sửa tên, thêm item được.
- **"Duyệt kế hoạch"** thay cho "Chốt nội dung": chốt Lesson Plan rồi mới sinh item hàng loạt (giữ nguyên tắc nội dung trước, định dạng sau).

Cần thêm vào backend: bảng `plan_threads` / `plan_messages`, endpoint `POST /courses/:id/plan/commands` trả về patch (JSON Patch trên outline), và `POST .../apply`.

## 8. Màn hình

| Màn | Hiện tại (file) | Đích |
|---|---|---|
| Dashboard | `Dashboard.jsx`: ô tải tệp + mục tiêu, "Tiếp tục công việc" | Ô soạn kiểu chat chọn Course hoặc Slides; danh sách gần đây; review cần xử lý (giữ) |
| Library | `Lists.jsx`: Tài liệu nguồn, Kho đề | Tab: Khóa học, Bộ slide, Tài liệu (có trạng thái pipeline từng bước), Question Bank, Brand kit / Template |
| Course Outline | `KitFlow.jsx` (Details, Outline) | Plan workspace (mục 7), như ảnh 1 + 3 |
| Course Workspace | `KitPage.jsx` (MasterPanel, thẻ định dạng) + `Editor.jsx` | Cây Lesson → Item bên trái; editor của item ở giữa (dùng lại `CourseEditor`, `DeckEditor`, `ScenarioEditor`, `VideoEditor`, `QuizEditor`); panel nguồn / QA / AI bên phải. Bỏ MasterPanel và lưới định dạng |
| Review | `Review.jsx`: danh sách góp ý theo tài liệu | Duyệt theo cây khóa: xem từng bài như người học, góp ý gắn `lesson / item / anchor`; tiến độ duyệt theo bài |
| Slide Workspace | `DeckEditor` trong `OtherEditors.jsx` | Màn riêng: chat + canvas slide; panel theme / brand; xuất |

## 9. Đánh giá: Lesson Quiz, Final Assessment, Question Bank và SCORM

| Khái niệm | Định nghĩa đề xuất | Hiện tại |
|---|---|---|
| **Question Bank** | Kho câu hỏi cấp org hoặc cấp khóa. Câu gắn objective, dạng, độ khó, nguồn, trạng thái duyệt | Câu nằm trong JSON của từng đề; Kho đề là khóa ẩn |
| **Lesson Quiz** | Item `quiz` trong bài. Luyện tập, chấm tự động, phản hồi ngay, không tính điểm khóa (hoặc tính theo trọng số, Q3) | Quiz trong `qr`, chế độ `practice` |
| **Final Assessment** | Item `assessment` trong lesson `kind = assessment`. Rút theo ma trận từ bank, có điểm đạt | `exam`, chỉ xuất QTI |

**SCORM theo cấu trúc mới:**
- `imsmanifest.xml` có `organization` → `item` cho từng Lesson (lồng `item` cho Learning Item nếu cần), để LMS hiện mục lục đúng cấu trúc.
- **Một SCO hay nhiều SCO** (Q2). Một SCO điều hướng bên trong thì tương thích tốt nhất, nhưng LMS chỉ thấy một điểm và một trạng thái. Mỗi Lesson là một SCO thì LMS theo dõi được từng bài, nhưng mỗi SCO chỉ có 4096 ký tự `suspend_data` và một số LMS xử lý multi-SCO kém. Đề xuất mặc định **một SCO**, đọc tiến độ theo `lesson/item`, và để multi-SCO là tùy chọn khi xuất.
- Trình học (`web/src/scorm/main.jsx`) đổi từ danh sách định dạng (`unitsOf` theo type) sang cây Lesson → Item, có thời lượng và trạng thái từng bài. Hiện `unitsOf`, `ORDER` và `offline_quiz` đều gắn với type, nên phải sửa.
- Final Assessment trong gói SCORM sẽ để lộ đáp án ở phía trình duyệt. Giữ quy tắc hiện tại (đề chính thức đi QTI, không vào SCORM) hay cho phép đưa vào gói kèm cảnh báo: cần bạn chọn (Q3).
- Cân nhắc **cmi5 / SCORM 2004** ở giai đoạn sau. Hiện chưa có yêu cầu nên chưa làm.

## 10. Rà soát nền tảng

| Mảng | Vấn đề | Đề xuất | Mức |
|---|---|---|---|
| AI Gateway | ✅ Đã tách provider theo cấu hình (openai, openai_compatible, azure, mock; responses/chat; json_schema/json_object/prompt). Còn lại: mọi tác vụ dùng chung một mức reasoning; prompt nằm rải trong code; không có fallback | `ai_json(task=...)` tra bảng chính sách: model, effort, max tokens, timeout cho từng task. Prompt registry có phiên bản (ghi `prompt_id` vào `ai_usage`). Thêm bộ eval nhỏ cho các prompt chính | Cao |
| Token / chi phí | Chỉ ghi theo org + feature | Thêm user, khóa, job, chi phí ước tính; trần chi phí cho mỗi job sinh khóa; màn admin xem chi phí | Trung bình |
| Worker | Không có ưu tiên, không hủy được (C4 ghi "Job Stop: chưa có"), một job sinh khóa có thể chạy rất lâu | Thêm `priority`, `parent_id` (chia job con: mỗi item một job), `cancel_requested`; heartbeat thay cho ngưỡng cố định 10 phút | Cao, cần cho pipeline mới |
| Storage | Ổ cục bộ, khóa tệp không có tiền tố org | Khóa `orgs/{orgId}/...`; adapter S3-compatible sau một interface `put/get/url` (đã có hình dạng sẵn trong `shared/storage.py`) | Trung bình |
| Multi-tenancy | Chỉ lọc ở tầng app; chỉ cần quên `orgId` ở một truy vấn là lộ dữ liệu | Để sau (Q5: một công ty). Khi cần: Postgres **RLS** theo `current_setting('app.org_id')` trong unit of work + test cross-tenant | Thấp (đã hoãn) |
| PII | Dò bằng regex, không che; chữ gốc gửi thẳng cho OpenAI | Bước dò + che (ẩn số, email, tên khi được cấu hình) trước khi gửi AI; tài liệu `sensitive` bắt buộc người soạn xác nhận; log không chứa nội dung | Cao |
| Observability | Không có request id, trace hay metrics | `X-Request-ID` truyền qua log, job, ai_usage; OpenTelemetry (FastAPI + psycopg + httpx); metrics cho thời gian job và tỷ lệ lỗi AI; error tracking | Trung bình |
| Rate limit | Bộ đếm trong RAM từng tiến trình (`shared/http.py`) | Giữ cho môi trường dev; production đặt ở reverse proxy hoặc Redis | Thấp |

## 11. Ảnh hưởng tới file, API và schema

| Khu vực | File / API | Hành động |
|---|---|---|
| Schema | `shared/tables.py`, `migrations/versions/0005+` | Thêm bảng mới; thêm cột cho `artifacts`, `source_chunks`, `ai_usage` |
| Đọc tài liệu | `adapters/extract.py`, `modules/sources/service.py` | Viết lại thành pipeline; giữ route `/api/sources` |
| Master | `courses/master.py`, `jobs.py:_master_content`, `kit_routes.py:create_master`, `validate.py` (nhánh master), `FORMATS.master`, `MasterPanel` | Bỏ sau khi migrate. `require_locked` → `require_plan_approved` |
| Sinh khóa | `courses/jobs.py`, `drafts.py`, `schemas.py` | Thay `kit.draft` / `kit.outline` / `artifact.generate` bằng `course.plan`, `course.structure`, `item.generate`. Dùng lại `draft_qr`, `draft_deck`, `draft_scenario` làm generator cho từng item |
| API khóa | `/api/kits/*` | Thêm `/kits/:id/lessons`, `/lessons/:id/items`, `/kits/:id/plan/*`, `/kits/:id/releases`. Giữ `/api/artifacts/*` cho item (đổi tên dần) |
| Đề | `exams/*`, `bank_routes.py`, khóa ẩn `details.bank` | Question Bank thành bảng; migrate câu từ JSON |
| SCORM | `lms_export/scorm.py`, `web/src/scorm/*` | Manifest và trình học theo cây bài |
| Review | `Review.jsx:anchorsOf`, `review_comments.anchor` | Thêm anchor `lesson:` / `item:`; giữ `artifactId` |
| Frontend | `KitFlow.jsx`, `KitPage.jsx`, `Dashboard.jsx`, `Lists.jsx`, `data.js` | Thay bằng Plan workspace, Course Workspace, Library mới |
| Seed / test | `db/seed-data/prototype.json`, `tests/test_kits.py`, `test_export.py`, `test_content_v2.py` | Viết lại theo cấu trúc mới |

## 12. Xung đột giữa thiết kế cũ và mới

| # | Xung đột | Cách xử lý |
|---|---|---|
| C1 | Master là một artifact có phiên bản; định dạng ghi `basedOn` = phiên bản master. Mô hình mới không còn master | `basedOn` trỏ sang phiên bản Lesson Plan (`course_releases kind=plan`). Cảnh báo "soạn từ bản cũ" giữ nguyên logic |
| C2 | Quiz nằm trong JSON của `qr` (`lessons[kind=quiz]`) | Tách thành item `quiz` riêng; trình học và `offline_quiz` đọc từ item |
| C3 | Kho đề dùng khóa ẩn `details.bank` | Bảng `questions`; đề trong bank không cần khóa ẩn nữa |
| C4 | Một artifact `qr` chứa nhiều bài; mô hình mới là một item thuộc một bài | Migration tách mỗi `lesson` trong JSON thành một Lesson + một item reading |
| C5 | Deck định vị phần tử bằng % và cqw, có xoay, hình tự do | Xuất PPTX bằng `python-pptx` chỉ giữ được gần đúng (font, xoay, ảnh nền); cần giới hạn rõ, hoặc xuất PDF chính xác từ SVG |
| C6 | SCORM `unitsOf` đọc theo type; `suspend_data` lưu theo chỉ số item | Gói cũ đã giao cho LMS vẫn chạy. Gói mới dùng `identifier` mới hoặc tăng version manifest; ghi chú trong INTEGRATION.md |
| C7 | `review_comments.artifactId` + anchor dạng chuỗi | Giữ; item vẫn là artifact nên không vỡ |

## 13. Đã chốt

Ngày 16/12/2026: theo đúng cột đề xuất bên dưới. Bổ sung: **security để sau** (Q5 không bật RLS, che PII chuyển sang phase 6); **AI phải đổi được nhà cung cấp qua cấu hình** để sau dùng LLM công ty (đã làm, xem [AI-PROVIDERS.md](AI-PROVIDERS.md)).

| # | Câu hỏi | Đã chốt |
|---|---|---|
| Q1 | Có cần cấp Module / Section trên Lesson (khóa nhiều tuần) không? | Chưa cần. Để `lessons.section` dạng chữ, tùy chọn |
| Q2 | SCORM: một SCO hay mỗi Lesson một SCO? LMS thật của công ty là gì? | Một SCO mặc định; multi-SCO là tùy chọn sau khi biết LMS |
| Q3 | Final Assessment có được vào gói SCORM (chấp nhận lộ đáp án) hay chỉ đi QTI / LMS API? Lesson quiz có tính vào điểm khóa không? | Giữ như hiện tại: đề chính thức chỉ đi QTI; lesson quiz không tính điểm |
| Q4 | Hằng số ước lượng thời lượng (mục 6) và thời lượng mục tiêu mặc định của một khóa? | Như mục 6; mặc định 60 phút |
| Q5 | Multi-tenancy là yêu cầu thật (SaaS nhiều công ty) hay chỉ một công ty? | Một công ty; chưa bật RLS |
| Q6 | OCR và AI được phép gửi tài liệu ra dịch vụ ngoài không? Có cần chạy model on-prem không? | OCR chạy tại chỗ (Tesseract / Docling); AI theo `AI_PROVIDER` (OpenAI bây giờ, LLM công ty sau); che PII để sau |
| Q7 | Dữ liệu hiện có (khóa demo, seed) có cần migrate không, hay được làm mới? | Làm mới seed, không migrate dữ liệu cũ |
| Q8 | Slide Builder có dùng cho người ngoài phòng đào tạo không (vai mới, quyền chia sẻ)? | Dùng chung vai author; chưa thêm vai mới |
| Q9 | PPTX phải sửa được (chữ thật) hay chỉ cần trông đúng (ảnh mỗi slide)? | Chữ thật cho layout chuẩn; slide tự do quá phức tạp thì xuất ảnh, có cảnh báo |
| Q10 | Danh sách loại Learning Item ở bản đầu: video, reading, slide, scenario, quiz, assessment, project, hands-on: có thừa hay thiếu không? | Bản đầu bỏ `hands_on` và `project`, hoặc để người soạn tự nhập, AI chưa sinh |

## 14. Lộ trình

Mỗi phase kết thúc khi qua đủ acceptance criteria và toàn bộ test (cũ đã sửa + mới) đều pass. Tuân thủ TDD và coverage ≥ 80% theo `.claude/rules`.

### Phase 0: Chốt quyết định và spike (khoảng 1 tuần)
- Trả lời Q1–Q10. Spike parser: Docling so với PyMuPDF + Tesseract trên 5 tài liệu thật (PDF chữ, PDF scan, DOCX có bảng, PPTX, tài liệu hơn 150 trang).
- **AC:** bảng so sánh độ chính xác chữ, cấu trúc và thời gian xử lý; chọn được một parser; ADR được ghi ở `docs/adr/`.

### Phase 1: Domain model mới (2–3 tuần)
- Bảng `lessons`, `objectives`, `course_releases`; thêm cột cho `artifacts`; API lessons / items; migration dữ liệu cũ (nếu Q7 cần) hoặc seed mới.
- Course Workspace tối thiểu: cây Lesson → Item, mở editor hiện có.
- Nền tảng: `request_id`, khóa tệp theo org.
- **AC:** tạo, sắp xếp, xóa lesson và item qua API và UI; item dùng lại được mọi editor cũ; publish item và tạo course release; review góp ý theo item; seed mới theo cấu trúc Lesson → Item.
- **Test:** unit cho service lesson / item; integration cho route mới; migration test (upgrade trên DB có dữ liệu mẫu cũ); E2E: tạo khóa thủ công 2 bài × 3 item.
- **Tiến độ (16/12/2026):** xong bảng `lessons`, `course_releases`, cột `artifacts.lesson_id/ord`; API lessons / items / releases; bỏ Master Content; Course Workspace (cây bài, thêm/sắp xếp/xóa, phát hành); seed mới; thời lượng ước tính; test `test_lessons.py`. Chưa làm: bảng `objectives` riêng (đang để `lessons.objectives` jsonb), `request_id`, khóa tệp theo org, E2E Playwright.
- **Rà soát (16/12/2026):** Bài đọc thành item `text {blocks}` (bỏ `lessons` lồng trong item), schema nội dung từng dạng được máy chủ kiểm tra, metadata item (role, bắt buộc, mục tiêu, knowledge refs, thời lượng), item ngang hàng soạn từ tài liệu nguồn, Kiểm tra nhanh / cuối bài / cuối khóa, release chụp cả cấu trúc và ghi thay đổi, SCORM theo bài, migration `0006`. Chi tiết, AC và kết quả test: [PHASE1-REVIEW.md](PHASE1-REVIEW.md).

### Phase 2: Document Understanding (3–4 tuần)
- Pipeline 8 bước (mục 5), `doc_nodes`, chunk mang số trang, hybrid search, knowledge units + kiểm trích dẫn. Che PII để phase 6.
- Library hiện trạng thái pipeline từng bước.
- **AC:** PDF scan đọc được; trích dẫn hiện đúng khoảng trang, kể cả ý qua nhiều trang; tài liệu 300 trang xử lý xong không lỗi, thử lại được từng phần; quote của unit khớp nguồn 100% (sai bị loại).
- **Test:** bộ tài liệu mẫu cố định + snapshot cây cấu trúc; unit cho chunker (không cắt ngang bảng, overlap đúng); eval nhỏ cho extraction (precision của trích dẫn).
- **Tiến độ (16/12/2026):** xong pipeline 8 bước (job `source.step`, điểm khôi phục, thử lại từng phần), đọc PDF / scan (OCR Tesseract) / DOCX / PPTX / XLSX / TXT / MD, `doc_pages`, `doc_nodes`, chunk có trang + spans, tìm kiếm lai (pgvector + `tsvector` bỏ dấu, RRF), tóm tắt tài liệu dùng khi lập dàn ý, `knowledge_units` (trích dẫn kiểm nguyên văn), trùng / mâu thuẫn (`knowledge_conflicts`) và chọn nguồn đúng, Thư viện hiện từng bước. Migration `0007`, test `test_documents.py`. Chi tiết, AC và kết quả test: [PHASE2-REPORT.md](PHASE2-REPORT.md).

### Phase 3: Course Generation + Plan workspace (3–4 tuần)
- Pipeline mục 6; ước lượng thời lượng; chọn định dạng; Plan workspace dạng chat + canvas có diff; bỏ Master Content trên UI.
- **AC:** từ prompt + tài liệu ra outline có objective từng bài, thời lượng tổng lệch không quá ±20% so với mục tiêu; một lệnh chat ("thêm bài thực hành", "rút còn 45 phút") tạo diff áp dụng được; mọi item sinh ra có trích dẫn tới knowledge unit; báo cáo QA liệt kê objective chưa được phủ.
- **Test:** unit cho bộ ước lượng và quy tắc chọn định dạng; integration với AI mock tất định; E2E: luồng prompt → plan → duyệt → sinh → mở item.
- **Tiến độ (16/12/2026):** xong câu hỏi lại (Clarify), kế hoạch có mục tiêu Bloom gắn đơn vị kiến thức, số bài theo thời lượng và lượng kiến thức, chọn định dạng theo loại kiến thức, co giãn thời lượng ±20%, Plan workspace chat + canvas (đề xuất → diff → Áp dụng / Bỏ qua, phát hiện đề xuất cũ), "Duyệt kế hoạch" thay "Tạo khóa học", item trích `unitIds`, báo cáo QA. Migration `0008`, test `test_planning.py`. Chưa làm: QA bằng AI, E2E Playwright (đang E2E mức API + kiểm tay trên trình duyệt). Chi tiết: [PHASE3-REPORT.md](PHASE3-REPORT.md).

### Phase 4: Đánh giá + SCORM (2 tuần)
- Bảng Question Bank, Lesson Quiz, Final Assessment; manifest và trình học theo cây bài; QTI rút từ bank.
- **AC:** gói nhập được vào LMS demo, hiện mục lục theo bài, tiến độ resume đúng; lesson quiz chấm cục bộ; final assessment theo quy tắc Q3; câu dùng lại được giữa hai đề.
- **Test:** cập nhật `test_export.py`, `test_bank.py`; kiểm schema manifest; E2E trên `apps/company-lms`.
- **Tiến độ (16/12/2026):** xong bảng `questions` (Question Bank) đồng bộ khi lưu đề, dùng lại câu giữa các đề (tách câu khi sửa), Đánh giá cuối khóa rút câu đã duyệt từ ngân hàng (`fromBank`); SCORM theo Q2/Q3: Đánh giá cuối khóa không vào gói, Lesson Quiz chấm cục bộ (`mustPass`), không báo điểm, chọn một SCO hoặc mỗi bài một SCO, key ổn định và học tiếp qua `lesson_location`; LMS demo đọc gói nhiều SCO. Migration `0009`, test `test_assessment.py`. Chưa làm: gắn mục tiêu từng câu, màn quản lý ngân hàng, thử nhiều SCO trên LMS thật, Playwright. Chi tiết: [PHASE4-REPORT.md](PHASE4-REPORT.md).

### Phase 5: AI Slide Builder độc lập (3 tuần, chạy song song được từ sau phase 2)
- `presentations`, `themes`, `brand_kits`; tạo từ prompt / tài liệu ra outline rồi slide; Slide Workspace chat + canvas dùng lại `SlideKit` / `SlideTools`; xuất PDF (từ renderer SVG sẵn có) và PPTX; Slide item trong khóa tham chiếu một presentation.
- **AC:** tạo deck không cần khóa; đổi theme hoặc brand kit thì cả deck cập nhật; PDF giống canvas (so ảnh, sai khác dưới ngưỡng); PPTX mở được trong PowerPoint / Keynote, chữ sửa được ở layout chuẩn.
- **Test:** unit cho bộ map layout → PPTX; golden image cho PDF; E2E tạo, sửa, xuất.
- **Tiến độ (16/12/2026):** xong bảng `presentations`, `presentation_messages`, `themes`, `brand_kits`; tạo bộ slide từ yêu cầu / tài liệu (dàn ý → duyệt → job `slides.generate`) hoặc bộ trống; Slide Workspace dùng lại canvas, thêm chat đề xuất (Áp dụng / Bỏ qua, phát hiện đề xuất cũ), đổi theme / brand kit tính lúc vẽ; xuất PDF (renderer SVG + resvg) và PPTX (python-pptx, chữ thật ở bố cục chuẩn, slide lạ thành ảnh kèm cảnh báo theo Q9); Slide item liên kết bộ slide (tách, dùng bộ có sẵn, đồng bộ, bỏ liên kết). Migration `0010`, test `test_slides.py` kèm ảnh mẫu PDF. Chưa làm: PDF có chữ chọn được, nhúng font vào PPTX, slide master, Playwright. Chi tiết: [PHASE5-REPORT.md](PHASE5-REPORT.md).

### Phase 6: Hoàn thiện nền tảng (1–2 tuần, có thể rải dần)
- ✅ Provider AI theo cấu hình (làm sớm, ngày 16/12/2026).
- Chính sách model theo task, prompt registry, chi phí theo khóa / người dùng, hủy job, OpenTelemetry, adapter S3.
- Security: che PII trước khi gửi AI, RLS nếu có nhiều công ty.
- **AC:** màn admin thấy chi phí theo khóa; hủy được job đang chạy; trace nối được từ request tới job tới lần gọi AI.

## 15. Không làm trong đợt này

Vai người học, AI Tutor, thi có giám sát (đã bỏ theo STUDIO.md); SSO; cmi5 / SCORM 2004; cộng tác thời gian thực trên một item; sinh video có người thật.
