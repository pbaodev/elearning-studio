"""Bước Structure: từ các phần tử đọc được (theo trang) dựng cây tài liệu: tiêu đề → đoạn / danh sách / bảng.

- Đoạn văn bị ngắt sang trang sau (câu chưa hết) được nối lại, mang trang đầu–cuối (vd tr. 3–4).
- Bảng kéo sang trang sau (cùng số cột) được nối thành một bảng; dòng tiêu đề lặp lại ở trang sau bị bỏ.
Hàm thuần (không đọc CSDL) để test bằng ảnh chụp cây (snapshot).
"""
import re
import uuid
from dataclasses import dataclass, field

from app.adapters.extract import NUMBERED
from app.adapters.parse import table_text

SENTENCE_END = (".", "!", "?", ":", ";", "…", '"', "”", ")", "]")
INTRO = "Phần mở đầu"


@dataclass(frozen=True)
class Node:
    id: str
    ord: int
    parentId: str | None
    kind: str
    level: int
    text: str
    pageStart: int | None
    pageEnd: int | None
    path: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def _continues(prev: dict, nxt: dict) -> bool:
    """Phần tử đầu trang sau nối tiếp phần tử cuối trang trước?"""
    if not prev.get("pe") or not nxt.get("ps") or nxt["ps"] != prev["pe"] + 1:
        return False
    if prev["k"] == "para" and nxt["k"] == "para":
        return not prev["t"].rstrip().endswith(SENTENCE_END)
    if prev["k"] == "table" and nxt["k"] == "table":
        return len(prev["rows"][0]) == len(nxt["rows"][0])
    return False


def _join(prev: dict, nxt: dict) -> dict:
    if prev["k"] == "table":
        rows = nxt["rows"][1:] if nxt["rows"][0] == prev["rows"][0] else nxt["rows"]
        merged = prev["rows"] + rows
        return {**prev, "rows": merged, "t": table_text(merged), "pe": nxt["pe"]}
    return {**prev, "t": f"{prev['t'].rstrip()} {nxt['t'].lstrip()}", "pe": nxt["pe"]}


def merge_pages(pages: list[list[dict]]) -> list[dict]:
    """Nối các trang thành một dãy phần tử, ghép đoạn / bảng bị cắt ngang trang"""
    out: list[dict] = []
    for els in pages:
        for i, e in enumerate(els):
            if i == 0 and out and _continues(out[-1], e):
                out[-1] = _join(out[-1], e)
            else:
                out.append(e)
    return out


def build_tree(elements: list[dict]) -> list[Node]:
    """Gắn mỗi phần tử vào tiêu đề gần nhất cấp cao hơn; path = các tiêu đề từ gốc tới mục của phần tử"""
    nodes: list[Node] = []
    stack: list[tuple[int, str, str]] = []  # (cấp, id, chữ tiêu đề)
    for e in elements:
        nid = str(uuid.uuid4())
        if e["k"] == "heading":
            lv = max(1, int(e.get("lv") or 1))
            while stack and stack[-1][0] >= lv:
                stack.pop()
            parent = stack[-1][1] if stack else None
            stack.append((lv, nid, e["t"]))
            nodes.append(Node(nid, len(nodes), parent, "heading", lv, e["t"], e.get("ps"), e.get("pe"), [s[2] for s in stack]))
            continue
        meta = {"rows": e["rows"]} if e["k"] == "table" else {}
        nodes.append(Node(nid, len(nodes), stack[-1][1] if stack else None, e["k"], 0, e["t"], e.get("ps"), e.get("pe"), [s[2] for s in stack], meta))
    return nodes


def section_label(path: list[str]) -> str:
    """Nhãn mục để trích dẫn: "2. Rollback" → "mục 2 Rollback"; không có tiêu đề → "Phần mở đầu" """
    if not path:
        return INTRO
    h = path[-1].strip()
    m = NUMBERED.match(h)
    if m:
        return f"mục {m.group(1)} {re.sub(r'^[.)]\s*', '', h[len(m.group(1)):]).strip()}"
    return h


def pages_label(ps: int | None, pe: int | None) -> str:
    if not ps:
        return ""
    return f"tr. {ps}" if not pe or pe == ps else f"tr. {ps}–{pe}"


def outline_snapshot(nodes: list[Node]) -> list[str]:
    """Cây dạng chữ (thụt theo cấp) để so ảnh chụp trong test và hiện ở màn chi tiết tài liệu"""
    depth = {n.id: 0 for n in nodes}
    out = []
    for n in nodes:
        d = depth[n.parentId] + 1 if n.parentId else 0
        depth[n.id] = d
        pages = pages_label(n.pageStart, n.pageEnd)
        text_ = n.text.split("\n")[0][:48]
        out.append(f"{'  ' * d}{n.kind}{f' h{n.level}' if n.kind == 'heading' else ''}: {text_}{f' [{pages}]' if pages else ''}")
    return out
