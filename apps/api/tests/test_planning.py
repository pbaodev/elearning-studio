"""Phase 3 - Course Generation: thời lượng / định dạng (hàm thuần), Plan workspace (câu hỏi lại, kế hoạch có mục tiêu và
đơn vị kiến thức, lệnh chat → đề xuất → áp dụng / bỏ / stale), duyệt kế hoạch → tạo item trích unit → báo cáo QA.
AI chạy chế độ mock (tất định)."""
import pytest
from helpers import drain_jobs

from app.modules.courses.plan_ai import minutes_of
from app.modules.courses.planning import (
    DEFAULT_MINUTES,
    MAX_MINUTES,
    MIN_MINUTES,
    build_outline,
    choose_formats,
    diff,
    fit_to_target,
    lesson_count,
    plan_items,
    total_minutes,
    within,
)

# ---------- ước lượng thời lượng và chọn định dạng ----------


def test_lesson_count_follows_target_and_knowledge():
    assert lesson_count(60, 0) == 5
    assert lesson_count(20, 0) == 2  # tối thiểu 2 bài
    assert lesson_count(600, 0) == 12  # tối đa 12 bài
    assert lesson_count(60, 3) == 2  # tài liệu ít kiến thức thì ít bài
    assert lesson_count(60, 40) == 5


@pytest.mark.parametrize(("kinds", "practice", "expected"), [
    (["concept", "fact"], "balanced", ["text", "exam"]),
    (["procedure"], "balanced", ["deck", "exam"]),
    (["concept", "procedure"], "balanced", ["text", "deck", "exam"]),
    (["rule", "warning"], "balanced", ["text", "scenario", "exam"]),
    (["concept"] * 4, "balanced", ["text", "video", "exam"]),
    (["concept"] * 4, "less", ["text", "exam"]),
    (["concept"], "more", ["text", "scenario", "exam"]),
    ([], "balanced", ["text", "exam"]),
])
def test_format_rules_by_knowledge_kind(kinds, practice, expected):
    assert choose_formats(kinds, practice) == expected


def test_formats_never_exceed_three_plus_quiz():
    f = choose_formats(["concept"] * 4 + ["procedure", "rule", "warning"], "more")
    assert len(f) == 4 and f[-1] == "exam"


def _sections(n: int, formats: list[str]) -> list[dict]:
    return [{"id": f"l{i}", "t": f"Bài {i}", "objectives": [], "unitIds": [], "plan": plan_items(f"Bài {i}", formats, [])} for i in range(n)]


@pytest.mark.parametrize("target", [30, 45, 60, 90, 120])
def test_fit_to_target_lands_within_twenty_percent(target):
    secs = fit_to_target(_sections(lesson_count(target, 0), ["text", "deck", "scenario", "exam"]), target)
    assert within(total_minutes(secs), target)
    assert all(MIN_MINUTES[i["type"]] <= i["minutes"] <= MAX_MINUTES[i["type"]] for s in secs for i in s["plan"])
    assert all(s["plan"][-1]["type"] == "exam" for s in secs)  # bỏ item phụ chứ không bỏ Quiz


def test_fit_drops_secondary_items_when_minimums_overflow():
    secs = fit_to_target(_sections(6, ["text", "deck", "video", "scenario", "exam"]), 30)
    assert total_minutes(secs) <= 36
    assert all([i["type"] for i in s["plan"]][-1] == "exam" and len(s["plan"]) >= 2 for s in secs)


def test_default_minutes_per_type():
    assert DEFAULT_MINUTES == {"text": 8, "deck": 6, "video": 5, "scenario": 6, "exam": 5}


def test_build_outline_flags_unassigned_units_and_ungrounded_objectives():
    units = {"u1": {"kind": "procedure"}, "u2": {"kind": "rule"}}
    out = build_outline([{"t": "Rollback", "unitIds": ["u1", "lạ"], "objectives": [{"text": "Thực hiện rollback", "bloom": "apply", "unitIds": ["u1"]}]},
                         {"t": "Không căn cứ", "objectives": ["Nhớ điều gì đó"]}], units, 60)
    a, b = out["sections"]
    assert a["unitIds"] == ["u1"] and a["objectives"][0]["bloom"] == "apply"
    assert [i["type"] for i in a["plan"]] == ["deck", "exam"]
    assert b["objectives"][0]["bloom"] == "understand"  # Bloom lạ / thiếu → understand
    assert out["unassigned"] == ["u2"]
    assert any("chưa thuộc bài nào" in w for w in out["warnings"])
    assert any("chưa có đơn vị kiến thức" in w for w in out["warnings"])


