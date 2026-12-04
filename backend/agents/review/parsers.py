# backend/agents/review/parsers.py
# 设计文件解析：PDF 走 PyMuPDF（保留双栏顺序），Word 走 python-docx（按正文真实顺序抽段落与表格）。

import os

MATH_T = "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"


def _paragraph_text(para) -> str:
    """段落文本；Word 公式是 OMML，不在 paragraph.text 里，单独补在段尾。"""
    text = para.text.strip()
    math_text = "".join(node.text or "" for node in para._p.iter(MATH_T)).strip()
    if math_text:
        text = f"{text} [公式: {math_text}]".strip()
    return text


def _cell_text(cell) -> str:
    texts = [_paragraph_text(para) for para in cell.paragraphs]
    return " ".join(t for t in texts if t).strip()


def _table_to_text(table) -> str:
    """Word 表格转 "| a | b |" 文本，保留行结构供 LLM 判断表内自洽。"""
    rows = []
    for row in table.rows:
        cells = [_cell_text(c).replace("\n", " ") for c in row.cells]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _append_container_text(container, seen: set[str], parts: list[str]) -> None:
    """抽取页眉/页脚中的段落与表格，按文本去重，避免每页重复灌入。"""
    for para in container.paragraphs:
        text = _paragraph_text(para)
        if text and text not in seen:
            seen.add(text)
            parts.append(text)
    for table in container.tables:
        block = _table_to_text(table)
        if block and block not in seen:
            seen.add(block)
            parts.append(block)


def _iter_blocks(parent, doc):
    """按文档顺序产出段落/表格；递归进入 sdt（内容控件）与 customXml。"""
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in parent.iterchildren():
        if not isinstance(child.tag, str):
            continue
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, doc)
        elif tag == "tbl":
            yield Table(child, doc)
        elif tag in ("sdt", "customXml"):
            nested = child.find(qn("w:sdtContent")) if tag == "sdt" else child
            if nested is not None:
                yield from _iter_blocks(nested, doc)


def extract_pdf_text(pdf_path: str) -> dict:
    """同步 PDF 文本提取（线程池中运行），处理双栏布局。"""
    import fitz                                       # PyMuPDF
    doc = fitz.open(pdf_path)
    page_count = len(doc)
    all_text_parts = []

    for page in doc:
        blocks = page.get_text("blocks")              # 每块 (x0,y0,x1,y1,text,no,type)
        text_blocks = [b for b in blocks if b[6] == 0]   # type==0 文字块
        if not text_blocks:
            continue
        page_width = page.rect.width
        midpoint   = page_width / 2
        left_blocks  = [b for b in text_blocks if b[0] < midpoint - 20]
        right_blocks = [b for b in text_blocks if b[0] >= midpoint - 20]
        is_two_column = (
            len(left_blocks) >= 2 and len(right_blocks) >= 2
            and len(right_blocks) / max(len(text_blocks), 1) > 0.3
        )
        if is_two_column:                             # 双栏：左栏读完读右栏
            left_sorted  = sorted(left_blocks,  key=lambda b: b[1])
            right_sorted = sorted(right_blocks, key=lambda b: b[1])
            page_text = (
                "\n".join(b[4].strip() for b in left_sorted  if b[4].strip())
                + "\n"
                + "\n".join(b[4].strip() for b in right_sorted if b[4].strip())
            )
        else:                                         # 单栏：按 y 从上到下
            sorted_blocks = sorted(text_blocks, key=lambda b: b[1])
            page_text = "\n".join(b[4].strip() for b in sorted_blocks if b[4].strip())
        all_text_parts.append(page_text)

    doc.close()
    raw_text = "\n\n---PAGE BREAK---\n\n".join(all_text_parts)
    return {"raw_text": raw_text, "page_count": page_count}


def extract_docx_text(docx_path: str) -> dict:
    """同步 Word 文本提取：按正文真实顺序遍历段落与表格，并补页眉/页脚。"""
    from docx import Document
    from docx.table import Table

    doc = Document(docx_path)
    seen: set[str] = set()
    parts: list[str] = []

    # 页眉/页脚通常放工程名称、卷册号、版本，先收进去；按文本去重。
    for section in doc.sections:
        for container in (
            section.header, section.first_page_header, section.even_page_header,
            section.footer, section.first_page_footer, section.even_page_footer,
        ):
            _append_container_text(container, seen, parts)

    # doc.paragraphs 会漏掉表格；必须按 body 子节点原始顺序遍历（含内容控件）。
    for block in _iter_blocks(doc.element.body, doc):
        if isinstance(block, Table):
            block_text = _table_to_text(block)
            if block_text and block_text not in seen:
                seen.add(block_text)
                parts.append(block_text)
        else:
            text = _paragraph_text(block)
            if text and text not in seen:
                seen.add(text)
                parts.append(text)

    raw_text = "\n".join(parts).strip()
    # Word 没有固定分页，page_count 置 0；下游只把它当展示字段，不参与评分。
    return {"raw_text": raw_text, "page_count": 0}


def extract_text(doc_path: str) -> dict:
    """按扩展名分派：.pdf → PyMuPDF；.docx → python-docx。"""
    suffix = os.path.splitext(doc_path)[1].lower()
    if suffix == ".pdf":
        return extract_pdf_text(doc_path)
    if suffix == ".docx":
        return extract_docx_text(doc_path)
    raise ValueError(f"不支持的设计文件格式：{suffix or '未知'}，仅支持 .pdf / .docx")
