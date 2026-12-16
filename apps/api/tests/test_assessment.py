"""Phase 4 - Đánh giá + SCORM: Question Bank (đồng bộ khi lưu đề, dùng lại câu giữa hai đề, đề rút từ ngân hàng ra QTI),
manifest theo cây bài (một SCO / mỗi bài một SCO), quy tắc Q3 (Kiểm tra cuối bài chấm tại chỗ, không tính điểm khóa;
Đánh giá cuối khóa chỉ đi QTI), khóa tiến độ ổn định giữa các bản phát hành."""
import json
import xml.etree.ElementTree as ET

import pytest
from helpers import drain_jobs, kit_by, unzip
from sqlalchemy import select

from app.config import settings
from app.modules.lms_export.scorm import item_keys, offline_quiz, quiz_skip_reason
from app.shared import tables as t
from app.shared.db import many, unit_of_work

NS = {"cp": "http://www.imsproject.org/xsd/imscp_rootv1p1p2", "adlcp": "http://www.adlnet.org/xsd/adlcp_rootv1p2"}
ADLCP = "{http://www.adlnet.org/xsd/adlcp_rootv1p2}"
state: dict = {}


@pytest.fixture
def player(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "scorm.html").write_text('<!doctype html><script src="./course.js"></script>')
    (tmp_path / "assets" / "player.js").write_text("console.log(1)")
    monkeypatch.setattr(settings(), "SCORM_PLAYER_DIR", str(tmp_path))
    return tmp_path


def _course(files: dict) -> dict:
    return json.loads(files["course.js"].decode().removeprefix("window.COURSE = ").rstrip().rstrip(";"))


def check_manifest(files: dict) -> ET.Element:
    """Kiểm schema manifest SCORM 1.2 (cấu trúc IMS CP + ADL): gốc, metadata, organization mặc định, mỗi mục lá trỏ resource
    có thật, resource là SCO có href trong gói, mọi <file> khai báo đều có trong gói, mã mục không trùng"""
    root = ET.fromstring(files["imsmanifest.xml"])
    assert root.tag == f"{{{NS['cp']}}}manifest" and root.get("identifier")
    assert root.find("cp:metadata/cp:schema", NS).text == "ADL SCORM"
    assert root.find("cp:metadata/cp:schemaversion", NS).text == "1.2"
    orgs = root.find("cp:organizations", NS)
    org = next(o for o in orgs.findall("cp:organization", NS) if o.get("identifier") == orgs.get("default"))
    assert org.find("cp:title", NS).text
    items = org.findall(".//cp:item", NS)
    ids = [i.get("identifier") for i in items]
    assert items and len(set(ids)) == len(ids)
    res = {r.get("identifier"): r for r in root.findall("cp:resources/cp:resource", NS)}
    for i in items:
        assert i.find("cp:title", NS).text
        r = res[i.get("identifierref")]
        assert r.get(f"{ADLCP}scormtype") == "sco" and r.get("type") == "webcontent" and r.get("href") in files
    declared = [f.get("href") for r in res.values() for f in r.findall("cp:file", NS)]
    assert declared and all(h in files for h in declared)
    return org


# ---------- quy tắc thuần ----------

def test_final_assessment_never_goes_into_scorm():
    quiz = {"mode": "practice", "passScore": 70, "questions": [{"id": "q1", "type": "mc", "approved": True, "q": "?"}]}
    assert offline_quiz(quiz, "final_assessment") is None
    assert "QTI" in quiz_skip_reason(quiz, "final_assessment")
    lesson = offline_quiz(quiz, "lesson_quiz")
    assert lesson["mustPass"] is True and lesson["passScore"] == 70
    assert offline_quiz(quiz, "knowledge_check")["mustPass"] is False


def test_item_keys_are_short_stable_and_unique():
    ids = ["aaaaaaaa-1111", "aaaaaaaa-2222", "bbbbbbbb-3333"]
    keys = item_keys(ids)
    assert len(set(keys.values())) == 3 and keys["bbbbbbbb-3333"] == "bbbbbbbb"
    assert item_keys(list(reversed(ids)))["bbbbbbbb-3333"] == keys["bbbbbbbb-3333"]


# ---------- SCORM theo cây bài ----------