def test_build_outline_warns_when_sources_are_too_thin_for_target():
    units = {"u1": {"kind": "fact"}, "u2": {"kind": "rule"}}
    out = build_outline([{"t": "Nghỉ phép", "unitIds": ["u1", "u2"], "objectives": [{"text": "Nêu số ngày phép", "unitIds": ["u1"]}]}], units, 60)
    assert any("chỉ có 2 đơn vị kiến thức" in w for w in out["warnings"])
    ok = build_outline([{"t": "Nghỉ phép", "unitIds": ["u1", "u2"], "objectives": [{"text": "Nêu số ngày phép", "unitIds": ["u1"]}]}], units, 12)
    assert not any("đơn vị kiến thức (khoảng" in w for w in ok["warnings"])


def test_build_outline_keeps_quiz_last():
    out = build_outline([{"t": "A", "plan": [{"type": "exam", "title": "Q"}, {"type": "text", "title": "Đọc"}]}], {}, 13, fit=False)
    assert [i["type"] for i in out["sections"][0]["plan"]] == ["text", "exam"]


def test_diff_lists_readable_changes():
    old = build_outline([{"id": "a", "t": "Chuẩn bị"}, {"id": "b", "t": "Rollback"}], {}, 60)
    new_sections = [{**old["sections"][1], "t": "Rollback nhanh"}, {"id": "c", "t": "Thực hành"}]
    new = build_outline(new_sections, {}, 45)
    changes = diff(old, new, 60, 45)
    assert "Thời lượng mục tiêu: 60 → 45 phút" in changes
    assert "Bỏ bài \"Chuẩn bị\"" in changes
    assert "Đổi tên bài \"Rollback\" → \"Rollback nhanh\"" in changes
    assert any(c.startswith("Thêm bài \"Thực hành\"") for c in changes)
    assert diff(old, old, 60, 60) == []


@pytest.mark.parametrize(("answer", "minutes"), [("45 phút", 45), ("1 giờ", 60), ("1,5 giờ", 90), ("2 tiếng", 120), ("không rõ", None)])
def test_minutes_of_answer(answer, minutes):
    assert minutes_of(answer) == minutes


# ---------- Plan workspace qua API (AI mock) ----------

DOC = """# Vận hành dịch vụ

## 1. Khái niệm
Rollback là thao tác đưa hệ thống về phiên bản ổn định trước đó khi bản mới gây lỗi cho người dùng.
Quality gate là bộ kiểm tra tự động mà mọi bản build phải vượt qua trước khi được triển khai lên môi trường thật.

## 2. Quy trình triển khai
Bước một là chạy toàn bộ test tự động và quality gate trên nhánh chính trước khi tạo bản phát hành.
Bước hai là thực hiện triển khai theo từng nhóm máy và theo dõi chỉ số lỗi trong mười lăm phút đầu tiên.

## 3. Quy định khi có sự cố
Kỹ sư trực phải bắt đầu rollback trong vòng mười lăm phút khi tỉ lệ lỗi vượt ngưỡng đã thống nhất.
Lưu ý không được triển khai bản mới vào chiều thứ sáu nếu không có trưởng nhóm phê duyệt bằng văn bản.

## 4. Báo cáo
Sau mỗi sự cố, kỹ sư trực ghi lại diễn biến, nguyên nhân và hành động khắc phục vào sổ sự cố của nhóm.
Báo cáo sự cố được trưởng nhóm xem lại trong buổi họp tuần để rút kinh nghiệm cho các lần triển khai sau.
"""
state: dict = {}


def _plan(ctx) -> dict:
    return ctx.author("GET", f"/api/kits/{state['kit']}/plan").body


def test_brief_asks_back_what_is_missing(ctx):
    s = ctx.author.upload("/api/sources", "van-hanh.md", DOC, "text/markdown")
    assert s.status == 200
    drain_jobs()
    state["source"] = s.body["source"]["id"]
    kid = ctx.author("POST", "/api/kits", {"goal": "Khóa vận hành triển khai và rollback", "sourceIds": [state["source"]]}).body["id"]
    state["kit"] = kid
    drain_jobs()
    p = _plan(ctx)
    fields = {q["field"]: q for q in p["clarify"]["questions"]}
    # mục tiêu không có thời lượng, không nói ai học → hỏi lại thời lượng và đối tượng
    assert {"targetMinutes", "audience"} <= set(fields)
    assert "45 phút" in fields["targetMinutes"]["options"]
    assert p["clarify"]["done"] is False and p["targetMinutes"] == 60
    r = ctx.author("POST", f"/api/kits/{kid}/clarify", {"answers": {fields["targetMinutes"]["id"]: "45 phút", fields["audience"]["id"]: "Kỹ sư trực mới"}})
    assert r.status == 200
    assert r.body["targetMinutes"] == 45 and r.body["clarify"]["done"] is True
    assert ctx.author("GET", f"/api/kits/{kid}").body["audience"] == "Kỹ sư trực mới"


