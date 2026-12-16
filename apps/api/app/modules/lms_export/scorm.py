"""Xuất khóa học thành gói SCORM 1.2 để đưa lên LMS của công ty (Moodle, SAP SuccessFactors, Cornerstone…).
Gói dựng từ một ảnh chụp cấu trúc khóa (releases.snapshot_of hoặc một Course Release): bài theo đúng thứ tự, item trong bài
theo đúng thứ tự, nội dung đúng phiên bản đã ghim. Gói gồm trình học chạy độc lập (dựng từ giao diện học của web), dữ liệu, ảnh, video.
Quiz luyện tập vào gói và chấm tại chỗ; Quiz thi chính thức và Đánh giá cuối khóa không vào gói (đáp án sẽ nằm phía trình
duyệt), xuất riêng dạng QTI (GAP Q3). Kiểm tra cuối bài cần đạt điểm để xong bài nhưng không tính vào điểm khóa: gói chỉ báo
trạng thái hoàn thành, không báo điểm.

Hai kiểu gói (GAP Q2):
- single (mặc định): một SCO; trình học hiện mục lục theo bài, tiến độ học dở ghi trong cmi.suspend_data theo khóa ổn định
  của item (`key`), nên gói của bản phát hành mới vẫn tiếp tục đúng chỗ.
- lesson: mỗi bài một mục trong manifest (LMS hiện mục lục theo bài và theo dõi từng bài), cùng trỏ một trình học với
  tham số ?lesson=<id>; mỗi bài có suspend_data riêng."""
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select

from app.adapters.preset_images import PRESET_IMAGES, preset_jpeg
from app.config import settings
from app.modules.courses.duration import estimate_minutes
from app.modules.courses.items import FINAL_ASSESSMENT, LESSON_QUIZ, QUIZ
from app.modules.courses.releases import snapshot_of
from app.modules.courses.service import get_kit, theme_of
from app.modules.courses.view import learner_view, published_content
from app.modules.media.images import EXT, load_image
from app.shared import tables as t
from app.shared.db import one
from app.shared.errors import AppError, bad_request
from app.shared.http import js_time
from app.shared.storage import get_file
from app.shared.text import slugify
from app.shared.zipfiles import zip_files

AUTO = {"mc", "mr", "tf", "fill", "match", "order", "cat"}
IMG_REF = re.compile(r"^/api/images/([\w-]+)$")
VIDEO_REF = re.compile(r"^/api/media/([\w-]+)/(video-\d+\.(?:mp4|vtt))$")