def test_single_sco_manifest_and_course_tree(ctx, player):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'Phản hồi')['id']}").body
    res = ctx.author("GET", f"/api/kits/{k['id']}/export/scorm")
    assert res.status == 200
    files = unzip(res.body)
    org = check_manifest(files)
    assert len(org.findall(".//cp:item", NS)) == 1
    # Quiz không tính vào điểm khóa: manifest không đặt điểm đạt
    assert b"masteryscore" not in files["imsmanifest.xml"]
    course = _course(files)
    assert course["sco"] == "single"
    assert all(x["key"] and len(x["key"]) >= 8 and x["minutes"] > 0 for x in course["items"])
    assert len({x["key"] for x in course["items"]}) == len(course["items"])
    # mục lục theo bài: item nào cũng thuộc một bài trong gói, đúng thứ tự bài của khóa
    lesson_ids = [x["id"] for x in course["lessons"]]
    assert lesson_ids == [x["id"] for x in k["lessons"] if x["id"] in lesson_ids]
    assert all(x["lessonId"] in lesson_ids for x in course["items"])


def test_lesson_sco_manifest_lists_each_lesson(ctx, player):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'Phản hồi')['id']}").body
    res = ctx.author("GET", f"/api/kits/{k['id']}/export/scorm?sco=lesson")
    assert res.status == 200 and "theo-bai" in res.raw.headers["content-disposition"]
    files = unzip(res.body)
    org = check_manifest(files)
    course = _course(files)
    items = org.findall(".//cp:item", NS)
    assert [i.get("parameters") for i in items] == [f"?lesson={x['id']}" for x in course["lessons"]]
    assert all(i.find("cp:title", NS).text.startswith("Bài ") for i, x in zip(items, course["lessons"], strict=True) if x["kind"] == "lesson")
    assert ctx.author("GET", f"/api/kits/{k['id']}/export/scorm?sco=khac").status == 400


def test_final_assessment_is_skipped_with_qti_reason(ctx, player):
    sec = kit_by(ctx.author, "An toàn")
    info = ctx.author("GET", f"/api/kits/{sec['id']}/export/scorm/info").body
    final = next(x for x in info["excluded"] if x["type"] == "exam")
    assert "QTI" in final["reason"]
    assert any(e["id"] == final["id"] for e in info["exams"])  # vẫn xuất được dạng QTI


def test_keys_survive_a_new_release_order(ctx, player):
    kid = kit_by(ctx.author, "Phản hồi")["id"]
    before = {x["id"]: x["key"] for x in _course(unzip(ctx.author("GET", f"/api/kits/{kid}/export/scorm").body))["items"]}
    k = ctx.author("GET", f"/api/kits/{kid}").body
    order = [x["id"] for x in k["lessons"] if x["kind"] == "lesson"]
    assert ctx.author("POST", f"/api/kits/{kid}/lessons/order", {"ids": order[::-1]}).status == 200
    after = {x["id"]: x["key"] for x in _course(unzip(ctx.author("GET", f"/api/kits/{kid}/export/scorm").body))["items"]}
    # tiến độ học dở lưu theo khóa: đổi thứ tự bài thì khóa của từng item không đổi
    assert after == before


# ---------- Question Bank ----------

def _bank(ctx, **q) -> list[dict]:
    qs = "&".join(f"{k}={v}" for k, v in q.items())
    r = ctx.author("GET", f"/api/exams/questions?{qs}")
    assert r.status == 200, r.body
    return r.body


def test_seeded_exams_are_in_the_bank(ctx):
    sec = kit_by(ctx.author, "An toàn")
    rows = _bank(ctx, kitId=sec["id"])
    assert rows and all(r["kitId"] == sec["id"] and r["usedIn"] for r in rows)
    exam = next(a for a in ctx.author("GET", f"/api/kits/{sec['id']}").body["lessons"][-1]["items"] if a["type"] == "exam")
    content = ctx.author("GET", f"/api/artifacts/{exam['id']}").body
    assert all(q.get("bankId") for q in content["quiz"]["questions"])
    assert ctx.reviewer("GET", "/api/exams/questions").status == 403


def test_saving_an_exam_syncs_without_duplicates(ctx):
    docker = kit_by(ctx.author, "Docker")
    r = ctx.author("POST", "/api/exams", {"from": "kit", "kitId": docker["id"], "matrix": [{"type": "mc", "level": 1, "count": 2}], "reserve": 1, "title": "Quiz A"})
    assert r.status == 200
    drain_jobs()
    a = ctx.author("GET", f"/api/artifacts/{r.body['id']}").body
    qs = a["quiz"]["questions"]
    assert len(qs) == 2 and all(q["bankId"] for q in qs)
    state["a"], state["kit"] = a["id"], docker["id"]
    # trình soạn tự lưu không có bankId (không nhận lại phản hồi máy chủ): vẫn không sinh dòng trùng
    no_ids = [{k: v for k, v in q.items() if k != "bankId"} | {"approved": True} for q in qs]
    for _ in range(2):
        assert ctx.author("PATCH", f"/api/artifacts/{a['id']}", {"content": {"quiz": {**a["quiz"], "questions": no_ids}}}).status == 200
    with unit_of_work():
        rows = many(select(t.questions).where(t.questions.c.originId == a["id"]))
    assert len(rows) == 2 and all(x["approved"] and x["status"] == "active" for x in rows)
    # xóa một câu khỏi đề gốc: dòng chuyển archived, không hiện trong ngân hàng
    assert ctx.author("PATCH", f"/api/artifacts/{a['id']}", {"content": {"quiz": {**a["quiz"], "questions": no_ids[:1]}}}).status == 200
    assert len([x for x in _bank(ctx, kitId=docker["id"]) if x["originId"] == a["id"]]) == 1


