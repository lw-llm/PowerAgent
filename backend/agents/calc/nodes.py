# backend/agents/calc/nodes.py

import asyncio
import json
import re
import uuid
from typing import Any

import httpx
from sqlalchemy import text
from langchain_core.messages import HumanMessage, SystemMessage

from langgraph.types import interrupt

from backend.agents.calc.state import (
    CalcState,
    CalcStepReviewResult,
    IssueTagReport,
)
from backend.agents.calc.prompts import (
    SYSTEM_PROMPT,
    CALC_REVIEW_PROMPT,
    CALC_THINK_PROMPT,
    FORMULA_REVIEW_PROMPT,
    ISSUE_TAGS_ANALYSIS_PROMPT,
)
from backend.core.llm_factory import get_llm, get_structured_llm
from backend.core.logger import get_logger
from backend.dependencies import AsyncSessionLocal

logger = get_logger(__name__)


# ──────────────────────────────────────────────────────────────
# 工具函数
# ──────────────────────────────────────────────────────────────

def _get_message_content(msg) -> str:
    """统一获取消息文本内容（兼容 text 属性和 content 属性）"""
    if hasattr(msg, "text") and not callable(getattr(msg, "text", None)):
        return msg.text
    if isinstance(msg.content, str):
        return msg.content
    return str(msg.content)


_CN_DIGITS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}


def _chinese_to_int(s: str) -> int:
    """中文数字转整数（支持 1~99，"十一"=11、"二十三"=23），失败返回 1。"""
    s = (s or "").strip()
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        left, _, right = s.partition("十")
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    return _CN_DIGITS.get(s, 1)


# ── 计算书结构解析 ────────────────────────────────────────────
# 计算书是按章节组织的技术文件（"1 设计输入" / "一、短路电流计算" /
# "第 5 节 电缆热稳定校验"），没有"第X题"和"答："。
# 这里以章节标题为锚点切段，章节号即核查条目号；段内正文与表格一并作为送审内容。
_SECTION_HEAD_RE = re.compile(
    r"^\s*(?:第\s*)?(?P<num>\d{1,2}|[一二三四五六七八九十]{1,3})\s*"
    r"(?:[、.．]\s*|节\s*|章\s*|\s+)"
    r"(?P<title>[\u4e00-\u9fa5][^\n]{0,28})$"
)
# 表格行、公式行以数字或符号开头，不满足"分隔符后紧跟中文"，不会被误判成章节。
_TITLE_BAD_PUNCT = tuple("，。；：、！？,.;:!?")
_TITLE_BAD_HEAD = tuple("台个组套根面座回次只层条段块")
_SKIP_HEAD_TITLES = {"目录", "计算书", "说明"}


def _is_section_head(line: str, prev_no: int = 0):
    """判断是否为章节标题行，是则返回 (章节号, 标题)，否则返回 None。

    只接受「紧接着上一章节号的下一号」，正文里的孤立数字不会被当成章节；
    标题再叠加长度与句读约束，避免把"2 台主变，本期装设…"识别成第 2 章。
    """
    if not line or len(line) > 40 or line.endswith("。"):
        return None
    m = _SECTION_HEAD_RE.match(line)
    if not m:
        return None
    title = m.group("title").strip()
    if not (2 <= len(title) <= 20):
        return None
    if title in _SKIP_HEAD_TITLES or title.startswith(_TITLE_BAD_HEAD):
        return None
    if any(ch in title for ch in _TITLE_BAD_PUNCT):
        return None
    no = _chinese_to_int(m.group("num"))
    if no != prev_no + 1:
        return None
    return no, title


def _table_to_text(table) -> str:
    """Word 表格转 "| a | b |" 文本，保留行结构供 LLM 判断表内自洽。"""
    rows = []
    for row in table.rows:
        cells = [c.text.strip().replace("\n", " ") for c in row.cells]
        if any(cells):
            rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _sync_parse_word(word_path: str) -> list:
    """
    同步解析设计人员提交的计算书 Word（在线程池中运行，避免阻塞事件循环）。

    返回 list[dict]：
        item_no:        章节号（与 check_items.item_no 对齐）
        header_text:    章节标题原文
        designer_input: 该章节正文 + 表格文本
    """
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(word_path)

    sections = []
    current = None

    # 按文档真实顺序遍历段落与表格（doc.paragraphs 会整段漏掉表格）
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, doc).text.strip()
            if not text:
                continue
            head = _is_section_head(text, sections[-1]["item_no"] if sections else 0)
            if head is not None:
                current = {"item_no": head[0], "header_text": text, "lines": []}
                sections.append(current)
                continue
            if current is not None:
                current["lines"].append(text)
        elif tag == "tbl" and current is not None:
            block = _table_to_text(Table(child, doc))
            if block:
                current["lines"].append(block)

    parsed = []
    for sec in sections:
        body = "\n".join(sec["lines"]).strip()
        if not body:
            continue
        parsed.append({
            "item_no": sec["item_no"],
            "header_text": sec["header_text"],
            "designer_input": body,
        })
    return parsed


def parse_calc_docx(word_path: str) -> list:
    """
    公开入口：按章节解析一份计算书 Word。

    两个场景共用同一套切段规则，避免「建卷时切的章」和「提交时切的章」对不上：
      · 校审人建卷（POST /calc/books）：拿章节标题当核查条目
      · 设计人提交（parse_word_node）：拿章节正文当送审内容
    """
    return _sync_parse_word(word_path)


async def parse_word_node(state: CalcState) -> dict:
    """
    解析设计人员提交的 Word 计算书，按章节切出各条目的送审内容。

    python-docx 内部有文件 I/O（打开 .docx zip）和 XML 解析（ElementTree），
    两者都是同步阻塞操作，不能直接在 async 函数里调用。
    用 run_in_executor(None, ...) 放入默认线程池，asyncio 事件循环继续处理
    其他协程，线程完成后 await 恢复。
    """
    word_path = state["doc_file_path"]

    try:
        loop = asyncio.get_running_loop()
        parsed_items = await loop.run_in_executor(None, _sync_parse_word, word_path)

        logger.info(
            "parse_word.done",
            file=word_path,
            items_found=len(parsed_items),
        )

        return {"parsed_items": parsed_items}

    except Exception as e:
        logger.error("parse_word.failed", error=str(e), file=word_path)
        # 优雅降级：文件损坏或格式不符时，返回空列表。
        # 后续 load_questions_meta_node 从 DB 补全核查条目信息，
        # designer_input 全部为空字符串，校审人人工补批。
        return {"parsed_items": []}


