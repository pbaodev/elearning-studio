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


def _text(content: dict) -> float:
    blocks = content.get("blocks") or []
    words = sum(_words(block_text(b)) for b in blocks)
    checks = sum(1 for b in blocks if b.get("t") == "kc")
    return words / READING_WPM + checks * MINUTES_PER_QUESTION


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
    "text": _text,
    "deck": _slides,
    "video": _video,
    "exam": _exam,
    "scenario": lambda c: len(c.get("scenes") or []) * MINUTES_PER_SCENE,
    "guide": lambda c: len(c.get("steps") or []) * MINUTES_PER_GUIDE_STEP,
}


def estimate_minutes(item_type: str, content: dict | None) -> int:
    """Thời lượng ước lượng; người soạn đặt thời lượng riêng ở artifacts.duration_minutes"""
    fn = ESTIMATORS.get(item_type)
    raw = fn(content or {}) if fn else 0
    return max(MIN_MINUTES, math.ceil(raw - 1e-9))
