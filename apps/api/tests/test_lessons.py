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
    assert first["type"] == "qr" and first["lessonId"] == k["lessons"][0]["id"] and first["minutes"] > 0


def test_author_adds_renames_and_reorders_lessons(ctx):
    kid = state["kit"]
    r = ctx.author("POST", f"/api/kits/{kid}/lessons", {"title": "Bài mới", "summary": "Thêm tay"})
    assert r.status == 200
    lid = state["lesson"] = r.body["id"]
    k = _kit(ctx)
    assert k["lessons"][-1]["id"] == lid or k["lessons"][-1]["kind"] == "assessment"
    assert ctx.author("PATCH", f"/api/lessons/{lid}", {"title": "Bài đã đổi tên", "objectives": ["Giải thích được volume"]}).status == 200
    ids = [x["id"] for x in k["lessons"]]
    new_order = [lid, *[i for i in ids if i != lid]]
    assert ctx.author("POST", f"/api/kits/{kid}/lessons/order", {"ids": new_order}).status == 200
    after = _kit(ctx)
    assert [x["id"] for x in after["lessons"]] == new_order
    assert after["lessons"][0]["title"] == "Bài đã đổi tên" and after["lessons"][0]["objectives"] == ["Giải thích được volume"]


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
    assert [i["id"] for i in lesson["items"]] == [moved]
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


def test_course_release_pins_published_item_versions(ctx):
    kid = state["kit"]
    r = ctx.author("POST", f"/api/kits/{kid}/releases", {"note": "Phát hành lần 1"})
    assert r.status == 200 and r.body["created"] is True
    rel = r.body["release"]
    assert rel["note"] == "Phát hành lần 1" and rel["items"]
    k = _kit(ctx)
    published = {i["id"]: i["publishedVersion"] for x in k["lessons"] for i in x["items"] if i["publishedVersion"]}
    assert rel["items"] == published
    again = ctx.author("POST", f"/api/kits/{kid}/releases", {"note": "Không đổi gì"})
    assert again.body["created"] is False and again.body["release"]["version"] == rel["version"]
    assert [x["version"] for x in ctx.author("GET", f"/api/kits/{kid}/releases").body] == [rel["version"]]
    assert ctx.reviewer("POST", f"/api/kits/{kid}/releases", {}).status == 403


def test_duration_estimates_per_item_type():
    words = " ".join(["chữ"] * 400)
    assert estimate_minutes("qr", {"lessons": [{"kind": "lesson", "blocks": [{"t": "para", "p": words}]}]}) == 2
    assert estimate_minutes("deck", {"slides": [{"title": "a", "notes": " ".join(["x"] * 140)}] * 3}) == 3
    assert estimate_minutes("exam", {"quiz": {"pick": 10, "questions": []}}) == 10
    assert estimate_minutes("scenario", {"scenes": [{}, {}]}) == 3
    assert estimate_minutes("video", {"duration": 330}) == 6
    assert estimate_minutes("qr", {}) == 1  # tối thiểu một phút