# ──────────────────────────────────────────────────────────────
# 节点2：load_questions_meta — 加载计算书核查条目元数据
# ──────────────────────────────────────────────────────────────

async def load_questions_meta_node(state: CalcState) -> dict:
    """
    从数据库加载计算书的完整核查条目元数据（含标准取值、核查点、规范条文标签），
    与解析出的设计人员取值合并，覆盖写入 parsed_items。
    """
    calc_book_id = state["calc_book_id"]
    parsed = state["parsed_items"]  # parse_word_node 的输出
    # print(f'parsed_items: {parsed}')
    # print("*"*80)
    async with AsyncSessionLocal() as session:
        # ── ① 加载核查条目列表 ──────────────────────────────────────
        result = await session.execute(
            text("""
                SELECT id, item_no, item_type, content,
                       expected_value, score, clause_tag
                FROM check_items
                WHERE calc_book_id = :calc_book_id
                ORDER BY item_no
            """),
            {"calc_book_id": calc_book_id},
        )
        questions = result.mappings().all()
        # print(f'questions: {len(questions)}')
        # print(f'questions: {questions}')
        # ── ② 加载核查点（仅计算过程题有）──────────────────────────
        question_ids = [str(q["id"]) for q in questions]
        check_criteria_rows = []
        # print("*"*80)
        if question_ids:
            # 动态构造 IN 子句（避免 asyncpg 的 ANY(:qids::uuid[]) 类型不兼容问题）
            param_names = [f":qid_{i}" for i in range(len(question_ids))]
            # print(f'param_names: {param_names}')
            qid_params = {f"qid_{i}": qid for i, qid in enumerate(question_ids)}
            # print(f'qid_params: {qid_params}')
            sp_result = await session.execute(
                text(f"""
                    SELECT id, item_id, criterion, criterion_score
                    FROM check_criteria
                    WHERE item_id IN ({", ".join(param_names)})
                      AND is_active = TRUE
                    ORDER BY item_id, id
                """),
                qid_params,
            )
            check_criteria_rows = sp_result.mappings().all()
            # print(f'check_criteria_rows: {check_criteria_rows}')
    # ── ③ 按 item_id 聚合核查点 ─────────────────────────────
    sp_by_question: dict[str, list] = {}
    # print("*" * 80)
    for sp in check_criteria_rows:
        qid = str(sp["item_id"])
        sp_by_question.setdefault(qid, []).append({
            "id": str(sp["id"]),
            "desc": sp["criterion"],
            "score": sp["criterion_score"],
        })
    # print(f'sp_by_question: {sp_by_question}')
    # ── ④ 以 DB 核查条目为主，合并解析结果 ─────────────────────────
    parsed_by_no = {p["item_no"]: p for p in parsed}
    merged_questions = []

    for q in questions:
        q_no = q["item_no"]
        merged_questions.append({
            "item_id": str(q["id"]),
            "item_no": q_no,
            "item_type": q["item_type"],
            "content": q["content"],
            "designer_input": parsed_by_no.get(q_no, {}).get("designer_input", ""),
            "expected_value": q["expected_value"] or "",
            "check_criteria": sp_by_question.get(str(q["id"]), []),
            "full_score": q["score"],
            "clause_tag": q["clause_tag"] or "",
        })

    logger.info(
        "load_questions_meta.done",
        calc_book_id=calc_book_id,
        total_items=len(merged_questions),
    )

    return {"parsed_items": merged_questions}


# backend/agents/calc/nodes.py（接 6.4）

# ── 规则路径：设计输入参数数值核对（纯规则）────────────────────
# 计算书不做选择题：参数天然是"带单位的数值 + 出处"。
# 所以这里不比字符串，而是从正文中抽出「标签 → 数值 + 单位」，
# 折到同一量纲后按相对误差判定；量纲不一致直接判实质错误。
#
# expected_value 支持两种形态：
#   1) 单个对象：{"label": ..., "value": ..., "unit": ..., "tolerance": 0.02}
#   2) 对象数组：[{...}, {...}]，用于一个「设计输入」章节里有多项参数
#      （例如系统短路容量、基准电压、主变容量同时出现）。

_NUM = r"[-+]?\d+(?:\.\d+)?"
_UNIT_ALT = ("GVA|MVA|mVA|kVA|VA|Gvar|Mvar|mvar|kvar|var|"
             "GW|MW|mW|kW|W|kV|mV|V|kA|mA|A|mm²|mm2|km|ms|m|s|%|MΩ|kΩ|Ω")
_QUANTITY_RE = re.compile(rf"({_NUM})\s*({_UNIT_ALT})")

# 单位 → (量纲, 折算到基准单位的系数)。大小写敏感：M=兆、m=毫
_UNIT_FACTORS = {
    "GVA": ("VA", 1e9), "MVA": ("VA", 1e6), "kVA": ("VA", 1e3), "VA": ("VA", 1.0),
    "Gvar": ("var", 1e9), "Mvar": ("var", 1e6), "kvar": ("var", 1e3), "var": ("var", 1.0),
    "GW": ("W", 1e9), "MW": ("W", 1e6), "kW": ("W", 1e3), "W": ("W", 1.0),
    "kV": ("V", 1e3), "V": ("V", 1.0), "mV": ("V", 1e-3),
    "kA": ("A", 1e3), "A": ("A", 1.0), "mA": ("A", 1e-3),
    "mm²": ("mm2", 1.0), "mm2": ("mm2", 1.0),
    "km": ("m", 1e3), "m": ("m", 1.0),
    "s": ("s", 1.0), "ms": ("s", 1e-3),
    "%": ("%", 1.0),
    "MΩ": ("Ω", 1e6), "kΩ": ("Ω", 1e3), "Ω": ("Ω", 1.0),
}
# 现场写法差异（大写误写、全角）
_UNIT_ALIAS = {"KA": "kA", "Ka": "kA", "KV": "kV", "Kv": "kV",
               "KW": "kW", "Kw": "kW", "MW": "MW", "Mw": "MW",
               "MVar": "Mvar", "MVAR": "Mvar", "mvar": "Mvar",
               "MM2": "mm2", "MM²": "mm²"}