def test_known_duration_and_audience_are_not_asked_again(ctx):
    kid = ctx.author("POST", "/api/kits", {"goal": "Khóa FastAPI 30 phút cho lập trình viên mới", "targetMinutes": 30}).body["id"]
    drain_jobs()
    p = ctx.author("GET", f"/api/kits/{kid}/plan").body
    assert p["targetMinutes"] == 30 and p["clarify"]["questions"] == [] and p["clarify"]["done"] is True


def test_plan_has_objectives_grounded_in_units_and_fits_target(ctx):
    kid = state["kit"]
    assert ctx.author("POST", f"/api/kits/{kid}/outline").status == 200
    drain_jobs()
    p = _plan(ctx)
    secs = p["outline"]["sections"]
    unit_ids = {u["id"] for u in p["units"]}
    assert p["stage"] == "outline" and len(secs) >= 2 and unit_ids
    assert all(s["objectives"] and all(o["bloom"] for o in s["objectives"]) for s in secs)
    assert all(set(s["unitIds"]) <= unit_ids and s["unitIds"] for s in secs)
    assert all(s["plan"] and s["plan"][-1]["type"] == "exam" for s in secs)
    # mọi item có thời lượng, tổng trong ±20% của 45 phút
    assert p["targetMinutes"] == 45 and p["withinTarget"] is True
    assert abs(p["totalMinutes"] - 45) <= 9
    # quy trình → Slide, quy định → Tình huống theo loại kiến thức
    types = {i["type"] for s in secs for i in s["plan"]}
    assert "deck" in types and "scenario" in types
    assert p["outline"]["unassigned"] == []


def test_chat_shorten_creates_diff_then_apply(ctx):
    kid = state["kit"]
    before = _plan(ctx)
    r = ctx.author("POST", f"/api/kits/{kid}/plan/commands", {"text": "rút còn 30 phút"})
    assert r.status == 200
    m = r.body["message"]
    assert m["role"] == "assistant" and m["status"] == "proposed" and m["ops"] > 0
    assert "Thời lượng mục tiêu: 45 → 30 phút" in m["changes"]
    assert [x["role"] for x in r.body["messages"]][-2:] == ["user", "assistant"]
    # đề xuất chưa ghi vào kế hoạch
    assert _plan(ctx)["outline"] == before["outline"]
    p = ctx.author("POST", f"/api/kits/{kid}/plan/messages/{m['id']}/apply").body
    assert p["targetMinutes"] == 30 and p["withinTarget"] is True
    assert [x["status"] for x in p["messages"] if x["id"] == m["id"]] == ["applied"]
    # áp dụng lần hai bị từ chối
    assert ctx.author("POST", f"/api/kits/{kid}/plan/messages/{m['id']}/apply").status == 409


def test_chat_add_practice_lesson(ctx):
    kid = state["kit"]
    n = len(_plan(ctx)["outline"]["sections"])
    m = ctx.author("POST", f"/api/kits/{kid}/plan/commands", {"text": "thêm bài thực hành rollback"}).body["message"]
    assert any(c.startswith("Thêm bài") for c in m["changes"])
    p = ctx.author("POST", f"/api/kits/{kid}/plan/messages/{m['id']}/apply").body
    added = p["outline"]["sections"][-1]
    assert len(p["outline"]["sections"]) == n + 1
    assert [i["type"] for i in added["plan"]] == ["scenario", "exam"]


def test_stale_proposal_is_rejected_after_manual_edit(ctx):
    kid = state["kit"]
    m = ctx.author("POST", f"/api/kits/{kid}/plan/commands", {"text": "đổi tên bài 1 thành Nhập môn vận hành"}).body["message"]
    assert m["status"] == "proposed"
    p = _plan(ctx)
    secs = p["outline"]["sections"]
    edited = [{**secs[0], "summary": "Sửa tay trên canvas"}, *secs[1:]]
    assert ctx.author("PUT", f"/api/kits/{kid}/plan", {"sections": edited, "targetMinutes": p["targetMinutes"]}).status == 200
    r = ctx.author("POST", f"/api/kits/{kid}/plan/messages/{m['id']}/apply")
    assert r.status == 409 and r.body["error"]["code"] == "stale_proposal"
    p = _plan(ctx)
    assert p["outline"]["sections"][0]["summary"] == "Sửa tay trên canvas"
    assert [x["status"] for x in p["messages"] if x["id"] == m["id"]] == ["stale"]


