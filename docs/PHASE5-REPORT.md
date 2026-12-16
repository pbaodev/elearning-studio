# Phase 5: AI Slide Builder độc lập, báo cáo

Ngày 16/12/2026. Phạm vi lấy từ [GAP-ANALYSIS.md](GAP-ANALYSIS.md) §14 (Phase 5). Các quyết định áp dụng:

- **Q8:** bộ slide dùng chung vai author. Ai soạn được khóa thì soạn được bộ slide (`require_editor`).
- **Q9:** bố cục chuẩn xuất PPTX bằng chữ thật. Slide quá phức tạp xuất thành ảnh, kèm cảnh báo.

Thiết kế chi tiết nằm ở [STUDIO.md](STUDIO.md) §6c.

## 1. Thay đổi

**Dữ liệu (migration `0010_slide_builder`)**

| Bảng | Nội dung |
|---|---|
| `presentations` | `title`, `brief` (yêu cầu, đối tượng, số slide, tài liệu nguồn), `outline`, `content.slides`, `theme_id`, `brand_kit_id`, `status` (`outline` → `generating` → `ready` / `failed`), `job_id`, `rev` |
| `presentation_messages` | Lệnh chat và đề xuất `{baseRev, ops, changes}`, trạng thái `proposed` / `applied` / `discarded` |
| `themes` | Theme riêng của công ty (`tokens`: màu nhấn, nền, bộ font) |
| `brand_kits` | Tên, màu nhấn, bộ font, logo, chân trang, `is_default` |

**Theme và brand kit (`app/modules/slides/themes.py`)**

- Không lưu theme vào slide. Lúc vẽ hoặc xuất, `effective_theme(tokens, brand)` mới tính ra `{accent, font, bg, logo, footer, head, body}`.
- Brand kit thay màu nhấn và bộ font của theme, thêm logo ở góc trên phải và chân trang.
- Có 5 theme sẵn trong code (Cổ điển, Biển, Rừng, Cát, Mận). Theme riêng lưu ở bảng `themes`. Xóa theme đang dùng thì các bộ slide dùng nó về Cổ điển.
- Kit đầu tiên tự thành mặc định, và bộ slide mới tự gắn kit mặc định.
- Renderer SVG (`media/slide_svg.py`) nhận thêm `theme`. Video không truyền theme nên vẫn vẽ như cũ.

**Tạo bộ slide**

1. `POST /api/presentations` với yêu cầu, đối tượng, số slide (3–20), tài liệu nguồn và theme.
2. AI lập dàn ý ngay trong request (`draft_outline`), có căn cứ từ tài liệu nguồn.
3. Người soạn sửa dàn ý: đổi tiêu đề và ý, thêm, bớt, sắp xếp.
4. **Duyệt dàn ý** chạy job `slides.generate`. Job soạn đủ slide gồm bố cục, nội dung và ghi chú người trình bày. Lần chạy cuối vẫn lỗi thì bộ slide chuyển `failed`.

Ngoài ra có "Tạo bộ trống, tự soạn": bộ slide sẵn sàng ngay, chỉ có một slide bìa.

**Sửa bằng chat (`deck_ops.py`, `workspace.py`)**

- AI trả các thao tác `insert`, `delete`, `move`, `update` theo số thứ tự slide. Hệ thống tạo đề xuất kèm danh sách thay đổi, ví dụ `Thêm slide 4 "Checklist ngày đầu tiên"`. Người soạn bấm **Áp dụng** hoặc **Bỏ qua**.
- `apply_ops` là hàm thuần:
  - `update` cùng bố cục chỉ thay các trường được gửi, giữ định dạng tay (`st`) và phần tử tự do.
  - Đổi bố cục thì chuyển nội dung sang trường của bố cục mới (`convert_layout`).
  - Thao tác sai số thứ tự bị bỏ qua. Không bao giờ xóa slide cuối cùng.
- Ghi đồng thời được chặn bằng `rev`:
  - Ghi với `rev` cũ trả 409 `stale_presentation`. Trình soạn báo lỗi và tải lại.
  - Đề xuất lập trên bản cũ được đánh dấu "cũ". Áp dụng đề xuất đó trả 409 `stale_proposal`.

**Xuất**

- **PDF** (`render.py`): mỗi slide đi qua SVG có theme, rồi thành PNG bằng resvg (×1,5), rồi ghép thành PDF 16:9 ở 144 dpi. PDF dùng cùng renderer với video và với ảnh mẫu của test.
- **PPTX** (`pptx_export.py`, `pptx_shapes.py`): dùng python-pptx với toạ độ theo khung 1280×720 (1 px = 9525 EMU, cỡ chữ px × 0,75 = pt).
  - Bố cục chuẩn thành chữ thật sửa được. Gồm bìa, ý chính, các bước, ảnh, hai cột, bảng, số liệu, trích dẫn và mục.
  - Giữ được bullet và số thứ tự thật (`buChar`, `buAutoNum`), bảng thật, ghi chú người trình bày, góc xoay, độ trong suốt, logo và chân trang của brand kit.
  - Bố cục lạ hoặc slide có hơn 20 phần tử tự do thì cả slide thành ảnh.
