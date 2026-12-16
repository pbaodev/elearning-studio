# Phase 2: Document Understanding, báo cáo

Ngày 16/12/2026. Phạm vi lấy từ [GAP-ANALYSIS.md](GAP-ANALYSIS.md) §5 và §14 (Phase 2). Thiết kế chi tiết: [STUDIO.md](STUDIO.md) §5a.

## 1. Thay đổi

**Dữ liệu (migration `0007_documents`)**

- Bảng `sources` có thêm các cột:
  - `hash`: dùng để chặn tải trùng tệp.
  - `pages`.
  - `pipeline`: trạng thái và điểm khôi phục của từng bước.
  - `summary`, `keywords`, `outline`.
- Bảng mới:
  - `doc_pages`: kết quả đọc của từng trang.
  - `doc_nodes`: cây cấu trúc, mỗi nút có trang đầu và trang cuối.
- Bảng `source_chunks` có thêm các cột:
  - `section_path`.
  - `page_start`, `page_end`.
  - `tokens`, `has_table`.
  - `spans`: trang của từng phần trong đoạn.
  - `tsv`: cột sinh tự động từ `f_unaccent`, có chỉ mục GIN.
- Bảng mới:
  - `knowledge_units`: đơn vị kiến thức, gồm loại, tiêu đề, diễn giải, câu trích, trang, cụm trùng và trạng thái.
  - `knowledge_conflicts`: chỗ hai tài liệu nói khác nhau, kèm cách người soạn đã xử lý.

**Xử lý tài liệu (`app/adapters/parse.py`, `ocr.py`, `app/modules/sources/`)**

- Pipeline có 8 bước: ingest → parse/OCR → structure → chunk → index → enrich → extract → map.
  - Mỗi bước chạy thành một job `source.step` riêng.
  - parse, index, extract và map xử lý theo từng lô. Mỗi lô là một job, nên lô nào lỗi thì chỉ thử lại lô đó.
  - Thứ tự khác với §5 ở một điểm: index chạy ngay sau chunk. Nhờ vậy tài liệu dùng được sớm, còn enrich, extract và map chạy tiếp phía sau.
- Các định dạng đọc được:
  - PDF:
    - Tiêu đề nhận theo cỡ chữ, chữ đậm và số mục.
    - Bảng có kẻ ô.
    - Số trang ở chân trang bị bỏ.
  - PDF scan và ảnh PNG/JPG: OCR bằng Tesseract chạy tại chỗ, từng trang một.
  - DOCX: nhận kiểu Heading, bảng và ngắt trang.
  - PPTX: mỗi slide là một trang; đọc được bảng và ghi chú.
  - XLSX, TXT, MD.
- Đoạn văn hoặc bảng bị cắt ngang trang được nối lại.
  - Ví dụ: đoạn bắt đầu ở trang 1 và kết thúc ở trang 2 được ghi là "tr. 1–2".
- Chia đoạn theo mục:
  - Kích thước khoảng 450 token, tối đa 800 token.
  - Hai đoạn liền nhau lặp lại tối đa 80 token.
  - Bảng không bị cắt. Bảng quá lớn thì chia theo nhóm dòng, mỗi phần lặp lại dòng tiêu đề.
- Tìm kiếm lai:
  - Kết hợp tìm theo vector và tìm theo từ khóa bỏ dấu.
  - Hai kết quả được gộp bằng RRF.
  - Đã thay cách tìm cũ trong `gather` và `search_sources`.
- Bước tóm tắt:
  - Tóm tắt từng mục, rồi tóm tắt cả tài liệu và lấy từ khóa.
  - Kết quả được đưa vào prompt soạn chi tiết khóa và lập dàn ý.
- Đơn vị kiến thức:
  - Câu trích phải khớp nguyên văn với đoạn nguồn, sau khi chuẩn hóa NFC và khoảng trắng. Câu không khớp bị bỏ và được đếm.
  - Trang của đơn vị lấy theo đúng vị trí câu trích.