def test_discard_and_unknown_command(ctx):
    kid = state["kit"]
    m = ctx.author("POST", f"/api/kits/{kid}/plan/commands", {"text": "xóa bài 2"}).body["message"]
    p = ctx.author("POST", f"/api/kits/{kid}/plan/messages/{m['id']}/discard").body
    assert [x["status"] for x in p["messages"] if x["id"] == m["id"]] == ["discarded"]
    u = ctx.author("POST", f"/api/kits/{kid}/plan/commands", {"text": "hát một bài"}).body["message"]
    assert u["status"] is None and "kế hoạch không đổi" in u["text"]


def test_manual_edit_keeps_minutes_and_warns(ctx):
    kid = state["kit"]
    p = _plan(ctx)
    secs = p["outline"]["sections"]
    longer = [{**secs[0], "plan": [{**i, "minutes": 25} for i in secs[0]["plan"]]}, *secs[1:]]
    r = ctx.author("PUT", f"/api/kits/{kid}/plan", {"sections": longer, "targetMinutes": p["targetMinutes"]})
    assert r.status == 200
    assert r.body["outline"]["sections"][0]["plan"][0]["minutes"] == 25  # sửa tay không bị co giãn
    assert r.body["withinTarget"] is False and any("lệch quá 20%" in w for w in r.body["outline"]["warnings"])
    assert ctx.author("PUT", f"/api/kits/{kid}/plan", {"sections": secs, "targetMinutes": p["targetMinutes"]}).status == 200
    assert ctx.author("PUT", f"/api/kits/{kid}/plan", {"sections": secs, "targetMinutes": 1}).status == 400


def test_approve_generates_items_citing_knowledge_units(ctx):
    """E2E mức API: prompt → kế hoạch → duyệt → tạo → mở item"""
    kid = state["kit"]
    plan = _plan(ctx)["outline"]["sections"]
    assert ctx.author("POST", f"/api/kits/{kid}/generate").status == 200
    drain_jobs()
    k = ctx.author("GET", f"/api/kits/{kid}").body
    assert [x["title"] for x in k["lessons"]] == [s["t"] for s in plan]
    for lesson, s in zip(k["lessons"], plan, strict=True):
        assert [i["type"] for i in lesson["items"]] == [i["type"] for i in s["plan"]]
        assert [o["text"] for o in lesson["objectives"]] == [o["text"] for o in s["objectives"]]
        assert lesson["unitIds"] == s["unitIds"]
    units = {u["id"] for u in _plan(ctx)["units"]}
    taught = [i for x in k["lessons"] for i in x["items"] if i["type"] != "exam"]
    assert taught
    for i in taught:
        a = ctx.author("GET", f"/api/artifacts/{i['id']}").body
        assert a["status"] == "draft"
        refs = a["knowledgeRefs"]
        # mọi item trích ít nhất một đơn vị kiến thức của tài liệu khóa
        assert refs and any(r.get("unitIds") for r in refs), a["title"]
        assert {u for r in refs for u in r.get("unitIds") or []} <= units
    quiz = next(i for x in k["lessons"] for i in x["items"] if i["type"] == "exam")
    q = ctx.author("GET", f"/api/artifacts/{quiz['id']}").body
    assert q["status"] == "draft" and q["role"] == "lesson_quiz"


def test_qa_report_lists_uncovered_objectives(ctx):
    kid = state["kit"]
    k = ctx.author("GET", f"/api/kits/{kid}").body
    first = k["lessons"][0]
    r = ctx.author("GET", f"/api/kits/{kid}/qa").body
    assert r["uncoveredObjectives"] == []
    assert all(o["covered"] for le in r["lessons"] for o in le["objectives"])
    objectives = [*first["objectives"], {"text": "Đánh giá rủi ro trước khi triển khai", "bloom": "evaluate", "unitIds": []}]
    assert ctx.author("PATCH", f"/api/lessons/{first['id']}", {"objectives": objectives}).status == 200
    r = ctx.author("GET", f"/api/kits/{kid}/qa").body
    assert r["uncoveredObjectives"] == [{"lesson": first["title"], "objective": "Đánh giá rủi ro trước khi triển khai"}]
    le = next(x for x in r["lessons"] if x["id"] == first["id"])
    assert any("chưa có item nào dạy" in x for x in le["issues"])
    assert r["count"] >= 1 and r["targetMinutes"] == 30


def test_plan_api_requires_editor(ctx):
    assert ctx.reviewer("GET", f"/api/kits/{state['kit']}/plan").status == 403
    assert ctx.reviewer("POST", f"/api/kits/{state['kit']}/plan/commands", {"text": "rút còn 20 phút"}).status == 403
