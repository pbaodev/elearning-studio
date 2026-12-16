# Phase 3: Course Generation + Plan workspace, báo cáo

Ngày 16/12/2026. Phạm vi lấy từ [GAP-ANALYSIS.md](GAP-ANALYSIS.md) §6, §7, §14 (Phase 3). Quyết định áp dụng: Q3 (Quiz cuối bài không tính điểm khóa), Q4 (mặc định 60 phút, đọc 200 từ/phút, lời đọc 140 từ/phút), Q10 (không sinh Thực hành bằng AI). Thiết kế chi tiết: [STUDIO.md](STUDIO.md) §5b.

## 1. Thay đổi

**Luồng tạo khóa**

- Trước đây: Chi tiết → Dàn ý (tên bài + ý chính + chọn dạng) → Tạo khóa học.
- Bây giờ: Chi tiết → câu hỏi lại → Plan workspace → **Duyệt kế hoạch** → AI soạn item → QA.
- Trang chủ có các chip thời lượng 30 / 45 / 60 / 90 phút. Chọn sẵn thì AI không hỏi lại thời lượng.

**Dữ liệu (migration `0008_plan_workspace`)**

- Thêm cột `lessons.unit_ids`: các đơn vị kiến thức của bài.
- Thêm bảng `plan_messages`: chat của Plan workspace. Mỗi tin trả lời của AI có thể kèm một đề xuất, trạng thái là `proposed`, `applied` hoặc `discarded`. Trạng thái `stale` không lưu mà tính ra khi đọc.
- `kits.details` có thêm:
  - `targetMinutes`, `clarify` (câu hỏi lại và câu trả lời), `notes`.
  - `outline` mới gồm `sections[{id, t, summary, items, objectives[{id, text, bloom, unitIds}], unitIds, plan[{id, type, title, purpose, minutes, objectiveIds}]}]`, cùng `unassigned`, `warnings`, `totalMinutes`.

**Máy chủ (`app/modules/courses/`)**

- `planning.py` chứa hàm thuần, không đọc CSDL:
  - Số bài, quy tắc chọn định dạng, thời lượng từng item.
  - Co giãn thời lượng về ±20%, chuẩn hóa kế hoạch, cảnh báo độ phủ, so khác biệt giữa hai bản.
- `units.py`:
  - Lấy đơn vị kiến thức đang dùng được của tài liệu khóa. Nhiều quá thì giữ 120 đơn vị gần mục tiêu nhất.
  - Mã hóa đơn vị thành `U1…` khi đưa cho AI.
  - Tìm đoạn nguồn chứa các đơn vị của bài.
- `plan_ai.py`:
  - Câu hỏi lại, tối đa 3 câu, có lựa chọn sẵn.
  - Lập kế hoạch và lệnh chat. AI trả mã `U`, máy chủ đổi lại thành id.
  - Có mock tất định cho test.
- `plan_service.py`:
  - Lập và lưu kế hoạch.
  - Lệnh chat tạo đề xuất gồm JSON Patch và danh sách thay đổi bằng chữ.
  - Áp dụng đề xuất. Nếu kế hoạch đã đổi từ lúc AI đề xuất thì trả 409.
  - Trả lời câu hỏi lại.
- `qa.py`: báo cáo QA theo bài và theo item.
- `plan_routes.py`: API của Plan workspace và QA (danh sách ở STUDIO §5b).
- Job `kit.draft` soạn chi tiết, rồi hỏi lại. Job `kit.outline` lập kế hoạch.
- "Duyệt kế hoạch" (`/generate`):
  - Tạo từng bài kèm mục tiêu và đơn vị kiến thức.
  - Mỗi item kế hoạch thành một item, mang số phút, `unitIds` và `objectiveIds`.
  - Quiz cuối bài sinh theo ma trận, số câu bằng số phút dự kiến (1 phút mỗi câu), tối thiểu 3 và tối đa 10 câu.
- Soạn item:
  - Căn cứ là các đoạn chứa đơn vị kiến thức của bài. Bài chưa có đơn vị thì tìm trong tài liệu như trước.
  - Prompt ghi số từ cần viết theo số phút: Bài đọc 200 từ/phút, lời đọc 140 từ/phút.
  - `knowledgeRefs[].unitIds` và `srcRef.unitIds` ghi đơn vị nào đã dùng.
- Quiz cuối bài: bài chưa có item dạy thì Quiz lấy câu hỏi từ đơn vị kiến thức của bài.

**Giao diện (`apps/web/src/pages/`)**

- `KitPlan.jsx`, chia hai bên:
  - Bên trái là chat:
    - Câu hỏi lại dạng chip; trả lời xong thì tự lập kế hoạch.
    - Lệnh gợi ý sẵn.
    - Tin đề xuất kèm danh sách thay đổi và hai nút Áp dụng / Bỏ qua.
  - Bên phải là canvas:
    - Bài, mục tiêu (chọn mức Bloom), item (dạng, tên, số phút).
    - Huy hiệu tổng / mục tiêu, cảnh báo, kiến thức chưa thuộc bài nào.
    - Sửa xong tự lưu; bấm Duyệt thì lưu ngay phần còn chờ.
