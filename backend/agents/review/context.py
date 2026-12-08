# backend/agents/review/context.py
# 设计文件校审：长文档分段、文档画像与降级摘录。
#
# 背景：原实现把 raw_text 截成前 3000/4000 字送模型。对于完整可研（动辄
# 十几万到几十万字），模型只能看到封面和目录，会把"技术章节缺失"误判成
# 文件缺陷。这里先把全文按段落切块、逐块抽取事实，再拼成"全文校审摘要"，
# 让六个维度在有限上下文里看到整份文件，而不是只看到开头。

from __future__ import annotations

import re
from dataclasses import dataclass, field


PAGE_BREAK = "---PAGE BREAK---"

# 章节标题：第X章、1.1/4.2.2.4 这类带小数点的编号，或 "1 综合说明"。
# 不把 "1094h"、"2100 小时。" 这类参数行当标题。
_HEADING_RE = re.compile(
    r"^\s*(?:第[一二三四五六七八九十百]+章"
    r"|\d+(?:\.\d+){1,4}\s*[\u4e00-\u9fa5（(]"
    r"|\d+\s+[\u4e00-\u9fa5])"
)
_STANDARD_RE = re.compile(
    r"\b(?:GB|DL|NB|JGJ|CJJ|Q/GDW|IEC|IEEE)\s*/?\s*T?\s*\d+(?:\.\d+)?(?:[-—]\d{4})?\b",
    re.IGNORECASE,
)
_DRAWING_RE = re.compile(
    r"(?:图号|图纸编号|DWG(?:\s*NO\.?)?)\s*[:：]?\s*([A-Za-z0-9][A-Za-z0-9\-—/\.]{2,})",
    re.IGNORECASE,
)

# 与电气设计校审强相关的词。用于降级摘录时给段落加权。
_TECH_TERMS = (
    "短路", "短路电流", "主变", "变压器", "断路器", "隔离开关", "接地开关",
    "电流互感器", "电压互感器", "避雷器", "母线", "导体", "电缆", "截面",
    "开断", "动稳定", "热稳定", "绝缘", "爬电", "海拔", "污秽", "覆冰",
    "地震", "接地", "防雷", "保护", "整定", "无功", "SVG", "储能", "PCS",
    "逆变器", "组件", "箱变", "集电线路", "站用变", "计算书", "设备表",
    "材料表", "图纸", "图号", "签署", "校核", "审核", "审定", "版本",
    "引用标准", "强条", "GB", "DL/T", "NB/T",
)


@dataclass
class DocumentProfile:
    """整份文件的客观画像，不依赖模型，防止"只看到目录"的误判。"""
    page_count: int = 0
    char_count: int = 0
    line_count: int = 0
    table_row_count: int = 0
    headings: list[str] = field(default_factory=list)
    standards: list[str] = field(default_factory=list)
    drawing_refs: list[str] = field(default_factory=list)
    signature_hits: list[str] = field(default_factory=list)

    def as_text(self, max_headings: int = 40) -> str:
        lines = [
            f"【文档规模】{self.page_count} 页；提取文本 {self.char_count} 字；"
            f"表格行 {self.table_row_count} 行；识别章节 {len(self.headings)} 个"
        ]
        if self.headings:
            shown = self.headings[:max_headings]
            lines.append("【章节索引】" + "；".join(shown))
            if len(self.headings) > max_headings:
                lines.append(f"（章节索引仅列前 {max_headings} 个，其余见正文摘要）")
        if self.standards:
            lines.append("【文中出现标准】" + "、".join(self.standards[:30]))
        else:
            lines.append("【文中出现标准】未检出标准编号")
        if self.drawing_refs:
            lines.append("【图号线索】" + "、".join(self.drawing_refs[:20]))
        if self.signature_hits:
            lines.append("【签署线索】" + "、".join(self.signature_hits))
        return "\n".join(lines)


def split_text(text: str, max_chars: int = 11000) -> list[str]:
    """按行/页切块，尽量不切断段落和表格行。超长单行硬切。"""
    if not text:
        return []
    chunks: list[str] = []
    buf: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal buf, size
        block = "\n".join(buf).strip()
        if block:
            chunks.append(block)
        buf, size = [], 0

    for page in text.split(PAGE_BREAK):
        for raw_line in page.splitlines():
            line = raw_line.rstrip()
            if not line.strip():
                continue
            # 单行超过块上限（常见于无换行的 PDF 文本）：先冲刷，再硬切。
            if len(line) > max_chars:
                flush()
                for start in range(0, len(line), max_chars):
                    chunks.append(line[start:start + max_chars])
                continue
            if size + len(line) + 1 > max_chars and buf:
                flush()
            buf.append(line)
            size += len(line) + 1
    flush()
    return chunks


