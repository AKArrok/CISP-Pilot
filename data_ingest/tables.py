"""PDF 表格感知提取：find_tables 检测 → 质量过滤 → markdown 序列化 + 表题探测。

课件里的表格（等级保护定级矩阵、STRIDE、风险等级…）经 page.get_text() 平铺后
行列关系被打散，切片时还会被拆进不同 Child。这里把通过质量过滤的表格序列化成
markdown，使其成为带表题的独立检索单元；未通过过滤的"表格"（装饰框、跨页图形、
并排多表）保持平铺留在正文里，避免抽取丢字造成信息损失。
"""
from __future__ import annotations

import re

import pymupdf

import config

# Wingdings/Symbol 私有区项目符号（\uf06c 等）在平铺文本里是乱码
_PUA_GLYPH_RE = re.compile(r"[\ue000-\uf8ff]")


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def clean_cell(text: str | None) -> str:
    """单元格规整：私有区符号转 •；含中文去全部空白（换行断词），英文仅折叠空白。"""
    if not text:
        return ""
    text = _PUA_GLYPH_RE.sub("•", text).replace("\u00a0", " ")
    if _has_cjk(text):
        return re.sub(r"\s+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def filled_cells(rows: list[list[str | None]]) -> int:
    return sum(1 for row in rows for cell in row if cell and cell.strip())


def is_meaningful_table(rows: list[list[str | None]]) -> bool:
    """尺寸/密度过滤：剔除版式装饰框和被拆散的图形文字，只留真实数据表。"""
    n_rows = len(rows)
    n_cols = max((len(row) for row in rows), default=0)
    filled = filled_cells(rows)
    if n_rows < 2 or n_cols < 2 or filled < config.TABLE_MIN_FILLED_CELLS:
        return False
    if n_cols > config.TABLE_MAX_COLS or n_rows * n_cols > config.TABLE_MAX_CELLS:
        return False
    if n_cols <= config.TABLE_FILL_RATIO_COLS_WAIVER:
        return True  # 包头示意图类（IP/TCP 报头）合并单元格多，密度天然偏低
    return filled / (n_rows * n_cols) >= config.TABLE_MIN_FILL_RATIO


def char_coverage(rows: list[list[str | None]], region_text: str) -> float:
    """抽取单元格对 bbox 区域原文字的字符覆盖率，防止 find_tables 静默丢字。"""
    def normalize(value: str | None) -> str:
        return re.sub(r"\s+", "", value or "")
    cells_text = normalize("".join(cell or "" for row in rows for cell in row))
    return len(cells_text) / max(len(normalize(region_text)), 1)


def to_markdown(rows: list[list[str | None]]) -> str:
    """序列化为 markdown 表格，首行作表头（超长切分时按表头重复）。"""
    cleaned = [[clean_cell(cell) for cell in row] for row in rows]
    width = max(len(row) for row in cleaned)
    cleaned = [row + [""] * (width - len(row)) for row in cleaned]
    lines = [
        "| " + " | ".join(cell or " " for cell in cleaned[0]) + " |",
        "|" + "---|" * width,
    ]
    for row in cleaned[1:]:
        lines.append("| " + " | ".join(cell or " " for cell in row) + " |")
    return "\n".join(lines)


def extract_page_tables(page: "pymupdf.Page") -> list[dict]:
    """检测并过滤单页表格，返回 [{bbox, markdown}]，顺序自上而下。"""
    tables = []
    try:
        finder = page.find_tables()
    except Exception:
        return []
    for table in finder.tables:
        rows = table.extract()
        if not is_meaningful_table(rows):
            continue
        bbox = pymupdf.Rect(table.bbox)
        region_text = page.get_text("text", clip=bbox)
        if char_coverage(rows, region_text) < config.TABLE_MIN_CHAR_COVERAGE:
            continue
        tables.append({
            "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1],
            "markdown": to_markdown(rows),
        })
    tables.sort(key=lambda item: item["bbox"][1])
    return tables


def find_caption(text_blocks: list[tuple], table_bbox: "pymupdf.Rect") -> str:
    """取表格正上方最近的正文块作表题/引导语；过远或过长的放弃。"""
    candidates = [
        block for block in text_blocks
        if block[3] <= table_bbox.y0 + 4 and block[3] >= table_bbox.y0 - 90
    ]
    if not candidates:
        return ""
    closest = max(candidates, key=lambda block: block[3])
    caption = closest[4].strip().splitlines()[0].strip() if closest[4] else ""
    if len(caption) > config.TABLE_CONTEXT_MAX_CHARS:
        caption = caption[:config.TABLE_CONTEXT_MAX_CHARS].rstrip("，、 ")
    return caption


def order_page_text_blocks(
    text_blocks: list[tuple],
    page_width: float,
    page_height: float,
) -> list[tuple]:
    """按自然阅读顺序重排 PDF 文本块：页眉 → 分带正文（双栏先左后右、栏内自上而下）→ 页脚。

    保持 100% 块与字符守恒，仅调整阅读顺序：
    1) 先分离顶部页眉带（<=12% 页高）与底部页脚/页码带（>=92% 页高），避免页码拉偏双栏槽检测；
    2) 正文内以真正横跨左右边距（x0<35%、x1>65%、宽>=50%）的全宽标题/通栏作纵向分带；
    3) 每个正文带内若左右两侧各有 >=2 块、>=20 非空白字符、纵向重叠 >=35% 且存在无重叠留白槽，
       则判定为双栏，先完整输出左栏再完整输出右栏，根除左右交错与右侧内容流倒序。
    """
    blocks = [b for b in text_blocks if b[6] == 0 and str(b[4]).strip()]
    if not blocks or page_width <= 0 or page_height <= 0:
        return []

    def _sort_key(block: tuple) -> tuple[int, float]:
        return (round(block[1] / 6.0), block[0])

    header: list[tuple] = []
    body: list[tuple] = []
    footer: list[tuple] = []
    for block in blocks:
        ymid = (block[1] + block[3]) / 2.0
        if block[3] <= 0.12 * page_height or ymid <= 0.09 * page_height:
            header.append(block)
        elif block[1] >= 0.92 * page_height or ymid >= 0.95 * page_height:
            footer.append(block)
        else:
            body.append(block)

    header.sort(key=lambda b: (round(b[1] / 6.0), b[0]))
    footer.sort(key=lambda b: (round(b[1] / 6.0), b[0]))

    full_width: list[tuple] = []
    narrow: list[tuple] = []
    for block in body:
        x0, _y0, x1, _y1 = block[:4]
        if x0 < 0.35 * page_width and x1 > 0.65 * page_width and (x1 - x0) >= 0.50 * page_width:
            full_width.append(block)
        else:
            narrow.append(block)

    full_width.sort(key=_sort_key)
    bands: list[list[tuple]] = [[] for _ in range(len(full_width) + 1)]
    for block in narrow:
        ymid = (block[1] + block[3]) / 2.0
        idx = 0
        while idx < len(full_width) and ymid > (full_width[idx][1] + full_width[idx][3]) / 2.0:
            idx += 1
        bands[idx].append(block)

    ordered: list[tuple] = list(header)
    for band_idx, band in enumerate(bands):
        if band:
            left = [b for b in band if b[0] < 0.46 * page_width and b[2] <= 0.62 * page_width]
            right = [b for b in band if b[0] >= 0.46 * page_width]
            left_ids = {id(b) for b in left}
            right_ids = {id(b) for b in right}
            middle = [b for b in band if id(b) not in left_ids and id(b) not in right_ids]

            is_two_col = False
            if len(left) >= 2 and len(right) >= 2:
                ly0, ly1 = min(b[1] for b in left), max(b[3] for b in left)
                ry0, ry1 = min(b[1] for b in right), max(b[3] for b in right)
                overlap = min(ly1, ry1) - max(ly0, ry0)
                min_h = min(ly1 - ly0, ry1 - ry0)
                left_chars = sum(len(re.sub(r"\s+", "", b[4])) for b in left)
                right_chars = sum(len(re.sub(r"\s+", "", b[4])) for b in right)
                has_gutter = max(b[2] for b in left) <= min(b[0] for b in right) + 4.0
                if has_gutter and min_h >= 36.0 and overlap >= 0.35 * min_h and left_chars >= 20 and right_chars >= 20:
                    is_two_col = True

            if is_two_col:
                ordered.extend(sorted(left, key=_sort_key))
                ordered.extend(sorted(middle, key=_sort_key))
                ordered.extend(sorted(right, key=_sort_key))
            else:
                ordered.extend(sorted(band, key=_sort_key))

        if band_idx < len(full_width):
            ordered.append(full_width[band_idx])

    ordered.extend(footer)
    return ordered


def extract_page_text_ordered(page: "pymupdf.Page") -> str:
    """按自然阅读顺序提取单页 PDF 文本（双栏先左后右、栏内自上而下）。"""
    blocks = order_page_text_blocks(page.get_text("blocks"), page.rect.width, page.rect.height)
    return "\n".join(block[4].strip() for block in blocks if block[4].strip())


def body_text_without_tables(
    text_blocks: list[tuple],
    bboxes: list["pymupdf.Rect"],
    page_width: float | None = None,
    page_height: float | None = None,
) -> str:
    """按阅读顺序重组正文，丢弃落在任一表格 bbox 内的文本块。"""
    non_table: list[tuple] = []
    for block in text_blocks:
        if block[6] != 0:  # 非文本块（图片）
            continue
        rect = pymupdf.Rect(block[:4])
        area = max(rect.get_area(), 1.0)
        overlap = 0.0
        for bbox in bboxes:
            inter = rect & bbox
            if not inter.is_empty:
                overlap += inter.get_area()
        if overlap / area > 0.5:
            continue
        if str(block[4]).strip():
            non_table.append(block)
    if not non_table:
        return ""
    width = page_width if page_width and page_width > 0 else max(b[2] for b in non_table)
    height = page_height if page_height and page_height > 0 else max(b[3] for b in non_table)
    ordered = order_page_text_blocks(non_table, width, height)
    lines_groups = []
    for block in ordered:
        lines = [line.strip() for line in block[4].splitlines() if line.strip()]
        if lines:
            lines_groups.append("\n".join(lines))
    return "\n".join(lines_groups)


def split_table_markdown(markdown: str, header_line: str, max_chars: int) -> list[str]:
    """超长表格按行切分，每段重复表头行，保证行仍能对上列名。"""
    lines = markdown.splitlines()
    # lines[0]=表头，lines[1]=markdown 分隔行，数据行从 lines[2] 开始
    if len(header_line) > max_chars:
        header_line = header_line[:max_chars]
    parts: list[list[str]] = []
    current: list[str] = []
    current_len = len(header_line)
    for line in lines[2:]:
        if current and current_len + len(line) + 1 > max_chars:
            parts.append(current)
            current, current_len = [], len(header_line)
        current.append(line)
        current_len += len(line) + 1
    if current:
        parts.append(current)
    return [f"{header_line}\n" + "\n".join(part) for part in parts]