- `GET …/export/check` liệt kê cảnh báo trước khi tải:
  - Slide nào xuất thành ảnh, và vì sao.
  - Font cần cài.
  - Định dạng tay chỉ được xuất gần đúng.

**Slide item trong khóa (`routes.py`, `courses/items.py`)**

- Item giữ bản chụp slide. Xuất bản, review và SCORM vẫn dùng bản chụp này.
- Item giữ thêm `content.presentation = {id, title, rev}`. Trường này thuộc `SERVER_KEYS`, nên tự lưu của trình soạn không ghi đè được.
- Các thao tác:
  - Tách item thành bộ slide độc lập (`extract`).
  - Dùng một bộ slide có sẵn: thay slide của item, có xác nhận.
  - Cập nhật từ bộ gốc (`sync`).
  - Bỏ liên kết.

**Studio (`apps/web`)**

- Thư viện có thêm hai tab:
  - **Bộ slide** (`Slides.jsx`): danh sách và hộp "Tạo bộ slide".
  - **Brand kit & Theme** (`BrandKits.jsx`): tạo và sửa kit (màu, font, chân trang, logo, mặc định, xem trước), tạo và xóa theme riêng.
- `/slides/:id` (`Slides.jsx`, `SlideWorkspace.jsx`):
  - Bước dàn ý.
  - Màn chờ soạn, có tiến độ job.
  - Slide Workspace: dùng lại canvas `SlideKit` / `SlideTools` (sửa trực tiếp, Sửa bằng AI, ghi chú, trình chiếu), tự lưu theo `rev`.
  - Khung bên phải có 3 tab: **AI** (chat đề xuất), **Giao diện** (theme, brand kit) và **Xuất** (PDF, PPTX kèm cảnh báo).
- Trình soạn Slide trong khóa có nút **Bộ slide gốc** (`DeckLink.jsx`). Nút có chấm vàng khi bộ gốc có bản mới hơn bản trong item.
- `deckTheme.js` đưa theme đã tính vào canvas qua CSS variables và context (`SlideDeco`) cho logo và chân trang.

## 2. Acceptance criteria

| AC | Kết quả | Kiểm chứng |
|---|---|---|
| Tạo deck không cần khóa | Đạt | Trên trình duyệt, AI thật: yêu cầu "Quy trình onboarding nhân viên mới trong 30 ngày đầu" ra dàn ý 6 slide, duyệt, rồi soạn xong 6 slide có ghi chú. Test `test_create_from_prompt_outline_then_generate` |
| Đổi theme hoặc brand kit thì cả deck cập nhật | Đạt | Trong Slide Workspace: bỏ brand kit và chọn theme Cát thì cả 7 thumbnail đổi nền và font; gắn lại kit "Nhận diện 2026" thì cả bộ về màu nhấn xanh, font Hiện đại, có chân trang. Test `test_brand_kit_overrides_theme_color_and_font_and_adds_footer`, `test_theme_is_applied_at_render_time_not_stored_in_slides`, `test_autosave_rejects_stale_rev_and_theme_changes_whole_deck`, `test_brand_kit_overrides_theme_and_becomes_default`, `test_custom_theme_create_use_delete` |
| PDF giống canvas, sai khác dưới ngưỡng | Đạt | Mỗi trang PDF được so với ảnh `slide_png` cùng renderer, và với ảnh mẫu `tests/golden/slides` (8 bố cục): tỉ lệ điểm ảnh lệch quá 48 mức phải dưới 1%. Ảnh mẫu đã soát bằng mắt: dấu tiếng Việt, màu nhấn của brand kit, chân trang. Test `test_pdf_pages_match_golden_images` |
| PPTX mở được trong PowerPoint / Keynote, chữ sửa được ở layout chuẩn | Đạt một phần | Tệp xuất từ bộ slide trên: python-pptx mở lại được, khổ 16:9, 7 slide đều là chữ thật, có ghi chú, không slide nào thành ảnh. Test `test_pptx_maps_standard_layouts_to_editable_text` kiểm bullet, số thứ tự, ô bảng, ghi chú, góc xoay, font, chân trang, slide lạ thành ảnh; `test_export_pdf_and_pptx` kiểm tải qua API. **Chưa mở được bằng Keynote trong lần kiểm này**: từ terminal của phiên làm việc, Keynote và QuickLook không khởi động được (do sandbox), nên cần mở tay một lần để xác nhận |