def _to_base(value: float, unit: str):
    """把「数值 + 单位」折算到量纲基准单位；单位无法识别时返回 None。"""
    factor = _UNIT_FACTORS.get(_UNIT_ALIAS.get(unit, unit))
    if factor is None:
        return None
    return factor[0], value * factor[1]


def _find_quantity(text: str, label: str, want_dim: str | None = None):
    """
    在条目正文里找「标签」对应的取值，返回 (原始写法, 数值, 单位, 量纲, 折算值)。

    取值写在标签后面是计算书的常规写法（“系统短路容量 Sk = 500 MVA”），
    所以先只搜标签后 80 字；找不到再回退到标签前 40 字，最后才全文兜底。
    这样不会把上一个参数的 37 kV 抢给下一个“10kV 侧基准电压”。
    """
    idx = text.find(label)
    if idx >= 0:
        after_start = idx + len(label)
        after = []
        for m in _QUANTITY_RE.finditer(text[after_start: after_start + 80]):
            base = _to_base(float(m.group(1)), m.group(2))
            after.append((m, base))
        if after:
            good = [c for c in after if c[1] and
                    (want_dim is None or c[1][0] == want_dim)]
            m, base = (good or after)[0]
            return (m.group(0), float(m.group(1)), m.group(2),
                    base[0] if base else None, base[1] if base else None)

        before_start = max(0, idx - 40)
        before = []
        for m in _QUANTITY_RE.finditer(text[before_start: idx]):
            base = _to_base(float(m.group(1)), m.group(2))
            before.append((m, base))
        if before:
            good = [c for c in before if c[1] and
                    (want_dim is None or c[1][0] == want_dim)]
            # 回退场景下取离标签最近的一个，也就是最后一个。
            m, base = (good or before)[-1]
            return (m.group(0), float(m.group(1)), m.group(2),
                    base[0] if base else None, base[1] if base else None)

    for m in _QUANTITY_RE.finditer(text):
        base = _to_base(float(m.group(1)), m.group(2))
        if base and (want_dim is None or base[0] == want_dim):
            return m.group(0), float(m.group(1)), m.group(2), base[0], base[1]
    return None


def _parse_param_specs(raw_spec: str) -> list[dict]:
    """把 expected_value 解析成参数规格列表；单个对象/对象数组都兼容。"""
    data = json.loads(raw_spec)
    raw_specs = data if isinstance(data, list) else [data]

    specs = []
    for spec in raw_specs:
        if not isinstance(spec, dict):
            continue
        try:
            label = str(spec["label"]).strip()
            target = float(spec["value"])
            unit = str(spec["unit"]).strip()
            tolerance = float(spec.get("tolerance", 0.02))
        except (KeyError, TypeError, ValueError):
            continue
        if not label or not unit:
            continue
        specs.append({
            "label": label,
            "value": target,
            "unit": unit,
            "tolerance": tolerance,
        })
    return specs


def _check_one_param(q: dict, spec: dict) -> dict:
    """核对单个参数，返回可合并的明细结果。"""
    label = spec["label"]
    target = spec["value"]
    unit = spec["unit"]
    expected_text = f"{target:g} {unit}"

    target_base = _to_base(target, unit)
    if target_base is None:
        return {
            "label": label, "expected": expected_text, "found": "",
            "ok": False, "needs_review": True, "relative_deviation": None,
            "feedback": f"标准取值的单位「{unit}」无法识别，需校审人人工核对。",
        }

    found = _find_quantity(q["designer_input"], label, target_base[0])
    if found is None:
        return {
            "label": label, "expected": expected_text, "found": "",
            "ok": False, "needs_review": True, "relative_deviation": None,
            "feedback": f"计算书中未找到「{label}」的取值，需校审人核对是否漏项。",
        }

    shown, _value, found_unit, found_dim, found_in_base = found
    if found_dim is None:
        return {
            "label": label, "expected": expected_text, "found": shown,
            "ok": False, "needs_review": True, "relative_deviation": None,
            "feedback": f"「{label}」取值为 {shown}，单位无法识别，需校审人人工核对。",
        }
    if found_dim != target_base[0]:
        return {
            "label": label, "expected": expected_text, "found": shown,
            "ok": False, "needs_review": False, "relative_deviation": None,
            "feedback": f"「{label}」量纲不符：应为 {unit}，计算书写的是 {shown}。",
        }

    diff = abs(found_in_base - target_base[1])
    rel = diff / abs(target_base[1]) if target_base[1] else diff
    ok = rel <= spec["tolerance"]

    return {
        "label": label,
        "expected": expected_text,
        "found": shown,
        "ok": ok,
        "needs_review": False,
        "relative_deviation": round(rel, 4),
        "feedback": (
            f"「{label}」取值 {shown}，与标准值 {expected_text} 一致。"
            if ok else
            f"「{label}」取值 {shown}，与标准值 {expected_text} "
            f"偏差 {rel:.1%}，超出 ±{spec['tolerance']:.0%} 容差。"
        ),
    }


async def _run_param_track(questions: list[dict]) -> list[dict]:
    """
    规则路径：设计输入参数数值复算。纯规则、无 LLM，可解释、可复现。

    一个条目可以配置多个参数规格；得分按通过项数比例折算，任一项
    找不到/单位不认识时标记 needs_review，交由校审人确认。
    """
    results = []
    for q in questions:
        raw_spec = (q.get("expected_value") or "").strip()
        base = {
            "item_id": q["item_id"],
            "item_no": q["item_no"],
            "item_type": q["item_type"],
            "clause_tag": q.get("clause_tag", ""),
            "content": q.get("content", ""),
            "designer_input": q["designer_input"],
            "expected_value": raw_spec,
            "full_score": q["full_score"],
            "found_value": "",
        }

        try:
            specs = _parse_param_specs(raw_spec)
        except Exception:
            specs = []

        if not specs:
            results.append({
                **base, "score": 0, "needs_review": True,
                "ai_feedback": "该条目的标准取值未按数值规格配置，需校审人人工核对。",
            })
            continue

        checks = [_check_one_param(q, spec) for spec in specs]
        passed = sum(1 for c in checks if c["ok"])
        needs_review = any(c["needs_review"] for c in checks)
        score = int(round(q["full_score"] * passed / len(checks)))
        deviations = [c["relative_deviation"] for c in checks
                      if c["relative_deviation"] is not None]

        results.append({
            **base,
            "score": score,
            "needs_review": needs_review,
            "is_correct": passed == len(checks),
            "found_value": "；".join(c["found"] for c in checks if c["found"]),
            "relative_deviation": max(deviations) if deviations else None,
            "ai_feedback": "；".join(c["feedback"] for c in checks),
        })
    return results


