"""Course → Lesson → Learning Item: bài học, sắp xếp, chuyển item giữa bài, phiên bản cả khóa, thời lượng."""
from helpers import drain_jobs, kit_by

from app.modules.courses.duration import estimate_minutes

state: dict[str, str] = {}


def _kit(ctx) -> dict:  # noqa: ANN001
    return ctx.author("GET", f"/api/kits/{state['kit']}").body


def test_seeded_course_is_organised_into_lessons(ctx):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'Docker')['id']}").body
    state["kit"] = k["id"]
    kinds = [x["kind"] for x in k["lessons"]]
    assert len(k["lessons"]) >= 3 and kinds.count("assessment") <= 1
    assert [x["ord"] for x in k["lessons"]] == sorted(x["ord"] for x in k["lessons"])
    first = k["lessons"][0]["items"][0]
    assert first["type"] == "text" and first["lessonId"] == k["lessons"][0]["id"] and first["minutes"] > 0
    assert first["role"] == "instruction" and first["required"] is True
    a = ctx.author("GET", f"/api/artifacts/{first['id']}").body
    assert a["blocks"] and "lessons" not in a and "quiz" not in a
    # bài kiểm tra của Tài liệu nhanh cũ đã thành Lesson Quiz riêng, cùng cấp với Bài đọc
    quizzes = [i for x in k["lessons"] for i in x["items"] if i["type"] == "exam"]
    assert quizzes and all(i["role"] == "lesson_quiz" for i in quizzes)
    assert all(i["type"] != "qr" for x in k["lessons"] for i in x["items"])


def test_seeded_final_exam_is_final_assessment(ctx):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'An toàn thông tin')['id']}").body
    last = k["lessons"][-1]
    assert last["kind"] == "assessment" and [i["role"] for i in last["items"]] == ["final_assessment"]


def test_author_adds_renames_and_reorders_lessons(ctx):
    kid = state["kit"]
    r = ctx.author("POST", f"/api/kits/{kid}/lessons", {"title": "Bài mới", "summary": "Thêm tay"})
    assert r.status == 200
    lid = state["lesson"] = r.body["id"]
    k = _kit(ctx)
    assert k["lessons"][-1]["id"] == lid or k["lessons"][-1]["kind"] == "assessment"
    assert ctx.author("PATCH", f"/api/lessons/{lid}", {"title": "Bài đã đổi tên", "objectives": [{"text": "Giải thích được volume"}]}).status == 200
    ids = [x["id"] for x in k["lessons"]]
    new_order = [lid, *[i for i in ids if i != lid]]
    assert ctx.author("POST", f"/api/kits/{kid}/lessons/order", {"ids": new_order}).status == 200
    after = _kit(ctx)
    assert [x["id"] for x in after["lessons"]] == new_order
    assert after["lessons"][0]["title"] == "Bài đã đổi tên"
    objs = after["lessons"][0]["objectives"]
    assert [o["text"] for o in objs] == ["Giải thích được volume"] and objs[0]["id"]
    state["objective"] = objs[0]["id"]


def test_item_metadata_roles_and_objective_refs(ctx):
    lid = state["lesson"]
    r = ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "guide", "title": "Thực hành gắn volume", "summary": "Tự làm theo các bước", "role": "practice"})
    assert r.status == 200
    aid = state["guide"] = r.body["id"]
    a = ctx.author("GET", f"/api/artifacts/{aid}").body
    assert a["role"] == "practice" and a["summary"] == "Tự làm theo các bước" and a["steps"] == []
    ok = ctx.author("PATCH", f"/api/artifacts/{aid}", {"required": False, "objectiveIds": [state["objective"]], "durationMinutes": 7})
    assert ok.status == 200
    a = ctx.author("GET", f"/api/artifacts/{aid}").body
    assert a["required"] is False and a["objectiveIds"] == [state["objective"]] and a["minutes"] == 7 and a["durationMinutes"] == 7
    # mục tiêu của bài khác, role không hợp loại item: bị từ chối
    assert ctx.author("PATCH", f"/api/artifacts/{aid}", {"objectiveIds": ["o-khong-co"]}).status == 400
    assert ctx.author("PATCH", f"/api/artifacts/{aid}", {"role": "lesson_quiz"}).status == 400
    assert ctx.author("PATCH", f"/api/artifacts/{aid}", {"role": "final_assessment"}).status == 400
    assert ctx.author("POST", f"/api/lessons/{lid}/items", {"type": "text", "title": "Đọc thêm", "summary": "", "role": "knowledge_check"}).status == 400
    # xóa mục tiêu khỏi bài thì item thôi tham chiếu
    assert ctx.author("PATCH", f"/api/lessons/{lid}", {"objectives": []}).status == 200
    assert ctx.author("GET", f"/api/artifacts/{aid}").body["objectiveIds"] == []


