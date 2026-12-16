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
    assert len(sections) > 3
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 200
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 409
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    # mỗi mục dàn ý thành một bài học, mỗi bài một Bài đọc do AI viết từ tài liệu nguồn
    assert [x["title"] for x in k["lessons"]] == [x["t"] for x in sections]
    assert all(x["kind"] == "lesson" and [i["type"] for i in x["items"]] == ["qr"] for x in k["lessons"])
    assert all(i["status"] == "draft" and i["minutes"] > 0 for x in k["lessons"] for i in x["items"])
    assert k["minutes"] == sum(x["minutes"] for x in k["lessons"])
    r = ctx.author("GET", f"/api/artifacts/{_lesson_items(k, 0)[0]['id']}").body
    assert len(r["lessons"]) == 1 and r["lessons"][0]["title"] == sections[0]["t"]
    assert any(str(b.get("src", "")).startswith("trien-khai.md · ") for b in r["lessons"][0]["blocks"])
    assert "quiz" not in r
    assert "master" not in k


def test_items_in_a_lesson_are_built_from_its_reading(ctx):
    kid = state["kit"]
    k = ctx.author("GET", f"/api/kits/{kid}").body
    lid = k["lessons"][0]["id"]
    deck = ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "deck", "title": "Chuẩn bị trong 5 phút", "summary": "Slide", "ai": True})
    assert deck.status == 200
    drain_jobs()
    items = _lesson_items(ctx.author("GET", f"/api/kits/{kid}").body, 0)
    assert [i["type"] for i in items] == ["qr", "deck"]
    d = ctx.author("GET", f"/api/artifacts/{deck.body['id']}").body
    assert d["slides"] and d["lessonId"] == lid
    # slide soạn từ Bài đọc của bài nên vẫn trích đúng tài liệu nguồn gốc
    assert any(str(s.get("src", "")).startswith("trien-khai.md") for s in d["slides"])
    blank = ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "scenario", "title": "Tình huống trống", "summary": ""})
    assert blank.status == 200
    assert ctx.author("GET", f"/api/artifacts/{blank.body['id']}").body["status"] == "draft"


def test_lock_warnings_point_to_exact_blocks(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    r = ctx.author("GET", f"/api/artifacts/{_lesson_items(k, 1)[0]['id']}").body
    lesson = r["lessons"][0]
    lesson["blocks"] += [{"id": "b-gap-test", "t": "gap", "p": "Chưa có quy định về <b>thời gian</b> chờ duyệt"}, {"id": "b-nosrc-test", "t": "para", "p": "Tự viết", "nosrc": True}]
    ctx.author("PATCH", f"/api/artifacts/{r['id']}", {"content": {"lessons": r["lessons"]}})
    chk = ctx.author("GET", f"/api/artifacts/{r['id']}/check").body
    assert {"kind": "gap", "lesson": lesson["id"], "lessonTitle": lesson["title"], "block": "b-gap-test", "text": "Chưa có quy định về thời gian chờ duyệt"} in chk["spots"]
    assert {"kind": "nosrc", "lesson": lesson["id"], "lessonTitle": lesson["title"], "block": "b-nosrc-test", "text": "Tự viết"} in chk["spots"]
    assert any("thiếu căn cứ" in w for w in chk["warnings"])


def test_ai_adds_a_lesson_block_set_from_sources(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    qr = _lesson_items(k, 0)[0]
    r = ctx.author("POST", f"/api/artifacts/{qr['id']}/lessons/generate", {"title": "Rollback khi có sự cố", "instruction": "các bước và thời hạn"})
    assert r.status == 200
    assert r.body["lesson"]["kind"] == "lesson" and r.body["lesson"]["title"] == "Rollback khi có sự cố"
    assert len(r.body["lesson"]["blocks"]) > 1
    assert ctx.reviewer("POST", f"/api/artifacts/{qr['id']}/lessons/generate", {"title": "x x"}).status == 403


def test_autosave_and_publish_version(ctx):
    k = ctx.author("GET", f"/api/kits/{state['kit']}").body
    qr = _lesson_items(k, 0)[0]
    a = ctx.author("GET", f"/api/artifacts/{qr['id']}").body
    lessons = a["lessons"]
    lessons[0]["title"] = "Bài đã sửa tay"
    assert ctx.author("PATCH", f"/api/artifacts/{qr['id']}", {"title": "Chuẩn bị triển khai", "content": {"lessons": lessons}}).status == 200
    pub = ctx.author("POST", f"/api/artifacts/{qr['id']}/publish", {"note": "Bản đầu"})
    assert pub.status == 200 and pub.body["publishedVersion"] == 1
    v = ctx.author("GET", f"/api/artifacts/{qr['id']}/versions").body
    assert v[0]["version"] == 1 and v[0]["note"] == "Bản đầu"


def test_cannot_read_missing_kit(ctx):
    assert ctx.author("GET", "/api/kits/khong-ton-tai").status == 404