# ── LLM 路径：计算过程语义评分 ───────────────────────────────

async def _review_one_calc(q: dict) -> dict:
    """校验单道计算过程题，两步流程：先 Think Tool 推理，再结构化评分。"""
    # 构造核查点描述文本
    check_criteria_text = "\n".join([
        f"  {i + 1}. [{sp['score']}分] {sp['desc']}"
        for i, sp in enumerate(q["check_criteria"])
    ]) or "  （无预设核查点，请综合评分）"
    # print("*"*80)
    # print(f'check_criteria_text: {check_criteria_text}')
    # print("*" * 80)
    designer_valuewer_text = q["designer_input"] or "（设计人员未作答）"
    # ── 第一步：Think Tool 推理分析 ───────────────────────────
    reasoning_trace = ""
    try:
        think_prompt = CALC_THINK_PROMPT.format(
            question_content=q["content"],
            check_criteria=check_criteria_text,
            designer_input=designer_valuewer_text,
        )
        think_llm = get_llm("calc_step", temperature=0)
        think_resp = await think_llm.ainvoke([HumanMessage(content=think_prompt)])
        reasoning_trace = _get_message_content(think_resp).strip()
        logger.debug("subjective_think.done", item_no=q.get("item_no"))
    except Exception as e:
        # 推理失败不影响主评分，降级为直接评分
        logger.warning("subjective_think.failed", error=str(e))
    # print(f'reasoning_trace: {reasoning_trace}')
    # print("*" * 80)
    # ── 第二步：结构化评分（附带推理结论）────────────────────
    think_context = (
        f"\n\n【校验前分析】\n{reasoning_trace}" if reasoning_trace else ""
    )
    review_prompt = CALC_REVIEW_PROMPT.format(
        question_content=q["content"],
        check_criteria=check_criteria_text,
        full_score=q["full_score"],
        designer_input=designer_valuewer_text,
    ) + think_context

    structured_llm = get_structured_llm("calc_step", CalcStepReviewResult)
    result: CalcStepReviewResult = await structured_llm.ainvoke([
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=review_prompt),
    ])
    # print(f'result: {result}')
    return {
        "item_id": q["item_id"],
        "item_no": q["item_no"],
        "item_type": "calc_process",
        "clause_tag": q.get("clause_tag", ""),
        "content": q.get("content", ""),
        "designer_input": q["designer_input"],
        "score": result.total_score,
        "full_score": result.full_score,
        "needs_review": result.confidence < 0.7,  # 低把握度标记校审人复核
        "confidence": result.confidence,
        "ai_feedback": result.overall_comment,
        "check_results": [p.model_dump() for p in result.check_results],
    }


async def _review_one_formula(q: dict) -> dict:
    """
    校验「单道公式与表格核查题」：交给大模型综合评估功能正确性 + 代码质量。

    参数 q：一道公式与表格核查题的「合并核查条目字典」（就是 6.4 load_questions_meta_node 产出的那种），
            本函数会读取它的下列键：
        q["item_id"]     核查条目 ID（str），原样写进校验结果，方便回填数据库
        q["item_no"]     条目号（int）
        q["content"]         核查条目（str），喂给 LLM 当评分依据
        q["designer_input"]  设计人员提交的代码（str）
        q["expected_value"]  标准取值（str）：这道题的「满分参考实现」，给 LLM 当对照标杆
        q["full_score"]      该题满分（int）
        q["clause_tag"]   规范条文标签（str，可能缺省，用 .get 兜底）
    返回：一道公式与表格核查题的校验结果字典（含 score / confidence / needs_review / quality_feedback 等）。
    """
    designer_formula = q["designer_input"]  # 取出设计人员代码
    reference_solution = q.get("expected_value", "") or ""  # 取出参考实现（缺省给空串）

    # 交给大模型评分：返回（逐条评语, 得分, 把握度）三元组
    feedback, score, confidence = await _llm_formula_review(
        question_content=q["content"],  # 核查条目
        designer_formula=designer_formula,  # 设计人员代码
        full_score=q["full_score"],  # 该题满分（评分上限）
        reference_solution=reference_solution,  # 参考实现（对照标杆）
    )
    # print(f'feedback: {feedback}')
    # print(f'score: {score}')
    # print(f'confidence: {confidence}')
    # ── 组装校验结果字典返回 ───────────────────────────────────
    return {
        "item_id": q["item_id"],  # 核查条目 ID
        "item_no": q["item_no"],  # 条目号
        "item_type": "formula_table",  # 题型固定 code
        "clause_tag": q.get("clause_tag", ""),  # 规范条文（缺省空串）
        "content": q.get("content", ""),  # 核查条目（缺省空串）
        "designer_input": designer_formula,  # 设计人员代码
        "score": score,  # 本条最终得分（0~full_score）
        "full_score": q["full_score"],  # 本条满分
        "confidence": confidence,  # LLM 评分把握度（0~1）
        "needs_review": confidence < 0.7,  # 把握度低于 0.7 → 标记校审人复核
        "quality_feedback": feedback,  # LLM 逐条评语（list[str]，下游会用到）
        "ai_feedback": "\n".join(feedback),  # 评语拼成单个字符串，方便展示
    }