- Đối chiếu giữa các tài liệu:
  - Hai ý giống nhau được gom vào cùng một cụm.
  - Hai ý mâu thuẫn được lưu lại để người soạn chọn bên đúng. Bên bị loại có trạng thái `superseded`.
- Trích dẫn trong nội dung khóa (`srcRef`) ghi thêm `pageStart` và `pageEnd`.
- Giới hạn: tệp tối đa 50 MB, tài liệu tối đa 500 trang. Cả hai chỉnh được trong `.env`.
- Tải bản mới của tài liệu thì đơn vị kiến thức của bản cũ chuyển sang `archived`.
- Bỏ hai thư viện `pypdf` và `mammoth`. Thêm `pdfplumber`, `pypdfium2`, `python-docx`, `python-pptx`, `openpyxl`; tất cả đều dùng giấy phép MIT, BSD hoặc Apache. Không dùng PyMuPDF vì giấy phép AGPL.

**API**

- `GET /api/sources` trả thêm `steps` (trạng thái từng bước).
- `GET /api/sources/:id` trả các đoạn kèm trang và tóm tắt tài liệu.
- Endpoint mới:
  - `GET /api/sources/:id/structure`
  - `GET /api/sources/:id/units`
  - `POST /api/sources/:id/retry`
  - `GET /api/sources/conflicts`
  - `POST /api/sources/conflicts/:id/resolve`
- Tải lên tệp trùng nội dung trả lỗi 409.

**Giao diện (`apps/web/src/pages/Sources.jsx`, tab Thư viện → Tài liệu nguồn)**

- Mỗi tài liệu hiện chip trạng thái của từng bước, kèm tiến độ %, cảnh báo và lỗi.
- Nút **Thử lại** hiện khi có bước bị lỗi.
- Khung "chỗ các tài liệu nói khác nhau" cho người soạn chọn A đúng, B đúng, cả hai đúng, hoặc không phải mâu thuẫn.
- Màn chi tiết tài liệu có 4 tab: Tổng quan (tóm tắt, từ khóa, các mục), Cấu trúc, Đoạn (kèm trang, số token, nhãn bảng), Kiến thức.

## 2. Acceptance criteria

| AC | Kết quả | Kiểm bằng |
|---|---|---|
| PDF scan đọc được | Đạt (cần Tesseract trên máy chủ) | Trang không có lớp chữ được OCR, đoạn ghi đúng trang (`test_scanned_pdf_is_read_with_ocr`, OCR giả lập). Máy chưa có OCR: tài liệu báo lỗi rõ kèm hướng dẫn cài; cài xong bấm Thử lại thì chỉ đọc lại các trang scan (`test_scanned_pdf_without_ocr_…`) |
| Trích dẫn hiện đúng khoảng trang, kể cả ý qua nhiều trang | Đạt | Đoạn qua 2 trang ghi "tr. 1–2" (`test_chunk_pages_span_the_idea_across_pages`); trang của đơn vị kiến thức theo đúng câu trích (`test_quote_pages_come_from_the_exact_position`); trên tài liệu 300 trang, mọi đơn vị có "checklist item N" đều ghi đúng trang N |
| Tài liệu 300 trang xử lý xong không lỗi, thử lại được từng phần | Đạt | Cho trang 140 lỗi: 125 trang đầu đã lưu, bước parse báo lỗi. Bấm Thử lại thì đọc tiếp từ trang 126, không đọc lại 125 trang đầu; cả 8 bước xong, mọi trang 1–300 đều có trong đoạn (`test_300_page_document_…`) |
| Quote của unit khớp nguồn 100%, sai bị loại | Đạt | Eval: 4 câu chép đúng, 4 câu sai (diễn đạt lại, sai số, bịa, đoạn không tồn tại): precision 1.0, recall 1.0, loại đúng 4 câu (`test_extraction_eval_citation_precision`); qua API, mọi câu trích là chuỗi con của đoạn nguồn |

