"""Ước lượng thời lượng học của một Learning Item từ nội dung (không lưu: luôn tính từ bản hiện tại).
Hằng số là giá trị khởi điểm (docs/GAP-ANALYSIS.md mục 6), chỉnh ở đây."""
import math

from app.modules.courses.knowledge import block_text

READING_WPM = 200  # đọc bài tiếng Việt
NARRATION_WPM = 140  # lời đọc slide / video
MINUTES_PER_QUESTION = 1
MINUTES_PER_SCENE = 1.5
MINUTES_PER_GUIDE_STEP = 1
MIN_MINUTES = 1


def _words(text: str) -> int:
    return len(text.split())


def _reading(content: dict) -> float:
    words = sum(_words(block_text(b)) for x in content.get("lessons") or [] if x.get("kind") == "lesson" for b in x.get("blocks") or [])
    quiz = len((content.get("quiz") or {}).get("questions") or []) and min(len(content["quiz"]["questions"]), (content["quiz"].get("pick") or 10))
    return words / READING_WPM + quiz * MINUTES_PER_QUESTION


def _slides(content: dict) -> float:
    # thời gian theo lời đọc (notes); chữ trên slide đọc cùng lúc nên không cộng thêm
    words = sum(_words(s.get("notes") or "") for s in content.get("slides") or [])
    return words / NARRATION_WPM


def _video(content: dict) -> float:
    if content.get("duration"):
        return float(content["duration"]) / 60
    return _slides(content)


def _exam(content: dict) -> float:
    quiz = content.get("quiz") or {}
    if quiz.get("matrix"):
        return sum(c.get("count") or 0 for c in quiz["matrix"]) * MINUTES_PER_QUESTION
    return (quiz.get("pick") or len(quiz.get("questions") or [])) * MINUTES_PER_QUESTION


ESTIMATORS = {
    "qr": _reading,
    "deck": _slides,
    "video": _video,
    "exam": _exam,
    "scenario": lambda c: len(c.get("scenes") or []) * MINUTES_PER_SCENE,
    "guide": lambda c: len(c.get("steps") or []) * MINUTES_PER_GUIDE_STEP,
}


def estimate_minutes(item_type: str, content: dict | None) -> int:
    fn = ESTIMATORS.get(item_type)
    raw = fn(content or {}) if fn else 0
    return max(MIN_MINUTES, math.ceil(raw - 1e-9))