async def _llm_formula_review(
        question_content: str,  # 核查条目
        designer_formula: str,  # 设计人员代码
        full_score: int,  # 该题满分（评分上限）
        reference_solution: str = "",  # 参考实现（默认空串）
) -> tuple[list[str], int, float]:
    """
    大模型综合评估代码：功能正确性 + 代码质量。

    返回一个三元组 (feedback, score, confidence)：
        feedback：  list[str]，逐条评语（功能正确性 + 四个质量维度）
        score：     int，得分，范围 0 ~ full_score
        confidence：float，LLM 自报的评分把握度，范围 0 ~ 1（越不确定越低）
    """
    # 用模板拼出完整 Prompt（把核查条目 / 参考实现 / 设计人员代码 / 满分填进去）
    prompt = FORMULA_REVIEW_PROMPT.format(
        question=question_content,  # {question}
        reference_solution=reference_solution or "（无参考实现，仅按代码本身评估）",  # {reference_solution}，没有就填兜底语
        code=designer_formula or "（未提交代码）",  # {code}，没提交就填兜底语
        full_score=full_score,  # {full_score}：满分制
    )

    llm = get_llm("calc_formula")  # 从 llm_factory 取「代码评估」用的模型实例
    response = await llm.ainvoke([  # 异步调用大模型
        SystemMessage(content=SYSTEM_PROMPT),  # 系统提示（统一人设/规则）
        HumanMessage(content=prompt),  # 把上面拼好的 Prompt 作为用户消息
    ])

    # 取出回复纯文本，并去掉模型可能多带的 ```json 代码围栏，方便 json.loads
    # print(f'_get_message_content(response)--》{_get_message_content(response)}')
    raw = _get_message_content(response).strip().replace("```json", "").replace("```", "").strip()
    try:  # 解析可能失败，包 try
        data = json.loads(raw)  # 把回复解析成字典
        feedback = data.get("feedback", [])  # 取逐条评语列表（缺省空列表）
        if not isinstance(feedback, list):
            feedback = [str(feedback)]
        score = max(0, min(int(data.get("score", 0)), full_score))  # 取分数，夹在 0~满分
        confidence = max(0.0, min(float(data.get("confidence", 0)), 1.0))  # 取把握度，夹在 0~1
    except Exception:  # 模型没返回合法 JSON
        # JSON 解析失败时的降级：不崩，给 0 分 + 把握度 0（→ 必复核）+ 提示人工
        feedback = ["代码评估结果解析失败，请校审人人工复核"]
        score = 0
        confidence = 0.0

    return feedback, score, confidence  # 返回（评语列表, 得分, 把握度）


LLM_CONCURRENCY = 3


def _llm_failure_result(q: dict, _error: Exception) -> dict:
    """单条 LLM 校验失败时的降级结果：不阻断整批，交校审人人工复核。"""
    base = {
        "item_id": q["item_id"],
        "item_no": q["item_no"],
        "item_type": q["item_type"],
        "clause_tag": q.get("clause_tag", ""),
        "content": q.get("content", ""),
        "designer_input": q["designer_input"],
        "score": 0,
        "full_score": q["full_score"],
        "needs_review": True,
        "confidence": 0.0,
    }
    if q.get("item_type") == "formula_table":
        return {
            **base,
            "quality_feedback": [],
            "ai_feedback": "AI 公式/表格核查失败，已标记需校审人人工校验",
        }
    return {
        **base,
        "check_results": [],
        "ai_feedback": "AI 评分失败，已标记需校审人人工校验",
    }


async def _run_llm_track(questions: list[dict]) -> list[dict]:
    """
    统一 LLM 路径：按 item_type 选择 prompt，所有条目共用一个并发池。

    之前 calc_process 按 3 条一组、formula_table 顺序跑，实际是两个互不相干的
    小队列；现在统一用一个 Semaphore 控制并发，限流/超时/降级只维护一套。
    """
    if not questions:
        return []

    semaphore = asyncio.Semaphore(LLM_CONCURRENCY)

    async def _guarded(q: dict) -> dict:
        async with semaphore:
            try:
                if q.get("item_type") == "formula_table":
                    return await _review_one_formula(q)
                return await _review_one_calc(q)
            except Exception as e:
                logger.warning(
                    "llm_track.item_failed",
                    item_id=q.get("item_id"),
                    item_type=q.get("item_type"),
                    error=str(e),
                )
                return _llm_failure_result(q, e)

    results = await asyncio.gather(*(_guarded(q) for q in questions))
    results.sort(key=lambda x: x.get("item_no", 0))
    return results


# ──────────────────────────────────────────────────────────────
# 节点3：run_checks_by_type — 按题型分流校验
# ──────────────────────────────────────────────────────────────

async def run_checks_by_type_node(state: CalcState) -> dict:
    """
    按题型分流校验，而不是三道独立校验交叉投票：

        input_param   → 规则路径（单位换算 + 数值容差）
        calc_process  → 统一 LLM 池，分步评分
        formula_table → 统一 LLM 池，一致性核查

    一条章节只会落到一种评法，不存在“同一条目被三道校验各判一次”。
    规则路径和 LLM 路径并发启动；LLM 路径内部再用 Semaphore 控制并发，
    单条失败只降级该条，不阻断整批。
    """
    questions = state["parsed_items"]
    param_qs = [q for q in questions if q["item_type"] == "input_param"]
    llm_qs = [q for q in questions if q["item_type"] in ("calc_process", "formula_table")]
    logger.info(
        "checks_by_type.start",
        input_param=len(param_qs),
        calc_process=sum(1 for q in llm_qs if q["item_type"] == "calc_process"),
        formula_table=sum(1 for q in llm_qs if q["item_type"] == "formula_table"),
    )

    param_results, llm_results = await asyncio.gather(
        _run_param_track(param_qs),
        _run_llm_track(llm_qs),
        return_exceptions=True,
    )

    if isinstance(param_results, Exception):
        logger.error("checks_by_type.rule_failed", error=str(param_results))
        param_results = []
    if isinstance(llm_results, Exception):
        logger.error("checks_by_type.llm_failed", error=str(llm_results))
        llm_results = []

    calc_results = [r for r in llm_results if r.get("item_type") == "calc_process"]
    formula_results = [r for r in llm_results if r.get("item_type") == "formula_table"]

    logger.info(
        "checks_by_type.done",
        input_param_done=len(param_results),
        calc_process_done=len(calc_results),
        formula_table_done=len(formula_results),
    )

    return {
        "param_results": param_results,
        "calc_results": calc_results,
        "formula_results": formula_results,
    }


# ──────────────────────────────────────────────────────────────
# 节点4：aggregate_results — 汇总预校验结果
# ──────────────────────────────────────────────────────────────

