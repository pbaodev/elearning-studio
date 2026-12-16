"""Bước Chunk: chia cây tài liệu thành đoạn để tìm kiếm và trích dẫn.

- Cắt theo ranh giới cấu trúc: không bao giờ gộp hai mục khác nhau vào một đoạn.
- Mỗi đoạn khoảng TARGET_TOKENS, tối đa MAX_TOKENS; đoạn sau lặp lại phần cuối đoạn trước (≤ OVERLAP_TOKENS) để
  ý nằm ở chỗ cắt vẫn đủ ngữ cảnh. Phần lặp chỉ lấy chữ, không lấy bảng.
- Bảng không bao giờ bị cắt: bảng vừa thì đi nguyên trong một đoạn; bảng quá lớn (vd trang tính) thì chia theo nhóm
  dòng, mỗi phần lặp lại dòng tiêu đề.
- Mỗi đoạn mang trang đầu–cuối và spans [vị trí ký tự, trang đầu, trang cuối] của từng phần để trích dẫn đúng trang.
"""
import math
import re
from dataclasses import dataclass, field

from app.adapters.parse import table_text
from app.modules.sources.structure import Node, pages_label, section_label

TARGET_TOKENS = 450
MAX_TOKENS = 800
OVERLAP_TOKENS = 80
MIN_CHARS = 20
CHARS_PER_TOKEN = 4  # ước lượng; đủ để định cỡ đoạn, không cần tokenizer của từng model
SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[\"“(\[A-ZÀ-ỸĐ0-9])")


def tokens(s: str) -> int:
    return max(1, math.ceil(len(s) / CHARS_PER_TOKEN))


@dataclass(frozen=True)
class Piece:
    text: str
    ps: int | None
    pe: int | None
    table: bool = False


@dataclass(frozen=True)
class Chunk:
    section: str
    path: list[str]
    text: str
    pageStart: int | None
    pageEnd: int | None
    tokens: int
    hasTable: bool
    spans: list[list] = field(default_factory=list)


def _sentences(text_: str, budget: int) -> list[str]:
    """Cắt một đoạn quá dài theo câu (câu quá dài thì cắt theo ký tự), mỗi phần ≤ budget token"""
    out, cur = [], ""
    for s in SENTENCE.split(text_):
        while tokens(s) > budget:
            cut = budget * CHARS_PER_TOKEN
            sp = s.rfind(" ", 0, cut)
            cut = sp if sp > cut // 2 else cut
            if cur:
                out.append(cur)
                cur = ""
            out.append(s[:cut].strip())
            s = s[cut:].strip()
        if cur and tokens(f"{cur} {s}") > budget:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def _table_pieces(n: Node) -> list[Piece]:
    rows = n.meta.get("rows") or [[n.text]]
    if tokens(n.text) <= MAX_TOKENS:
        return [Piece(n.text, n.pageStart, n.pageEnd, True)]
    head, body = rows[0], rows[1:]
    groups: list[list[list[str]]] = [[]]
    for r in body:
        if groups[-1] and tokens(table_text([head, *groups[-1], r])) > MAX_TOKENS:
            groups.append([])
        groups[-1].append(r)
    return [Piece(table_text([head, *g]), n.pageStart, n.pageEnd, True) for g in groups if g]


def _pieces(nodes: list[Node]) -> list[Piece]:
    out: list[Piece] = []
    for n in nodes:
        if n.kind == "table":
            out += _table_pieces(n)
        elif tokens(n.text) > MAX_TOKENS:
            out += [Piece(s, n.pageStart, n.pageEnd) for s in _sentences(n.text, TARGET_TOKENS)]
        else:
            out.append(Piece(n.text, n.pageStart, n.pageEnd))
    return out


def _overlap(prev: list[Piece]) -> list[Piece]:
    """Phần cuối (chữ, không phải bảng) của đoạn trước, tối đa OVERLAP_TOKENS"""
    if not prev or prev[-1].table:
        return []
    last = prev[-1]
    if tokens(last.text) <= OVERLAP_TOKENS:
        return [last]
    tail = ""
    for s in reversed(SENTENCE.split(last.text)):
        cand = f"{s} {tail}".strip()
        if tokens(cand) > OVERLAP_TOKENS:
            break
        tail = cand
    return [Piece(tail, last.ps, last.pe)] if tail else []


def _make(path: list[str], pieces: list[Piece]) -> Chunk:
    spans, pos, parts = [], 0, []
    for p in pieces:
        spans.append([pos, p.ps, p.pe])
        parts.append(p.text)
        pos += len(p.text) + 2
    text_ = "\n\n".join(parts)
    pages = [x for p in pieces for x in (p.ps, p.pe) if x]
    ps, pe = (min(pages), max(pages)) if pages else (None, None)
    label = section_label(path)
    pl = pages_label(ps, pe)
    return Chunk(f"{label} · {pl}" if pl else label, path, text_, ps, pe, tokens(text_), any(p.table for p in pieces), spans)


def _section_chunks(path: list[str], pieces: list[Piece]) -> list[Chunk]:
    out: list[Chunk] = []
    cur: list[Piece] = []
    fresh = 0  # số phần mới (không tính phần lặp) trong đoạn đang gom
    for p in pieces:
        size = sum(tokens(x.text) for x in cur)
        if cur and fresh and (size + tokens(p.text) > MAX_TOKENS or size >= TARGET_TOKENS):
            out.append(_make(path, cur))
            cur = [] if p.table else _overlap(cur)
            fresh = 0
        cur.append(p)
        fresh += 1
    if cur and fresh:
        out.append(_make(path, cur))
    return out


def chunk_nodes(nodes: list[Node]) -> list[Chunk]:
    """Gom phần tử theo mục (tiêu đề cha gần nhất). Tiêu đề đi đầu đoạn đầu tiên của mục để đoạn tự đủ nghĩa."""
    out: list[Chunk] = []
    groups: list[tuple[list[str], list[Node]]] = []
    for n in nodes:
        if n.kind == "heading" or not groups or groups[-1][0] != n.path:
            groups.append((n.path, []))
        groups[-1][1].append(n)
    for path, members in groups:
        if not any(m.kind != "heading" for m in members):
            continue  # tiêu đề không có nội dung riêng (ngay sau là tiêu đề con)
        out += _section_chunks(path, _pieces(members))
    return [c for c in out if len(c.text) >= MIN_CHARS]


def pages_of(chunk_text: str, spans: list[list], start: int, end: int) -> tuple[int | None, int | None]:
    """Trang của đoạn chữ [start, end) trong một đoạn nguồn, theo spans"""
    hit = [s for i, s in enumerate(spans) if s[0] < end and (spans[i + 1][0] if i + 1 < len(spans) else len(chunk_text) + 1) > start]
    pages = [x for s in hit for x in (s[1], s[2]) if x]
    return (min(pages), max(pages)) if pages else (None, None)