def test_question_reused_between_two_exams(ctx):
    a_id = state["a"]
    shared = next(x for x in _bank(ctx, kitId=state["kit"]) if x["originId"] == a_id)
    r = ctx.author("POST", "/api/exams", {"from": "kit", "kitId": state["kit"], "matrix": [{"type": "tf", "level": 1, "count": 1}], "reserve": 1, "title": "Quiz B"})
    drain_jobs()
    b_id = r.body["id"]
    imp = ctx.author("POST", f"/api/exams/{b_id}/questions/import", {"questionIds": [shared["id"], shared["id"]]})
    assert imp.status == 200 and imp.body["added"] == 1
    assert ctx.author("POST", f"/api/exams/{b_id}/questions/import", {"questionIds": [shared["id"]]}).body["added"] == 0
    b = ctx.author("GET", f"/api/artifacts/{b_id}").body
    assert sum(1 for q in b["quiz"]["questions"] if q["bankId"] == shared["id"]) == 1
    row = next(x for x in _bank(ctx, kitId=state["kit"]) if x["id"] == shared["id"])
    assert {u["id"] for u in row["usedIn"]} == {a_id, b_id}
    # sửa câu dùng chung ở đề B: tách thành câu riêng của B, đề A không đổi
    edited = [{**q, "q": "Câu đã sửa ở đề B"} if q["bankId"] == shared["id"] else q for q in b["quiz"]["questions"]]
    assert ctx.author("PATCH", f"/api/artifacts/{b_id}", {"content": {"quiz": {**b["quiz"], "questions": edited}}}).status == 200
    b2 = ctx.author("GET", f"/api/artifacts/{b_id}").body
    forked = next(q for q in b2["quiz"]["questions"] if q["q"] == "Câu đã sửa ở đề B")
    assert forked["bankId"] != shared["id"]
    a = ctx.author("GET", f"/api/artifacts/{a_id}").body
    assert any(q["bankId"] == shared["id"] and q["q"] == shared["q"] for q in a["quiz"]["questions"])
    assert ctx.author("POST", f"/api/exams/{b_id}/questions/import", {"questionIds": ["khong-co"]}).body["added"] == 0


def test_final_assessment_drawn_from_bank_exports_qti(ctx):
    kid = state["kit"]
    approved = [x for x in _bank(ctx, kitId=kid, approved="true", type="mc", level=1)]
    assert approved
    r = ctx.author("POST", "/api/exams", {"from": "kit", "kitId": kid, "matrix": [{"type": "mc", "level": 1, "count": 2}], "reserve": 1, "fromBank": True,
                                          "title": "Đánh giá cuối khóa Docker"})
    assert r.status == 200, r.body
    drain_jobs()
    e = ctx.author("GET", f"/api/artifacts/{r.body['id']}").body
    reused = [q for q in e["quiz"]["questions"] if q["bankId"] in {x["id"] for x in approved}]
    # câu đã duyệt trong ngân hàng được dùng lại, AI chỉ soạn phần còn thiếu của ô
    assert reused and all(q["approved"] for q in reused) and len(e["quiz"]["questions"]) == 2
    qs = [{**q, "approved": True} for q in e["quiz"]["questions"]]
    assert ctx.author("PATCH", f"/api/artifacts/{e['id']}", {"content": {"quiz": {**e["quiz"], "questions": qs}}}).status == 200
    assert ctx.author("POST", f"/api/artifacts/{e['id']}/publish", {}).status == 200
    res = ctx.author("GET", f"/api/kits/{kid}/export/exam/{e['id']}")
    assert res.status == 200
    files = unzip(res.body)
    assert '<selection select="2"' in files["test.xml"].decode()
    assert ctx.author("POST", "/api/exams", {"from": "kit", "kitId": kid, "levels": [1], "fromBank": True}).status == 400
