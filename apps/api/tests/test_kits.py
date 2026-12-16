from helpers import drain_jobs

DOC = """# Quy trình triển khai

## 1. Chuẩn bị
Trước khi triển khai phải chạy toàn bộ test tự động và quality gate. Không bỏ qua bước này.

## 2. Rollback
Nếu lỗi sau triển khai, rollback trong vòng 15 phút bằng lệnh deploy rollback. Ghi lại sự cố vào sổ.
"""
state: dict[str, str] = {}


def test_upload_and_process_source(ctx):
    r = ctx.author.upload("/api/sources", "trien-khai.md", DOC, "text/markdown")
    assert r.status == 200
    state["source"] = r.body["source"]["id"]
    drain_jobs()
    s = ctx.author("GET", f"/api/sources/{state['source']}").body
    assert s["status"] == "ready"
    assert "mục 2 Rollback" in [c["section"] for c in s["chunks"]]


def test_rejects_unsupported_files(ctx):
    assert ctx.author.upload("/api/sources", "virus.exe", "MZ", "application/octet-stream").status == 400


def test_reviewers_cannot_use_authoring_api(ctx):
    assert ctx.reviewer("GET", "/api/kits").status == 403
    assert ctx.reviewer("POST", "/api/kits", {"goal": "Tạo khóa CI/CD"}).status == 403


def _lesson_items(k: dict, i: int) -> list[dict]:
    return k["lessons"][i]["items"]


def _taught(k: dict, i: int) -> list[dict]:
    """item dạy (bỏ Quiz cuối bài do kế hoạch tự thêm)"""
    return [x for x in _lesson_items(k, i) if x["type"] != "exam"]


def test_details_outline_then_lessons_with_cited_reading(ctx):
    c = ctx.author("POST", "/api/kits", {"goal": "Tạo khóa CI/CD cho dev mới: quy trình triển khai và rollback", "sourceIds": [state["source"]]})
    assert c.status == 200
    kid = state["kit"] = c.body["id"]
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    assert k["stage"] == "details" and k["lessons"] == []
    assert ctx.author("POST", f"/api/kits/{kid}/outline").status == 200
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    assert k["stage"] == "outline"
    sections = k["outline"]["sections"]
    # một bài cho mỗi nhóm đơn vị kiến thức (tài liệu có 2 mục), mỗi bài có mục tiêu gắn với unit làm căn cứ
    assert len(sections) == 2 and all(x["objectives"] and x["unitIds"] for x in sections)
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 200
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 409
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    # mỗi mục kế hoạch thành một bài học: Bài đọc do AI viết từ tài liệu nguồn, Quiz luyện tập cuối bài
    assert [x["title"] for x in k["lessons"]] == [x["t"] for x in sections]
    assert all(x["kind"] == "lesson" and [i["type"] for i in x["items"]] == ["text", "exam"] for x in k["lessons"])
    assert all(i["status"] == "draft" and i["minutes"] > 0 and i["role"] == "instruction" and i["required"] for x in range(len(k["lessons"])) for i in _taught(k, x))
    assert k["minutes"] == sum(x["minutes"] for x in k["lessons"])
    r = ctx.author("GET", f"/api/artifacts/{_lesson_items(k, 0)[0]['id']}").body
    # Bài đọc chứa khối nội dung trực tiếp, không còn danh sách bài con bên trong item
    assert "lessons" not in r and "quiz" not in r and r["blocks"]
    assert any(str(b.get("src", "")).startswith("trien-khai.md · ") for b in r["blocks"])
    # knowledge refs ghi lại đoạn nguồn đã dùng để sinh item
    assert r["knowledgeRefs"] and all(x["sourceId"] == state["source"] for x in r["knowledgeRefs"])
    assert "master" not in k


def test_outline_formats_create_peer_items(ctx):
    c = ctx.author("POST", "/api/kits", {"goal": "Khóa rollback nhanh cho kỹ sư trực", "sourceIds": [state["source"]]})
    kid = c.body["id"]
    drain_jobs()
    ctx.author("POST", f"/api/kits/{kid}/outline")
    drain_jobs()
    sections = ctx.author("GET", f"/api/kits/{kid}").body["outline"]["sections"]
    plan = [{"type": "deck", "title": "Slide rollback", "minutes": 6}, {"type": "text", "title": "Đọc kỹ", "minutes": 8}]
    sections = [{**sections[0], "plan": plan}, *sections[1:]]
    assert ctx.author("PATCH", f"/api/kits/{kid}", {"outline": {"sections": sections}}).status == 200
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 200
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    # bài không bắt buộc có Bài đọc đứng đầu: thứ tự item theo kế hoạch tác giả sửa
    assert [i["type"] for i in _lesson_items(k, 0)] == ["deck", "text"]
    assert [i["title"] for i in _lesson_items(k, 0)] == ["Slide rollback", "Đọc kỹ"]
    assert all(i["status"] == "draft" for i in _lesson_items(k, 0))


def test_items_in_a_lesson_are_peers_grounded_in_sources(ctx):
    kid = state["kit"]
    k = ctx.author("GET", f"/api/kits/{kid}").body
    lid = k["lessons"][0]["id"]
    deck = ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "deck", "title": "Chuẩn bị trong 5 phút", "summary": "Tóm tắt bằng slide", "ai": True})
    assert deck.status == 200
    drain_jobs()
    items = _taught(ctx.author("GET", f"/api/kits/{kid}").body, 0)
    assert [i["type"] for i in items] == ["text", "deck"]
    d = ctx.author("GET", f"/api/artifacts/{deck.body['id']}").body
    assert d["slides"] and d["lessonId"] == lid and d["summary"] == "Tóm tắt bằng slide"
    assert any(str(s.get("src", "")).startswith("trien-khai.md") for s in d["slides"])
    blank = ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "scenario", "title": "Tình huống trống", "summary": ""})
    assert blank.status == 200
    assert ctx.author("GET", f"/api/artifacts/{blank.body['id']}").body["status"] == "draft"
    # Quiz không sinh qua item AI thường mà qua Tạo Quiz
    assert ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "exam", "title": "Kiểm tra nhanh", "summary": "", "ai": True}).status == 400