def _xml(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


ScoMode = Literal["single", "lesson"]
KEY_LEN = 8


def offline_quiz(quiz: dict | None, role: str | None) -> dict | None:
    """Quiz luyện tập chấm tại chỗ: chỉ giữ câu chấm tự động được; đề thi chính thức và Đánh giá cuối khóa không vào gói.
    mustPass: Kiểm tra cuối bài cần đạt điểm để xong bài; Kiểm tra nhanh chỉ cần làm. Không Quiz nào tính vào điểm khóa"""
    if not quiz or quiz.get("mode") != "practice" or role == FINAL_ASSESSMENT:
        return None
    keys = ("id", "type", "q", "choices", "answer", "pairs", "items", "groups")
    qs = [{k: q[k] for k in keys if q.get(k) is not None} for q in quiz.get("questions") or [] if q.get("approved") and q.get("type") in AUTO]
    return {"passScore": quiz.get("passScore") or 80, "mustPass": role == LESSON_QUIZ, "questions": qs} if qs else None


def quiz_skip_reason(quiz: dict, role: str | None = None) -> str:
    """Vì sao Quiz không vào gói: nói đúng nguyên nhân để người soạn biết cần làm gì"""
    if role == FINAL_ASSESSMENT:
        return "Đánh giá cuối khóa chỉ làm trên LMS này để giữ bảo mật đề (xuất riêng dạng QTI, rút câu theo ma trận)"
    if quiz.get("mode") != "practice":
        return "Quiz thi chính thức chỉ làm trên LMS này để giữ bảo mật đề và giám sát (xuất riêng dạng QTI)"
    if not any(q.get("approved") for q in quiz.get("questions") or []):
        return "Chưa duyệt câu hỏi nào. Duyệt câu trong trình soạn rồi xuất bản lại"
    return "Các câu đã duyệt đều là tự luận hoặc bài code, cần người hoặc máy chủ chấm"


def _rewrite(x: object, fn) -> object:  # noqa: ANN001 - duyệt cây nội dung, thay chuỗi
    if isinstance(x, str):
        return fn(x)
    if isinstance(x, list):
        return [_rewrite(v, fn) for v in x]
    if isinstance(x, dict):
        return {k: _rewrite(v, fn) for k, v in x.items()}
    return x


def _collect_presets(x: object, out: set[str]) -> None:
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("img", "bgImg") and isinstance(v, str) and v in PRESET_IMAGES:
                out.add(v)
            _collect_presets(v, out)
    elif isinstance(x, list):
        for v in x:
            _collect_presets(v, out)


def _player() -> dict[str, bytes]:
    d = settings().scorm_player_dir
    files = {("index.html" if p.relative_to(d).as_posix() == "scorm.html" else p.relative_to(d).as_posix()): p.read_bytes() for p in d.rglob("*") if p.is_file()} if d.is_dir() else {}
    if "index.html" not in files:
        raise AppError(503, "player_missing", "Chưa build trình học cho gói SCORM. Chạy: npm run build:scorm -w apps/web")
    return files


@dataclass(frozen=True)
class ScormPackage:
    name: str
    zip: bytes
    items: int
    skipped: list[dict]
    versions: dict[str, int]


def _org_items(k: dict, lessons: list[dict], mode: ScoMode) -> str:
    if mode == "single":
        return f"""      <item identifier="item-1" identifierref="res-1" isvisible="true">
        <title>{_xml(k['title'])}</title>
      </item>"""
    return "\n".join(f"""      <item identifier="lesson-{i + 1}" identifierref="res-1" isvisible="true" parameters="?lesson={_xml(le['id'])}">
        <title>{_xml(le['title'] if le['kind'] == 'assessment' else f"Bài {i + 1}: {le['title']}")}</title>
      </item>""" for i, le in enumerate(lessons))


def _manifest(k: dict, files: list[str], lessons: list[dict], mode: ScoMode) -> str:
    refs = "\n".join(f'      <file href="{_xml(f)}"/>' for f in sorted(files))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="lms-{k['id']}" version="1" xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2" xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd">
  <metadata><schema>ADL SCORM</schema><schemaversion>1.2</schemaversion></metadata>
  <organizations default="org-1">
    <organization identifier="org-1">
      <title>{_xml(k['title'])}</title>
{_org_items(k, lessons, mode)}
    </organization>
  </organizations>
  <resources>
    <resource identifier="res-1" type="webcontent" adlcp:scormtype="sco" href="index.html">
{refs}
    </resource>
  </resources>
</manifest>
"""


def _localize(raw: dict, aid: str, media: dict[str, bytes], own_images: set[str], presets: set[str]) -> dict:
    """Ảnh, video của item trỏ tới tệp trong gói"""
    vids: set[str] = set()

    def to_local(s: str) -> str:
        img = IMG_REF.match(s)
        if img:
            own_images.add(img.group(1))
            return f"media/img-{img.group(1)}"
        vid = VIDEO_REF.match(s)
        if vid and vid.group(1) == aid:
            vids.add(vid.group(2))
            return f"media/{aid}-{vid.group(2)}"
        return s

    mapped = _rewrite(raw, to_local)
    for f in vids:
        media[f"media/{aid}-{f}"] = get_file(f"videos/{aid}/{f}")
    _collect_presets(mapped, presets)
    return mapped  # type: ignore[return-value]


def item_keys(ids: list[str]) -> dict[str, str]:
    """Khóa ngắn, ổn định giữa các bản phát hành để lưu tiến độ trong 4096 ký tự suspend_data"""
    out: dict[str, str] = {}
    for i in ids:
        n = KEY_LEN
        while i[:n] in out.values() and n < len(i):
            n += 4
        out[i] = i[:n]
    return out


def build_scorm(org_id: str, kit_id: str, snapshot: dict | None = None, mode: ScoMode = "single") -> ScormPackage:
    """snapshot: cấu trúc khóa đã ghim (Course Release, hoặc lần gửi sang LMS); không có thì chụp cấu trúc hiện tại với bản xuất bản mới nhất"""
    k = get_kit(org_id, kit_id)
    player = _player()
    snap = snapshot or snapshot_of(k["id"])
    media: dict[str, bytes] = {}
    presets: set[str] = set()
    own_images: set[str] = set()
    items: list[dict] = []
    lessons: list[dict] = []
    skipped: list[dict] = []
    used: dict[str, int] = {}
    for lesson in snap["lessons"]:
        for it in lesson["items"]:
            a = one(select(t.artifacts).where(t.artifacts.c.id == it["id"], t.artifacts.c.orgId == org_id))
            if not a:
                continue
            pub = published_content(a, it["version"])
            content = pub["content"]
            quiz = offline_quiz(content.get("quiz"), it["role"]) if a["type"] == QUIZ else None
            if a["type"] == QUIZ and not quiz:
                skipped.append({"title": pub["title"], "reason": quiz_skip_reason(content.get("quiz") or {}, it["role"])})
                continue
            used[a["id"]] = pub["version"]
            if not any(x["id"] == lesson["id"] for x in lessons):
                lessons.append({"id": lesson["id"], "kind": lesson["kind"], "title": lesson["title"]})
            raw = {"id": a["id"], "type": a["type"], "img": a["img"], "kitId": k["id"], "kitTitle": k["title"], "title": pub["title"], "summary": pub["summary"],
                   "version": pub["version"], "lessonId": lesson["id"], "role": it["role"], "required": it["required"], "draft": False, "offline": True,
                   "minutes": a["durationMinutes"] or estimate_minutes(a["type"], content),
                   **learner_view(content), "offlineQuiz": quiz, "progress": {"done": [], "percent": 0}}
            items.append(_localize(raw, a["id"], media, own_images, presets))
    if not items:
        raise bad_request("Khóa chưa có Learning Item nào được xuất bản để đưa vào gói")
    keys = item_keys([x["id"] for x in items])
    items = [{**x, "key": keys[x["id"]]} for x in items]
    if k["img"] in PRESET_IMAGES:
        presets.add(k["img"])
    # ảnh của công ty: giữ đuôi tệp theo định dạng thật
    own_ext: dict[str, str] = {}
    for iid in own_images:
        f = load_image(org_id, iid)
        if f:
            own_ext[iid] = EXT.get(f[0], "png")
            media[f"media/img-{iid}.{own_ext[iid]}"] = f[1]
    preset_files: dict[str, str] = {}
    for key in presets:
        jpg = preset_jpeg(key)
        if jpg:
            media[f"media/preset-{key}.jpg"] = jpg
            preset_files[key] = f"media/preset-{key}.jpg"

    def fix_own(s: str) -> str:
        m = re.match(r"^media/img-([\w-]+)$", s)
        return (f"media/img-{m.group(1)}.{own_ext[m.group(1)]}" if m.group(1) in own_ext else "") if m else s

    course = {"version": 1, "exportedAt": js_time(datetime.now(UTC)), "course": {"id": k["id"], "title": k["title"], "desc": k["goal"], "img": k["img"], "theme": theme_of(k)},
              "lessons": lessons, "items": _rewrite(items, fix_own), "presets": preset_files, "skipped": skipped, "sco": mode}
    files: dict[str, bytes | str] = {**player, **media, "course.js": f"window.COURSE = {json.dumps(course, ensure_ascii=False).replace('<', '\\u003c')};\n"}
    files["imsmanifest.xml"] = _manifest(k, list(files), lessons, mode)
    suffix = "-theo-bai" if mode == "lesson" else ""
    return ScormPackage(f"{slugify(k['title'], 'khoa-hoc')}-scorm12{suffix}.zip", zip_files(files), len(items), skipped, used)
