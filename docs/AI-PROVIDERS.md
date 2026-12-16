# Cấu hình nhà cung cấp AI

Mọi lần gọi AI đi qua `apps/api/app/adapters/ai.py` (AI Gateway: hạn mức, ghi token, mock). Gateway gọi `ai_provider.py`, nơi duy nhất biết đang nói chuyện với máy chủ nào. Đổi nhà cung cấp chỉ cần sửa `.env` rồi khởi động lại API và Worker, không sửa code.

## Bốn loại

| `AI_PROVIDER` | Dùng khi | Bắt buộc |
|---|---|---|
| `openai` | api.openai.com | `AI_API_KEY` (hoặc `OPENAI_API_KEY`) |
| `openai_compatible` | LLM của công ty hoặc máy chủ nói giao thức OpenAI: vLLM, Ollama, LiteLLM, TGI, LM Studio, OpenRouter… | `AI_BASE_URL`; `AI_API_KEY` nếu máy chủ có xác thực |
| `azure` | Azure OpenAI | `AI_BASE_URL` (endpoint), `AI_API_KEY`, `AI_API_VERSION`. `AI_MODEL` là tên deployment |
| `mock` | Test, chạy không có key | — |

## Các tùy chọn

| Biến | Giá trị | Mặc định |
|---|---|---|
| `AI_API_STYLE` | `responses` (OpenAI Responses API) · `chat` (Chat Completions, hầu hết máy chủ tương thích chỉ có loại này) | `openai` → `responses`; còn lại → `chat` |
| `AI_STRUCTURED_OUTPUT` | `json_schema`: máy chủ ép đúng schema · `json_object`: máy chủ chỉ ép ra JSON, schema nằm trong lời dặn · `prompt`: không ép gì, đọc JSON trong chữ trả về | `json_schema` |
| `AI_REASONING_EFFORT` | `none` (không gửi tham số) · `low` · `medium` · `high` | `openai` → `low`; còn lại → `none` |
| `AI_TIMEOUT_SECONDS` | số giây | `120` |
| `AI_MODEL`, `AI_MODEL_STRONG` | model việc thường / việc soạn dài | |
| `AI_EMBED_MODEL` | model vector. Để trống thì dùng vector băm tại chỗ (tìm theo từ chung, kém hơn tìm theo nghĩa) | |
| `AI_IMAGE_MODEL` | Để trống thì dùng ảnh thay thế | |
| `AI_TTS_MODEL`, `AI_TTS_VOICE` | Để trống thì video không có giọng đọc | |

Mọi chế độ đều kiểm kết quả bằng pydantic. Model trả sai schema thì API báo `ai_failed`, Worker thử lại job.

## Ví dụ

LLM công ty qua vLLM, không có model ảnh và giọng đọc:

```bash
AI_PROVIDER=openai_compatible
AI_BASE_URL=http://llm.congty.local:8000/v1
AI_API_KEY=            # để trống nếu máy chủ không xác thực
AI_MODEL=qwen3-32b
AI_MODEL_STRONG=qwen3-32b
AI_EMBED_MODEL=bge-m3  # 1024 chiều, tự thêm số 0 cho đủ 1536
AI_IMAGE_MODEL=
AI_TTS_MODEL=
```

Ollama trên máy (model nhỏ thường không giữ được JSON Schema dài):

```bash
AI_PROVIDER=openai_compatible
AI_BASE_URL=http://localhost:11434/v1
AI_STRUCTURED_OUTPUT=json_object
AI_MODEL=qwen3:14b
AI_MODEL_STRONG=qwen3:14b
AI_EMBED_MODEL=nomic-embed-text
```

## Giới hạn cần biết

- **Vector:** cột `source_chunks.embedding` cố định 1536 chiều. Model trả ít chiều hơn thì được thêm số 0 (không đổi độ tương đồng cosine); nhiều chiều hơn thì báo lỗi. **Đổi model vector phải xử lý lại tài liệu nguồn**, vì vector của hai model khác nhau không so được với nhau.
- **Schema dài:** các schema soạn bài (`QrDraft`, `DeckDraft`) có nhiều trường. Model nhỏ hay bỏ sót trường; khi đó dùng `json_object` hoặc model lớn hơn cho `AI_MODEL_STRONG`.
- **Một nhà cung cấp cho mọi việc:** chat, vector, ảnh và giọng đọc dùng chung `AI_BASE_URL`. Nếu cần tách (ví dụ chat qua LLM công ty, vector qua OpenAI), thêm cấu hình riêng cho từng việc trong `ai_provider.config_from`.

## Kiểm nhanh khi đổi nhà cung cấp

```bash
cd apps/api && uv run pytest -q tests/test_ai_provider.py   # không gọi mạng
```

Sau đó tạo thử một khóa từ màn Trang chủ. Nếu lỗi `ai_failed`, đổi `AI_STRUCTURED_OUTPUT` theo thứ tự `json_schema` → `json_object` → `prompt`.