**E2E trên trình duyệt** (Studio http://localhost:5194, vai Người soạn, AI thật):

1. Tạo brand kit "Nhận diện 2026".
2. Tạo bộ slide từ yêu cầu, rồi qua dàn ý, rồi soạn.
3. Ra lệnh chat "Thêm một slide về checklist ngày đầu tiên sau slide 3", Áp dụng. Bộ slide có 7 slide.
4. Đổi theme và brand kit.
5. Tải PDF (7 trang) và PPTX.
6. Ở Slide item "Quy trình gửi và duyệt đơn nghỉ phép":
   - Tách item thành bộ slide độc lập.
   - Đổi tiêu đề trong bộ gốc bằng chat. Item hiện chấm vàng.
   - Cập nhật từ bộ gốc: item nhận tiêu đề mới.

## 3. Kết quả kiểm thử

- `npm test`: **193 test pytest đều qua** (173 test cũ và 20 test mới trong `test_slides.py`). Nội dung test mới:
  - Hàm thuần:
    - Brand kit thay màu, font, logo và chân trang lúc vẽ.
    - `apply_ops`: giữ định dạng, mô tả thay đổi, bỏ qua thao tác sai số, không xóa slide cuối, bỏ qua trường rỗng.
    - `convert_layout`.
  - PPTX: kiểm theo từng bố cục, cùng các cảnh báo.
  - PDF: so với ảnh mẫu. Chạy `UPDATE_GOLDEN=1` để vẽ lại ảnh mẫu.
  - E2E mức API:
    - Reviewer bị chặn (403).
    - Tạo, dàn ý (409 khi `rev` cũ), soạn bằng job.
    - Tự lưu khi `rev` cũ; đổi theme.
    - Brand kit: mặc định, thay, sửa, bỏ. Theme riêng: tạo, dùng, xóa.
    - Chat: đề xuất, áp dụng, đề xuất cũ, bỏ qua, lệnh không hiểu.
    - Xuất PDF / PPTX và `check`.
    - Slide item: tách, tự lưu giữ liên kết, đồng bộ, dùng bộ khác, bỏ liên kết.
    - Xóa; kiểm đầu vào.
- **Lỗi tìm ra khi thử bằng AI thật, đã sửa:**
  - Lỗi: lệnh "đổi tiêu đề slide 1" làm mất ghi chú người trình bày của slide đó.
  - Nguyên nhân: schema bắt AI trả đủ trường, mà AI không được xem ghi chú, nên nó trả `notes: ""` và ghi đè.
  - Cách sửa: `update` bỏ qua trường rỗng.
  - Kiểm chứng: thêm test `test_apply_ops_update_ignores_blank_fields_from_ai`, thử lại với AI thật thì chỉ tiêu đề đổi.
  - Ghi chú của item demo bị ảnh hưởng đã được khôi phục.
- Lint và build:
  - `ruff check`: sạch.
  - Web: `eslint` sạch, trừ quy tắc prop-types mà cả repo không dùng.
  - Đều build được: `npm run build` và `build:scorm`.

## 4. Vấn đề còn tồn tại

- **PDF là ảnh**, không chọn hay tìm được chữ. Đổi lại, PDF giống hệt canvas.
- **Font trên máy chủ:** Lato, Figtree, Inter, Merriweather chưa cài, nên SVG và PDF dùng font thay thế (Arial, Georgia) và có thể hơi khác canvas trên web. Ngưỡng ảnh mẫu cũng phụ thuộc font của máy chạy test. Đổi máy thì có thể phải vẽ lại ảnh mẫu.
- **PPTX:**
  - Vị trí của định dạng tay (`st`: dời chữ, đổi cỡ) chỉ gần đúng.
  - Không có slide master hay layout của PowerPoint.
  - Không nhúng font: máy chưa cài font thì PowerPoint thay bằng font gần nhất.
  - Chưa xác nhận bằng Keynote trong lần kiểm này (xem AC).
- **Chat ở chế độ mock** (test, khi không có key AI) chỉ hiểu vài mẫu lệnh: thêm, xóa, chuyển slide, đổi bố cục, đổi tiêu đề, rút số slide. Có AI thật thì hiểu lệnh tự do.
- **AI không xóa được một trường qua lệnh `update`.** Trường rỗng bị bỏ qua để không mất nội dung AI không thấy, nên lệnh như "bỏ phụ đề slide 2" không có tác dụng; người soạn xóa tay.
- **Slide item không tự đồng bộ:** item giữ bản chụp, người soạn phải bấm cập nhật. Item đã liên kết dùng theme của khóa trong trình soạn khóa, không dùng theme của bộ slide.
- **Chưa có theme nền tối:** chữ luôn tối trên nền sáng.
- **Quyền:** chưa có quyền riêng theo bộ slide (Q8). Mọi author và admin thấy và sửa mọi bộ slide của công ty.
- **Chưa có Playwright.** E2E hiện là test mức API cộng thử tay trên trình duyệt.
- Chưa làm security (RLS, PII), theo yêu cầu.