def _is_heading(line: str) -> bool:
    s = line.strip()
    if not s or s.startswith("|") or len(s) > 60:
        return False
    # 目录行、参数行、带句读的叙述行都不当标题。
    if "..." in s or "……" in s:
        return False
    if re.search(r"[。；，,;%]$", s):
        return False
    if re.search(r"[。；，,;：:]", s):
        return False
    # "21 个2.6MW..."、"10 年功率衰减"、"1 月"是参数/表格行，不是章节标题。
    if re.match(r"^\s*\d+\s*(?:个|年|月|日|台|套|回|条|座|米|吨|小时|兆瓦|千伏|千瓦|万元|元|次|以上|以下|%)", s):
        return False
    if "～" in s or "~" in s:
        return False
    if re.search(r"\d\s*[-—]\s*\d", s):
        return False
    # 排除 "1.2 3.4 5.6" 这类纯数值行
    if not re.search(r"[\u4e00-\u9fa5A-Za-z]", s):
        return False
    return bool(_HEADING_RE.match(s))


def build_profile(text: str, page_count: int = 0) -> DocumentProfile:
    lines = text.splitlines()
    headings: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if _is_heading(line):
            s = re.sub(r"\s+", " ", line.strip())
            if s not in seen:
                seen.add(s)
                headings.append(s)

    standards = sorted({
        re.sub(r"\s+", "", m.group(0)).upper()
        for m in _STANDARD_RE.finditer(re.sub(r"\s+", " ", text))
    })
    drawing_refs: list[str] = []
    for m in _DRAWING_RE.finditer(text):
        ref = m.group(1).strip(" .;；,，")
        if ref and ref not in drawing_refs:
            drawing_refs.append(ref)
    signature_hits = [
        kw for kw in ("设计人", "校核人", "审核人", "审定人", "专业负责人", "批准人",
                      "注册电气工程师", "出图章", "签署")
        if kw in text
    ]
    return DocumentProfile(
        page_count=page_count,
        char_count=len(text),
        line_count=len(lines),
        table_row_count=sum(1 for line in lines if line.lstrip().startswith("|")),
        headings=headings,
        standards=standards,
        drawing_refs=drawing_refs[:30],
        signature_hits=signature_hits,
    )


def smart_excerpt(text: str, max_chars: int = 18000, focus_terms: tuple[str, ...] = ()) -> str:
    """模型摘要失败时的降级摘录：按"标题 + 技术词 + 数字"给块打分，保留原文顺序。"""
    chunks = split_text(text, max_chars=1800)
    if not chunks:
        return ""
    terms = tuple(dict.fromkeys(tuple(focus_terms) + _TECH_TERMS))

    def score(index: int, chunk: str) -> float:
        s = 1.0 if index == 0 else 0.0
        if index == len(chunks) - 1:
            s += 2.0
        if any(_is_heading(line) for line in chunk.splitlines()[:3]):
            s += 3.0
        for term in terms:
            if term in chunk:
                s += 1.0
        if re.search(r"\d+(?:\.\d+)?\s*(?:kV|kA|MVA|MW|MWh|mm|A|V|℃|m/s|%|Ω)", chunk):
            s += 2.0
        if "|" in chunk:
            s += 1.0
        return s

    ranked = sorted(range(len(chunks)), key=lambda i: score(i, chunks[i]), reverse=True)
    selected: set[int] = {0, len(chunks) - 1}
    used = len(chunks[0]) + len(chunks[-1]) if len(chunks) > 1 else len(chunks[0])
    for idx in ranked:
        if idx in selected:
            continue
        if used + len(chunks[idx]) > max_chars:
            continue
        selected.add(idx)
        used += len(chunks[idx])
        if used >= max_chars * 0.92:
            break

    parts: list[str] = []
    for idx in sorted(selected):
        parts.append(f"【原文片段 {idx + 1}/{len(chunks)}】\n{chunks[idx]}")
    return "\n\n".join(parts)


def merge_digest(profile: DocumentProfile, summaries: list[str], max_chars: int = 28000) -> str:
    """把文档画像与各块事实摘要拼成全文校审摘要。"""
    header = profile.as_text()
    parts = [header]
    cleaned = [(s or "").strip() for s in summaries]
    total = len(header) + sum(len(s) + 30 for s in cleaned)
    if total > max_chars and cleaned:
        # 不直接砍掉尾部章节；按块均分预算，保证每个片段都有代表。
        remaining = max(1200, max_chars - len(header) - 100)
        per_chunk = max(220, remaining // len(cleaned))
        for idx, summary in enumerate(cleaned, 1):
            if summary:
                parts.append(f"【片段 {idx}/{len(cleaned)}】\n{summary[:per_chunk]}")
    else:
        for idx, summary in enumerate(cleaned, 1):
            if summary:
                parts.append(f"【片段 {idx}/{len(cleaned)}】\n{summary}")
    digest = "\n\n".join(parts)
    return digest[:max_chars] + ("\n（摘要已按篇幅压缩，原文更长）" if len(digest) > max_chars else "")