async def aggregate_results_node(state: CalcState) -> dict:
    """
    合并按题型分流的校验结果，按条目号排序，计算总分和需复核题数。

    pre_review_summary 是后续 HitL 展示给校审人的核心数据结构。
    """
    all_results = (
            state.get("param_results", [])
            + state.get("calc_results", [])
            + state.get("formula_results", [])
    )
    # 某类校验整体失败时，对应条目会缺席——补占位结果，保证满分口径 = 计算书总分，
    # 避免“AI 失败反而让分母变小、得分率虚高”，并由校审人人工补评。
    evaluated_ids = {r.get("item_id") for r in all_results}
    for q in state.get("parsed_items", []):
        if q.get("item_id") in evaluated_ids:
            continue
        all_results.append({
            "item_id":         q.get("item_id"),
            "item_no":         q.get("item_no"),
            "item_type":       q.get("item_type"),
            "designer_input": q.get("designer_input", ""),
            "expected_value":  q.get("expected_value", ""),
            "score":           0,
            "full_score":      q.get("full_score", 0),
            "ai_feedback":     "该条目所属校验类型失败，未自动评分，需校审人人工复核。",
            "reviewer_comment": "",
            "needs_review":    True,
            "track_failed":    True,
            "check_results":   [],
            "quality_feedback": [],
        })
    all_results.sort(key=lambda x: x.get("item_no", 0))
    print(f'all_results: {all_results}')
    print("*" * 80)
    total_score = sum(r.get("score", 0) for r in all_results)
    full_score = sum(r.get("full_score", 0) for r in all_results)
    score_rate = round(total_score / full_score, 4) if full_score > 0 else 0.0
    needs_review_count = sum(1 for r in all_results if r.get("needs_review", False))

    summary = {
        "total_score": total_score,
        "full_score": full_score,
        "score_rate": score_rate,
        "needs_review_count": needs_review_count,
        "by_question": all_results,
    }

    logger.info(
        "aggregate_results.done",
        total_score=total_score, full_score=full_score,
        score_rate=score_rate, needs_review=needs_review_count,
    )

    return {"pre_review_summary": summary}


# ──────────────────────────────────────────────────────────────
# 节点5：analyze_issue_tags — 知识高频问题分析
# ──────────────────────────────────────────────────────────────

async def analyze_issue_tags_node(state: CalcState) -> dict:
    """
    分析设计人员知识高频问题。
    """
    all_results = state.get("pre_review_summary", {}).get("by_question", [])

    # print(f'all_results: {all_results}')
    # print("*"*80)
    # 收集失分题（得分 < 满分）；校验失败的占位条目不参与高频问题画像
    wrong_questions = [
        r for r in all_results
        if r.get("score", 0) < r.get("full_score", 1) and not r.get("track_failed")
    ]

    if not wrong_questions:
        logger.info("analyze_issue_tags.no_wrong_questions", submission_id=state["submission_id"])
        return {
            "issue_tags": [],
            "issue_tags_summary": "本次计算书全部答对，表现优秀！",
        }

    # ── 路径2：全量失分题交 LLM（同时生成 suggestion 和 summary）
    llm_weak_points: list[dict] = []
    llm_summary = ""
    wrong_desc = "\n".join([
        f"第{r['item_no']}题（{r['item_type']}，{r['score']}/{r['full_score']}分）："
        f"\n  核查条目：{r.get('content')}"
        f"\n  AI反馈：{r.get('ai_feedback')}"
        for r in wrong_questions
    ])

    prompt = ISSUE_TAGS_ANALYSIS_PROMPT.format(wrong_questions=wrong_desc)
    structured_llm = get_structured_llm("calc_step", IssueTagReport)

    try:
        report: IssueTagReport = await structured_llm.ainvoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        llm_weak_points = [wp.model_dump() for wp in report.issue_tags]
        llm_summary = report.overall_summary
    except Exception as e:
        logger.warning("analyze_issue_tags.llm_failed", error=str(e))
        llm_summary = "高频问题分析失败，请校审人根据不通过条目情况人工判断。"
    # print("*"*80)
    # print(f'llm_weak_points-->{llm_weak_points}')
    # print("*" * 80)
    # print(f'llm_summary-->{llm_summary}')

    # 按 hit_count 降序排列（最薄弱的规范条文排在前面）
    llm_weak_points.sort(key=lambda x: x.get("hit_count", 0), reverse=True)

    logger.info(
        "analyze_issue_tags.done",
        weak_count=len(llm_weak_points),
    )

    return {
        "issue_tags": llm_weak_points,
        "issue_tags_summary": llm_summary or "已完成高频问题分析，请查看详情。",
    }


# ──────────────────────────────────────────────────────────────
# 节点6：notify_reviewer — 通知校审人，更新提交状态
# ──────────────────────────────────────────────────────────────

async def notify_reviewer_node(state: CalcState) -> dict:
    """
    将提交状态推进到 pending_review，等待校审人确认。

    职责：
        1. 更新 calc_submissions.status = 'pending_review'
        2. 记录日志
    """
    async with AsyncSessionLocal() as session:
        async with session.begin():
            await session.execute(
                text("""
                    UPDATE calc_submissions
                    SET status = 'pending_review', updated_at = NOW()
                    WHERE id = :submission_id
                """),
                {"submission_id": state["submission_id"]},
            )

    logger.info("notify_reviewer.done", submission_id=state["submission_id"])
    return {"reviewer_notified": True}


# ──────────────────────────────────────────────────────────────
# 节点7：reviewer_review — Human-in-the-Loop 暂停点
# ──────────────────────────────────────────────────────────────

async def reviewer_review_node(state: CalcState) -> dict:
    """
    Human-in-the-Loop 核心节点。

    interrupt(display_data) 做两件事：
        1. 把 display_data 暴露给外部（校审人可通过 GET 接口读取）
        2. 冻结图执行，State 自动保存到 MemorySaver

    图在此暂停，直到校审人通过 POST /confirm 传入 Command(resume=decision) 恢复。
    恢复后，interrupt() 的返回值就是 decision（reviewer_decision 字段）。
    """
    display_data = {
        "submission_id": state["submission_id"],
        "designer_id": state["designer_id"],
        "pre_review_summary": state.get("pre_review_summary", {}),
        "issue_tags": state.get("issue_tags", []),
        "issue_tags_summary": state.get("issue_tags_summary", ""),
        "message": "请检查 AI 预校验结果和知识高频问题分析，确认无误后点击发布。",
    }

    # interrupt() 在此暂停图执行
    reviewer_decision = interrupt(display_data)

    logger.info(
        "reviewer_review.resumed",
        submission_id=state["submission_id"],
        action=reviewer_decision.get("action", "unknown"),
    )

    return {"reviewer_decision": reviewer_decision}