- `KitQa.jsx`: nút **QA** trong Course Workspace mở báo cáo.
- Đường dẫn `/kit/:id/outline` chuyển sang `/kit/:id/plan`. Bỏ màn dàn ý cũ.

## 2. Acceptance criteria

| AC | Kết quả | Kiểm bằng |
|---|---|---|
| Prompt + tài liệu ra kế hoạch có mục tiêu từng bài, tổng thời lượng lệch không quá ±20% mục tiêu | Đạt | `test_plan_has_objectives_grounded_in_units_and_fits_target`, `test_fit_to_target_lands_within_twenty_percent` (30–120 phút); chạy AI thật (OpenAI) với runbook-demo.pdf ra 47/45 phút, với nghi-phep.docx ra 44/45 phút, mục tiêu nào cũng gắn đơn vị kiến thức |
| Lệnh chat ("thêm bài thực hành", "rút còn 45 phút") tạo diff áp dụng được | Đạt | `test_chat_shorten_creates_diff_then_apply`, `test_chat_add_practice_lesson`, `test_stale_proposal_is_rejected_after_manual_edit`; AI thật: "thêm bài thực hành xử lý tình huống rollback" thêm được bài Tình huống + Quiz; "rút còn 30 phút" cho 34/30 phút và bỏ một Slide |
| Mọi item sinh ra trích dẫn tới knowledge unit | Đạt với item dạy. Quiz trích qua câu hỏi, chưa ghi `unitIds` ở mức item | `test_approve_generates_items_citing_knowledge_units`; AI thật: 6/6 item dạy có `knowledgeRefs` kèm `unitIds` |
| Báo cáo QA liệt kê mục tiêu chưa được phủ | Đạt | `test_qa_report_lists_uncovered_objectives`; modal QA kiểm trên trình duyệt |

## 3. Kết quả kiểm thử

**Tự động**

- `pytest`: 163/163 đạt. Riêng `test_planning.py` có 37 test:
  - Unit test cho bộ ước lượng thời lượng và quy tắc chọn định dạng.
  - Integration test qua API với AI mock.
  - E2E mức API: prompt → plan → duyệt → sinh → mở item.
- `test_kits.py` sửa theo luồng mới:
  - Bài có Quiz cuối bài.
  - Sửa `plan` thay cho `formats`.
  - Lỗi kế hoạch rỗng mock qua `plan_ai.draft_plan`.
- `ruff`: sạch. `vite build`: đạt.

**Chạy tay với OpenAI và Chrome**

Luồng đã chạy: chi tiết → câu hỏi lại → lập kế hoạch → lệnh chat → Áp dụng → sửa tay số phút → Duyệt kế hoạch → Course Workspace → QA.

- Câu hỏi lại bám sát tài liệu (trình độ, trọng tâm).
- Khi sửa tay để tổng lệch quá 20%, cảnh báo hiện ngay.

**Chưa có E2E Playwright.** Repo chưa cài Playwright, nên phần E2E là test mức API cộng kiểm tay trên trình duyệt.

## 4. Vấn đề còn tồn tại

- **Tài liệu ít kiến thức thì item ngắn hơn kế hoạch.** Ví dụ nghi-phep.docx chỉ có 3 đơn vị kiến thức nhưng mục tiêu là 30 phút: kế hoạch đạt 30 phút, còn nội dung AI viết ra chỉ khoảng 18 phút, vì AI không bịa thêm ngoài tài liệu.
  - Kế hoạch giờ cảnh báo sớm khi số phút của item dạy vượt khoảng 4 phút cho mỗi đơn vị kiến thức.
  - QA cũng báo các item lệch kế hoạch.
  - Hướng xử lý tiếp: giới hạn số phút theo lượng kiến thức ngay khi lập kế hoạch, hoặc gợi ý bổ sung tài liệu.
- **QA mới dùng quy tắc.** Chưa có AI kiểm tra mục tiêu có thật sự được dạy, hay mức Bloom có khớp với câu hỏi.
- Quiz cuối bài chưa ghi `unitIds` ở mức item, và chưa gắn từng câu hỏi với một mục tiêu cụ thể. QA đang coi Quiz kiểm tra mọi mục tiêu của bài.
- Lệnh chat do AI hiểu. Bản mock chỉ hiểu 5 mẫu lệnh. Diff hiện thay đổi số phút ở mức tổng, chưa liệt kê đổi phút của từng item.
- Canvas chưa kéo thả để chuyển đơn vị kiến thức giữa các bài, và chưa có hoàn tác.
- Chưa có E2E Playwright.
- Vẫn hoãn theo quyết định trước: RLS, PII, bảng `objectives` riêng.