def test_quiz_roles_follow_the_lesson(ctx):
    kid, lid = state["kit"], state["lesson"]
    r = ctx.author("POST", f"/api/kits/{kid}/exams", {"matrix": [{"type": "mc", "level": 1, "count": 2}], "lessonId": lid, "role": "knowledge_check"})
    assert r.status == 200
    drain_jobs()
    qid = r.body["id"]
    assert ctx.author("GET", f"/api/artifacts/{qid}").body["role"] == "knowledge_check"
    assert ctx.author("PATCH", f"/api/artifacts/{qid}", {"role": "lesson_quiz"}).status == 200
    assert ctx.author("PATCH", f"/api/artifacts/{qid}", {"role": "instruction"}).status == 400
    # Quiz chuyển vào bài Đánh giá cuối khóa thành final_assessment, chuyển ra lại thành lesson_quiz
    final = ctx.author("POST", f"/api/kits/{kid}/exams", {"matrix": [{"type": "mc", "level": 1, "count": 2}]})
    drain_jobs()
    last = _kit(ctx)["lessons"][-1]
    assert last["kind"] == "assessment"
    assert ctx.author("POST", f"/api/lessons/{last['id']}/items/order", {"ids": [qid, final.body["id"]]}).status == 200
    assert ctx.author("GET", f"/api/artifacts/{qid}").body["role"] == "final_assessment"
    assert ctx.author("POST", f"/api/lessons/{lid}/items/order", {"ids": [qid]}).status == 200
    assert ctx.author("GET", f"/api/artifacts/{qid}").body["role"] == "lesson_quiz"
    # bài Đánh giá cuối khóa chỉ chứa Quiz
    assert ctx.author("POST", f"/api/lessons/{last['id']}/items/order", {"ids": [state["guide"]]}).status == 400


def test_reorder_rejects_ids_outside_the_course(ctx):
    kid = state["kit"]
    other = kit_by(ctx.author, "An toàn thông tin")["id"]
    foreign = ctx.author("GET", f"/api/kits/{other}").body["lessons"][0]["id"]
    assert ctx.author("POST", f"/api/kits/{kid}/lessons/order", {"ids": [foreign]}).status == 400


def test_items_move_between_lessons_in_given_order(ctx):
    k = _kit(ctx)
    target = state["lesson"]
    src = next(x for x in k["lessons"] if x["id"] != target and len(x["items"]) >= 1)
    moved = src["items"][0]["id"]
    assert ctx.author("POST", f"/api/lessons/{target}/items/order", {"ids": [moved]}).status == 200
    after = _kit(ctx)
    lesson = next(x for x in after["lessons"] if x["id"] == target)
    # item chuyển sang đứng đầu, item sẵn có của bài giữ thứ tự phía sau; mục tiêu của bài cũ không đi theo
    assert [i["id"] for i in lesson["items"]][0] == moved and len(lesson["items"]) == 3
    assert ctx.author("GET", f"/api/artifacts/{moved}").body["objectiveIds"] == []
    assert moved not in [i["id"] for x in after["lessons"] if x["id"] != target for i in x["items"]]


def test_deleting_a_lesson_deletes_its_items(ctx):
    lid = state["lesson"]
    items = next(x for x in _kit(ctx)["lessons"] if x["id"] == lid)["items"]
    assert ctx.author("DELETE", f"/api/lessons/{lid}").status == 200
    assert lid not in [x["id"] for x in _kit(ctx)["lessons"]]
    assert all(ctx.author("GET", f"/api/artifacts/{i['id']}").status == 404 for i in items)


def test_exam_goes_into_the_final_assessment_lesson(ctx):
    kid = state["kit"]
    r = ctx.author("POST", f"/api/kits/{kid}/exams", {"matrix": [{"type": "mc", "level": 1, "count": 2}]})
    assert r.status == 200
    drain_jobs()
    k = _kit(ctx)
    last = k["lessons"][-1]
    assert last["kind"] == "assessment" and r.body["id"] in [i["id"] for i in last["items"]]
    assert sum(1 for x in k["lessons"] if x["kind"] == "assessment") == 1