# backend/agents/calc/nodes.py（接 6.9）

# ──────────────────────────────────────────────────────────────
# 节点8：apply_reviewer_decision — 合并校审人修改
# ──────────────────────────────────────────────────────────────

async def apply_reviewer_decision_node(state: CalcState) -> dict:
    """
    将校审人决策合并到校验结果中。

    approve：直接把 AI 分数作为最终分数
    modify： 按 modifications 列表覆盖指定核查条目的得分和评语
    """
    decision = state.get("reviewer_decision", {})
    action = decision.get("action", "approve")
    modifications = decision.get("modifications", [])

    # 取 pre_review_summary 中的完整核查条目列表作为基础
    all_results = list(state.get("pre_review_summary", {}).get("by_question", []))

    # 每道题先用 AI 分数初始化 final_score
    for r in all_results:
        r["final_score"] = r.get("score", 0)

    # modify 时，按 item_id 找到对应核查条目，覆盖分数和评语
    if action == "modify" and modifications:
        id_to_idx = {r["item_id"]: i for i, r in enumerate(all_results)}
        # print(f'id_to_idx: {id_to_idx}')
        for mod in modifications:
            qid = mod.get("item_id")
            if qid in id_to_idx:
                idx = id_to_idx[qid]
                # print(f'idx: {idx}')
                if "new_score" in mod:
                    all_results[idx]["reviewer_score"] = mod["new_score"]
                    all_results[idx]["final_score"] = mod["new_score"]  # 校审人分覆盖 AI 分
                if "comment" in mod:
                    all_results[idx]["reviewer_comment"] = mod["comment"]
                all_results[idx]["reviewed_by"] = decision.get("reviewer_id", "")
    # print(f'all_results: {all_results}')
    logger.info(
        "apply_reviewer_decision.done",
        action=action,
        modifications_count=len(modifications),
    )

    return {"final_results": all_results}


# ──────────────────────────────────────────────────────────────
# 节点9：publish_results — 发布校验结果
# ──────────────────────────────────────────────────────────────

async def publish_results_node(state: CalcState) -> dict:
    """
    将最终校验结果写入数据库，发布给设计人员。

    写入逻辑：
        calc_reviews  ── 先删后插（幂等），每道题一行
        calc_submissions ── 更新 status='published' + issue_tags JSON
    """
    final_results = state.get("final_results", [])
    submission_id = state["submission_id"]
    reviewer_id = state.get("reviewer_decision", {}).get("reviewer_id", "") or None
    issue_tags = state.get("issue_tags", [])

    async with AsyncSessionLocal() as session:
        async with session.begin():
            # ── 逐条写入 calc_reviews ─────────────────────────
            for r in final_results:
                # 先删后插：避免重复发布时产生重复记录
                await session.execute(
                    text("""
                        DELETE FROM calc_reviews
                        WHERE submission_id = :submission_id
                          AND item_id   = :item_id
                    """),
                    {"submission_id": submission_id, "item_id": r["item_id"]},
                )
                await session.execute(
                    text("""
                        INSERT INTO calc_reviews (
                            id, submission_id, item_id, item_type,
                            clause_tag, designer_input,
                            ai_score, ai_feedback, ai_raw_result,
                            reviewer_score, reviewer_comment, final_score,
                            needs_review, reviewed_by, reviewed_at
                        ) VALUES (
                            :id, :submission_id, :item_id, :item_type,
                            :clause_tag, :designer_input,
                            :ai_score, :ai_feedback, :ai_raw_result,
                            :reviewer_score, :reviewer_comment, :final_score,
                            :needs_review, :reviewed_by, NOW()
                        )
                    """),
                    {
                        "id": str(uuid.uuid4()),
                        "submission_id": submission_id,
                        "item_id": r["item_id"],
                        "item_type": r["item_type"],
                        "clause_tag": r.get("clause_tag", ""),
                        "designer_input": r.get("designer_input", ""),
                        "ai_score": r.get("score", 0),
                        "ai_feedback": r.get("ai_feedback", ""),
                        "ai_raw_result": json.dumps(r),  # 完整原始结果存 JSON
                        "reviewer_score": r.get("reviewer_score"),  # None 表示未修改
                        "reviewer_comment": r.get("reviewer_comment"),
                        "final_score": r.get("final_score", r.get("score", 0)),
                        "needs_review": r.get("needs_review", False),
                        "reviewed_by": reviewer_id,
                    },
                )

            # ── 更新提交状态为已发布 ─────────────────────────
            await session.execute(
                text("""
                    UPDATE calc_submissions
                    SET status               = 'published',
                        published_at         = NOW(),
                        updated_at           = NOW(),
                        issue_tags          = :issue_tags,
                        issue_tags_summary  = :issue_tags_summary
                    WHERE id = :submission_id
                """),
                {
                    "submission_id": submission_id,
                    "issue_tags": json.dumps(issue_tags),
                    "issue_tags_summary": state.get("issue_tags_summary", ""),
                },
            )

    total_final = sum(r.get("final_score", 0) for r in final_results)
    full_score = sum(r.get("full_score", 0) for r in final_results)

    logger.info(
        "publish_results.done",
        submission_id=submission_id,
        final_score=total_final,
        weak_points_count=len(issue_tags),
    )

    # structured_output 供 API 层直接返回给校审人确认接口
    return {
        "published": True,
        "structured_output": {
            "submission_id": submission_id,
            "final_score": total_final,
            "full_score": full_score,
            "score_rate": round(total_final / full_score, 4) if full_score else 0,
            "issue_tags": issue_tags,
            "issue_tags_summary": state.get("issue_tags_summary", ""),
            "published": True,
        },
    }