def test_content_schema_rejects_legacy_lessons(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    item = _lesson_items(k, 0)[0]
    r = ctx.author("PATCH", f"/api/artifacts/{item['id']}", {"content": {"lessons": [{"id": "l1", "kind": "lesson", "blocks": []}]}})
    assert r.status == 400
    assert ctx.author("PATCH", f"/api/artifacts/{item['id']}", {"content": {"blocks": "x"}}).status == 400
    assert ctx.author("PATCH", f"/api/artifacts/{item['id']}", {"content": {"slides": []}}).status == 400


def test_lock_warnings_point_to_exact_blocks(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    r = ctx.author("GET", f"/api/artifacts/{_lesson_items(k, 1)[0]['id']}").body
    blocks = r["blocks"] + [{"id": "b-gap-test", "t": "gap", "p": "Chưa có quy định về <b>thời gian</b> chờ duyệt"}, {"id": "b-nosrc-test", "t": "para", "p": "Tự viết", "nosrc": True}]
    assert ctx.author("PATCH", f"/api/artifacts/{r['id']}", {"content": {"blocks": blocks}}).status == 200
    chk = ctx.author("GET", f"/api/artifacts/{r['id']}/check").body
    assert {"kind": "gap", "block": "b-gap-test", "index": len(blocks) - 1, "text": "Chưa có quy định về thời gian chờ duyệt"} in chk["spots"]
    assert {"kind": "nosrc", "block": "b-nosrc-test", "index": len(blocks), "text": "Tự viết"} in chk["spots"]
    assert any("thiếu căn cứ" in w for w in chk["warnings"])


def test_ai_adds_a_block_from_sources(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    item = _lesson_items(k, 0)[0]
    r = ctx.author("POST", f"/api/artifacts/{item['id']}/ai-block", {"instruction": "các bước rollback và thời hạn"})
    assert r.status == 200 and r.body.get("id") and r.body.get("t")
    assert ctx.reviewer("POST", f"/api/artifacts/{item['id']}/ai-block", {"instruction": "x x x"}).status == 403
    deck = _taught(k, 0)[1]
    assert ctx.author("POST", f"/api/artifacts/{deck['id']}/ai-block", {"instruction": "thêm khối"}).status == 400


def test_autosave_and_publish_version(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    item = _lesson_items(k, 0)[0]
    a = ctx.author("GET", f"/api/artifacts/{item['id']}").body
    blocks = [{**a["blocks"][0]}, *a["blocks"][1:]]
    assert ctx.author("PATCH", f"/api/artifacts/{item['id']}", {"title": "Chuẩn bị triển khai", "summary": "Hiểu các bước trước khi triển khai",
                                                                "content": {"blocks": blocks}}).status == 200
    pub = ctx.author("POST", f"/api/artifacts/{item['id']}/publish", {"note": "Bản đầu"})
    assert pub.status == 200 and pub.body["publishedVersion"] == 1
    v = ctx.author("GET", f"/api/artifacts/{item['id']}/versions").body
    assert v[0]["version"] == 1 and v[0]["note"] == "Bản đầu"


def test_cannot_read_missing_kit(ctx):
    assert ctx.author("GET", "/api/kits/khong-ton-tai").status == 404


def test_empty_outline_fails_the_job_instead_of_looping(ctx, monkeypatch):
    from app.modules.courses import plan_ai
    monkeypatch.setattr(plan_ai, "draft_plan", lambda *_: [])
    kid = ctx.author("POST", "/api/kits", {"goal": "Tạo khóa FastAPI cơ bản cho người mới"}).body["id"]
    drain_jobs()
    job = ctx.author("POST", f"/api/kits/{kid}/outline").body["jobId"]
    drain_jobs()
    j = ctx.author("GET", f"/api/jobs/{job}").body
    assert j["status"] == "failed" and "dàn ý" in j["error"]
    assert ctx.author("GET", f"/api/kits/{kid}").body["stage"] != "outline"


def test_prompt_only_course_without_sources_is_drafted_and_flagged_for_review(ctx):
    kid = ctx.author("POST", "/api/kits", {"goal": "Tạo khóa FastAPI cơ bản cho người mới"}).body["id"]
    drain_jobs()
    ctx.author("POST", f"/api/kits/{kid}/outline")
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    assert k["stage"] == "outline" and k["outline"]["sections"]
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 200
    drain_jobs()
    item = _lesson_items(ctx.author("GET", f"/api/kits/{kid}").body, 0)[0]
    a = ctx.author("GET", f"/api/artifacts/{item['id']}").body
    content = [b for b in a["blocks"] if b["t"] in ("para", "heading", "list", "flash", "process", "table", "code")]
    # không có đoạn nguồn để trích: mọi khối nội dung bị đánh dấu chưa có nguồn, khi xuất bản có cảnh báo cho chuyên gia rà
    assert content and all(b.get("nosrc") for b in content)
    chk = ctx.author("GET", f"/api/artifacts/{a['id']}/check").body
    assert chk["warnings"] and not chk["blocking"]