## 3. Kết quả kiểm thử

- `uv run pytest`: **126 passed**. Trong đó có 22 test mới ở `tests/test_documents.py`, dùng bộ tài liệu mẫu cố định trong `tests/doc_fixtures.py`; các tệp mẫu được tạo bằng code nên repo không chứa tệp nhị phân. Các test mới gồm:
  - Ảnh chụp cây cấu trúc của PDF, DOCX, PPTX, XLSX và MD.
  - Chunker:
    - Không cắt bảng.
    - Bảng lớn chia theo nhóm dòng, mỗi phần lặp lại dòng tiêu đề.
    - Overlap giữa các đoạn.
    - Không gộp hai mục vào một đoạn.
  - Tìm kiếm lai: tìm được mã lỗi `ERR4711`; gõ không dấu vẫn ra đoạn có dấu.
  - Đối chiếu: ý giống nhau ở hai tài liệu được gom cụm; mâu thuẫn 60 ngày / 30 ngày được ghi lại và xử lý được.
  - Tải bản mới làm đơn vị kiến thức cũ chuyển sang `archived`.
  - Tệp trùng bị từ chối.
  - Giới hạn số trang.
  - Đọc được các định dạng Office.
- `ruff check`: không có lỗi.
- `npm run build -w apps/web`: OK. ESLint chỉ còn các lỗi `react/prop-types` mà mọi trang khác trong repo cũng có.
- Chạy thật với OpenAI trên app dev: tải `runbook-demo.pdf` (3 trang) và `nghi-phep.docx`.
  - Cả 8 bước chạy xong.
  - Tóm tắt và từ khóa bằng tiếng Việt.
  - Trích được 6 và 3 đơn vị, không câu trích nào bị loại.
  - Màn Kiến thức hiện câu trích kèm trang (ví dụ "mục 2 Rollback policy · tr. 1–2").
  - Lúc đầu bước chunk lỗi vì DB dev đã chạy bản migration cũ, chưa có cột `spans`. Bổ sung cột rồi bấm Thử lại thì pipeline chạy tiếp từ bước chunk, không đọc lại tệp. Đây cũng là một lần kiểm tra thật cho nút Thử lại.

## 4. Vấn đề còn tồn tại

- **Máy dev chưa cài Tesseract**, nên OCR thật mới chỉ được kiểm bằng OCR giả lập. Cài bằng: `brew install tesseract tesseract-lang`. Chưa cài thì trang scan được đánh dấu và Thư viện báo rõ.
- Ở các trang PDF thường (có lớp chữ), tiêu đề được đoán theo cỡ chữ và chữ đậm.
  - PDF dàn trang lạ có thể nhận nhầm tiêu đề, ví dụ dàn 2 cột, chữ đầu trang/chân trang lặp lại, hoặc bảng không kẻ ô.
  - Bảng không kẻ ô được đọc như đoạn văn.
- DOCX chỉ có số trang khi Word đã lưu dấu ngắt trang hoặc tệp có ngắt trang cứng. Nếu không có, đoạn không ghi số trang, chỉ có tên mục.
- Số token đang được ước lượng bằng số ký tự chia 4, chưa dùng tokenizer của từng model.
- Bước đối chiếu chỉ so mỗi đơn vị với 5 đơn vị gần nghĩa nhất. Ngưỡng 0.95 / 0.80 chưa được hiệu chỉnh trên dữ liệu thật.
- Tài liệu demo được seed trước Phase 2 trên DB dev chưa chạy các bước tóm tắt, trích kiến thức và đối chiếu. Chạy `npm run reset` để seed lại; seed mới tự xếp các bước này.
- Che thông tin cá nhân (PII) được để sang Phase 6, đúng kế hoạch.
- Chưa có E2E Playwright cho màn Thư viện; mới kiểm tay trên Chrome.