def test_course_release_snapshots_structure_and_detects_moves(ctx):
    kid = state["kit"]
    r = ctx.author("POST", f"/api/kits/{kid}/releases", {"note": "Phát hành lần 1"})
    assert r.status == 200 and r.body["created"] is True
    rel = r.body["release"]
    assert rel["note"] == "Phát hành lần 1" and rel["items"] > 0
    k = _kit(ctx)
    snap = rel["snapshot"]["lessons"]
    assert [x["id"] for x in snap] == [x["id"] for x in k["lessons"]]
    published = {i["id"]: i["publishedVersion"] for x in k["lessons"] for i in x["items"] if i["publishedVersion"]}
    assert {i["id"]: i["version"] for x in snap for i in x["items"]} == published
    assert all({"type", "role", "required", "title"} <= set(i) for x in snap for i in x["items"])
    again = ctx.author("POST", f"/api/kits/{kid}/releases", {"note": "Không đổi gì"})
    assert again.body["created"] is False and again.body["release"]["version"] == rel["version"]
    assert ctx.reviewer("POST", f"/api/kits/{kid}/releases", {}).status == 403

    # đổi thứ tự item trong một bài và chuyển một item sang bài khác: lần phát hành sau phải ghi nhận
    many = next(x for x in snap if x["kind"] == "lesson" and len(x["items"]) >= 2)
    flipped = [i["id"] for i in many["items"]][::-1]
    assert ctx.author("POST", f"/api/lessons/{many['id']}/items/order", {"ids": flipped}).status == 200
    src = next(x for x in snap if x["kind"] == "lesson" and x["id"] != many["id"] and any(i["type"] != "exam" for i in x["items"]))
    moving = next(i for i in src["items"] if i["type"] != "exam")
    dest = next(x for x in k["lessons"] if x["kind"] == "lesson" and x["id"] not in (many["id"], src["id"]))
    assert ctx.author("POST", f"/api/lessons/{dest['id']}/items/order", {"ids": [moving["id"]]}).status == 200
    lessons = [x["id"] for x in _kit(ctx)["lessons"] if x["kind"] == "lesson"]
    assert ctx.author("POST", f"/api/kits/{kid}/lessons/order", {"ids": lessons[::-1]}).status == 200
    r2 = ctx.author("POST", f"/api/kits/{kid}/releases", {"note": "Sắp xếp lại"})
    assert r2.body["created"] is True
    kinds = {(c["kind"], c.get("itemId") or c.get("lessonId")) for c in r2.body["release"]["changes"]}
    assert ("item_moved", moving["id"]) in kinds
    assert any(k_ == "item_reordered" and i in flipped for k_, i in kinds)
    assert any(k_ == "lesson_moved" for k_, _ in kinds)
    assert [x["version"] for x in ctx.author("GET", f"/api/kits/{kid}/releases").body] == [rel["version"] + 1, rel["version"]]
    # release cũ vẫn giữ cấu trúc cũ
    old = ctx.author("GET", f"/api/kits/{kid}/releases").body[-1]["snapshot"]["lessons"]
    assert next(x for x in old if x["id"] == src["id"])["items"][0]["id"] in [i["id"] for i in src["items"]]


def test_duration_estimates_per_item_type():
    words = " ".join(["chữ"] * 400)
    assert estimate_minutes("text", {"blocks": [{"t": "para", "p": words}]}) == 2
    assert estimate_minutes("text", {"blocks": [{"t": "para", "p": words}, {"t": "kc"}, {"t": "kc"}]}) == 4
    assert estimate_minutes("deck", {"slides": [{"title": "a", "notes": " ".join(["x"] * 140)}] * 3}) == 3
    assert estimate_minutes("exam", {"quiz": {"pick": 10, "questions": []}}) == 10
    assert estimate_minutes("scenario", {"scenes": [{}, {}]}) == 3
    assert estimate_minutes("video", {"duration": 330}) == 6
    assert estimate_minutes("text", {}) == 1  # tối thiểu một phút


def test_first_release_of_untouched_seed_keeps_published_versions(ctx):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'Phản hồi')['id']}").body
    before = {i["id"]: i["publishedVersion"] for x in k["lessons"] for i in x["items"] if i["publishedVersion"]}
    rel = ctx.author("POST", f"/api/kits/{k['id']}/releases", {"note": "Lần đầu"}).body["release"]
    after = {i["id"]: i["version"] for x in rel["snapshot"]["lessons"] for i in x["items"]}
    assert all(after[i] == v for i, v in before.items())