if __name__ == '__main__':
    from backend.core.logger import configure_logging

    configure_logging()
    import asyncio


    # print(_normalize_answer("a"))
    # print(_normalize_answer("CB,a"))
    # print(_normalize_answer("D,B,C"))
    # async def main():
    #     # 解析word文档
    #     state = {"calc_book_id":"e0000001-0000-0000-0000-000000000001","doc_file_path": "./designer_input.docx"}
    #     result1 = await parse_word_node(state)
    #     # print(result1)
    #     state.update(result1)
    #     # 加载原始计算书信息并且合并设计人员提交文件
    #     result2 = await load_questions_meta_node(state)
    #     # print(result2)
    #     # result3 = await _run_param_track(result2["parsed_items"])
    #     # print(result3)
    #     # subject_question = result2["parsed_items"][3]
    #     # code_question = result2["parsed_items"][4]
    #     # print(f'code_question: {code_question}')
    #     # result4 = await _review_one_calc(q=subject_question)
    #     # result4 = await _run_llm_track([subject_question,subject_question,subject_question])
    #     # print(result4)
    #     # result5  = await _review_one_formula(q=code_question)
    #     # result6  = await _run_llm_track([code_question])
    #     # print(f"result6: {result6}")
    #     state.update(result2)
    #     # 按题型分流校验计算书
    #     result3 = await run_checks_by_type_node(state)
    #     # print(f'result3: {result3.keys()}')
    #     # print(f'result3["param_results"]: {result3["param_results"]}')
    #     # print(f'result3["calc_results"]: {result3["calc_results"]}')
    #     state.update(result3)
    #     result4 = await aggregate_results_node(state)
    #     # print(result4)
    #     state.update(result4)
    #     result5 = await analyze_issue_tags_node(state)
    #     print(f'result5-->{result5}')
    #
    # asyncio.run(main())
    # async def a_test():
    #     # 公共核查条目数据（simulate pre_review_summary.by_question）
    #     BY_QUESTION = [
    #         {
    #             "item_id": "q-001", "item_type": "calc_process",
    #             "score": 7, "full_score": 10,
    #             "ai_feedback": "基本正确", "designer_input": "取值A",
    #         },
    #         {
    #             "item_id": "q-002", "item_type": "calc_process",
    #             "score": 5, "full_score": 10,
    #             "ai_feedback": "取值不完整", "designer_input": "取值B",
    #         },
    #     ]
    #
    #     async def atest_apply_approve():
    #         """approve：final_score 直接用 AI score，reviewer_score 不存在"""
    #         print("\n" + "=" * 55)
    #         print("【apply_reviewer_decision_node】用例① approve")
    #         print("=" * 55)
    #
    #         import copy
    #         state = {
    #             "reviewer_decision": {
    #                 "action": "approve",
    #                 "modifications": [],
    #                 "reviewer_id": "reviewer-001",
    #             },
    #             "pre_review_summary": {"by_question": copy.deepcopy(BY_QUESTION)},
    #         }
    #         r = await apply_reviewer_decision_node(state)
    #         results = r["final_results"]
    #         print(results)
    #         print("✅ approve 用例通过")
    #     async def atest_apply_modify_single():
    #         """modify 单题：只改 q-002，q-001 保持 AI 分"""
    #         print("\n" + "=" * 55)
    #         print("【apply_reviewer_decision_node】用例② modify 单题")
    #         print("=" * 55)
    #
    #         import copy
    #         state = {
    #             "reviewer_decision": {
    #                 "action": "modify",
    #                 "modifications": [
    #                     {
    #                         "item_id": "q-002",
    #                         "new_score": 8,
    #                         "comment": "逻辑正确，扣分过严，调高至8分",
    #                     }
    #                 ],
    #                 "reviewer_id": "reviewer-001",
    #             },
    #             "pre_review_summary": {"by_question": copy.deepcopy(BY_QUESTION)},
    #         }
    #         r = await apply_reviewer_decision_node(state)
    #         print(r["final_results"])
    #         results = {x["item_id"]: x for x in r["final_results"]}
    #         print("✅ modify 单题用例通过")
    #
    #     # await atest_apply_approve()
    #     print("*"*50)
    #     await atest_apply_modify_single()
    #
    # asyncio.run(a_test())
    async def atest_publish_results():
        print("\n" + "=" * 55)
        print("【publish_results_node】真实 PostgreSQL 写入验证")
        print("=" * 55)

        import uuid
        from sqlalchemy import text
        from backend.dependencies import AsyncSessionLocal

        test_sub_id = str(uuid.uuid4())

        # ── 1. 准备：查真实 item_id + 插测试 submission ──────
        async with AsyncSessionLocal() as session:
            async with session.begin():
                # 从 questions 表取一条真实 item_id（避免 FK 报错）
                row = await session.execute(
                    text("SELECT id FROM check_items LIMIT 1")
                )
                real_qid = str(row.scalar())

        #         # 插入测试 submission（calc_book_id/designer_id 不传，允许 NULL）
        #         await session.execute(
        #             text("""
        #                 INSERT INTO calc_submissions
        #                     (id, tenant_id, source, status)
        #                 VALUES
        #                     (:id, 'tenant_default', 'docx', 'pending_review')
        #             """),
        #             {"id": test_sub_id},
        #         )
        # print(f"测试 submission_id : {test_sub_id}")
        # print(f"真实 item_id   : {real_qid}")

        # ── 2. 构造 state（模拟 apply_reviewer_decision_node 的输出）
        state = {
            "submission_id": "163c8aad-87be-4695-88ec-bf798a91f84e",
            "final_results": [
                {
                    "item_id": real_qid,
                    "item_type": "calc_process",
                    "score": 7,  # AI 分
                    "final_score": 8,  # 校审人修改后
                    "full_score": 10,
                    "ai_feedback": "基本正确，表述不完整",
                    "designer_input": "递归是函数调用自身的过程",
                    "clause_tag": "递归算法",
                    "reviewer_score": 8,
                    "reviewer_comment": "核心概念正确，调高至8分",
                    "needs_review": False,
                },
            ],
            # reviewer_id 为空字符串 → or None → reviewed_by 写 NULL，跳过 FK 检查
            "reviewer_decision": {"action": "modify", "reviewer_id": ""},
            "issue_tags": ["递归算法", "时间复杂度分析"],
            "issue_tags_summary": "设计人员对递归理解薄弱，建议补充练习",
        }

        # ── 3. 执行节点 ────────────────────────────────────────
        result = await publish_results_node(state)
        print(f'result-->{result}')

        #
        # # ── 7. 清理测试数据（calc_reviews 通过 ON DELETE CASCADE 自动删除）
        # async with AsyncSessionLocal() as session:
        #     async with session.begin():
        #         await session.execute(
        #             text("DELETE FROM calc_submissions WHERE id = :id"),
        #             {"id": test_sub_id},
        #         )
        # print("测试数据已清理")
        # print("✅ publish_results_node 测试通过")


    asyncio.run(atest_publish_results())
