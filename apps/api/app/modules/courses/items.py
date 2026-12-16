"""Learning Item: một đơn vị nội dung hoặc hoạt động học trong một Lesson (Course → Lesson → Learning Item).

Định dạng (type) và mục đích sư phạm (role) là hai trục khác nhau: một Slide có thể để truyền đạt kiến thức hay để tham khảo,
một Quiz có thể là kiểm tra nhanh, bài kiểm tra của bài hay đánh giá cuối khóa. Mỗi type có schema nội dung riêng,
không type nào chứa Lesson bên trong.
"""
from app.shared.errors import bad_request

# ---------- định dạng và schema nội dung ----------
TEXT, DECK, VIDEO, SCENARIO, EXERCISE, QUIZ = "text", "deck", "video", "scenario", "guide", "exam"
ITEM_TYPES = (TEXT, DECK, VIDEO, SCENARIO, EXERCISE, QUIZ)
TYPE_NAMES = {TEXT: "Bài đọc", DECK: "Slide", VIDEO: "Video", SCENARIO: "Tình huống", EXERCISE: "Thực hành", QUIZ: "Quiz"}

# khóa nội dung hợp lệ của từng type; khóa đầu tiên là phần chính (bắt buộc)
CONTENT_KEYS: dict[str, tuple[str, ...]] = {
    TEXT: ("blocks",),
    DECK: ("slides",),
    VIDEO: ("slides", "chapters", "transcript", "checkpoints", "duration", "voice", "ai", "render"),
    SCENARIO: ("scenes", "character", "learner", "intro", "experience", "frame"),
    EXERCISE: ("steps", "source"),
    QUIZ: ("quiz",),
}
SERVER_KEYS = ("plan", "render", "presentation")  # do server quản lý, trình duyệt không ghi đè (presentation: bộ slide gốc của Slide item)


def check_content(item_type: str, content: dict) -> dict:
    """Nội dung đúng schema của type: không có khóa lạ (ví dụ `lessons` trong Bài đọc), phần chính đúng kiểu"""
    allowed = set(CONTENT_KEYS[item_type]) | set(SERVER_KEYS)
    extra = sorted(set(content) - allowed)
    if extra:
        raise bad_request(f"Nội dung {TYPE_NAMES[item_type]} không có trường: {', '.join(extra)}", "bad_content")
    main = CONTENT_KEYS[item_type][0]
    value = content.get(main)
    ok = isinstance(value, dict) if main == "quiz" else isinstance(value, list)
    if value is not None and not ok:
        raise bad_request(f"Trường {main} của {TYPE_NAMES[item_type]} sai kiểu", "bad_content")
    return content


# ---------- mục đích sư phạm ----------
INSTRUCTION, PRACTICE, REFERENCE = "instruction", "practice", "reference"
KNOWLEDGE_CHECK, LESSON_QUIZ, FINAL_ASSESSMENT = "knowledge_check", "lesson_quiz", "final_assessment"
ITEM_ROLES = (INSTRUCTION, PRACTICE, REFERENCE, KNOWLEDGE_CHECK, LESSON_QUIZ, FINAL_ASSESSMENT)
ROLE_NAMES = {INSTRUCTION: "Truyền đạt kiến thức", PRACTICE: "Thực hành", REFERENCE: "Tham khảo",
              KNOWLEDGE_CHECK: "Kiểm tra nhanh", LESSON_QUIZ: "Kiểm tra cuối bài", FINAL_ASSESSMENT: "Đánh giá cuối khóa"}
ASSESSMENT_ROLES = (KNOWLEDGE_CHECK, LESSON_QUIZ, FINAL_ASSESSMENT)
# Kiểm tra nhanh không tính điểm; Kiểm tra cuối bài chấm trong gói SCORM (phải đạt, không báo điểm); Đánh giá cuối khóa chỉ đi qua QTI (Q3)
ROLES_BY_TYPE: dict[str, tuple[str, ...]] = {
    TEXT: (INSTRUCTION, PRACTICE, REFERENCE),
    DECK: (INSTRUCTION, REFERENCE),
    VIDEO: (INSTRUCTION, REFERENCE),
    SCENARIO: (PRACTICE, INSTRUCTION),
    EXERCISE: (PRACTICE, INSTRUCTION, REFERENCE),
    QUIZ: ASSESSMENT_ROLES,
}
ASSESSMENT_KIND = "assessment"


def default_role(item_type: str, lesson_kind: str | None) -> str | None:
    """Quiz ở bài Đánh giá cuối khóa là đánh giá cuối khóa, ở bài thường là kiểm tra cuối bài; đề trong Kho đề (không thuộc bài) không có role"""
    if lesson_kind is None:
        return None
    if item_type == QUIZ:
        return FINAL_ASSESSMENT if lesson_kind == ASSESSMENT_KIND else LESSON_QUIZ
    return ROLES_BY_TYPE[item_type][0]


def check_placement(item_type: str, role: str | None, lesson_kind: str) -> None:
    """Bài Đánh giá cuối khóa chỉ chứa Quiz đánh giá cuối khóa; đánh giá cuối khóa chỉ nằm ở bài đó"""
    if role is not None and role not in ROLES_BY_TYPE[item_type]:
        raise bad_request(f"{TYPE_NAMES[item_type]} không dùng với mục đích {ROLE_NAMES.get(role, role)}", "bad_role")
    if lesson_kind == ASSESSMENT_KIND and role != FINAL_ASSESSMENT:
        raise bad_request("Bài Đánh giá cuối khóa chỉ chứa Quiz đánh giá cuối khóa", "bad_role")
    if lesson_kind != ASSESSMENT_KIND and role == FINAL_ASSESSMENT:
        raise bad_request("Đánh giá cuối khóa đặt ở bài Đánh giá cuối khóa", "bad_role")


def role_after_move(item_type: str, role: str | None, lesson_kind: str) -> str | None:
    """Chuyển Quiz giữa bài thường và bài Đánh giá cuối khóa thì đổi role theo bài mới"""
    if item_type == QUIZ and (role == FINAL_ASSESSMENT) != (lesson_kind == ASSESSMENT_KIND):
        return default_role(item_type, lesson_kind)
    return role
