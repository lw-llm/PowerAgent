# backend/agents/review/nodes.py
# 设计文件校审 Agent 的 8 个节点

import asyncio
import json
import os

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from sqlalchemy import text

from backend.agents.review.state import (
    ReviewState, DesignDocStructured, DimensionScore, IssueList, ReviewSummary,
)
from backend.agents.review.prompts import (
    SYSTEM_PROMPT, EXTRACT_STRUCTURED_PROMPT, DIMENSION_REVIEW_PROMPTS,
    DIAGNOSE_ISSUES_PROMPT, GENERATE_SUMMARY_PROMPT, DIAGNOSE_THINK_PROMPT,
)
from backend.core.llm_factory import get_structured_llm, get_llm
from backend.core.logger import get_logger
from backend.dependencies import AsyncSessionLocal

logger = get_logger(__name__)


# ── 六维度定义（名称 / 权重 / 校审侧重）。权重之和 = 1.0 ──
SIX_DIMENSIONS = [
    {"key": "compliance",      "name": "规范符合性",  "weight": 0.30,
     "focus": "引用标准是否现行有效、GB 与 GB/T 是否混用、强制性条文是否逐条落实"},
    {"key": "consistency",     "name": "计算与参数自洽", "weight": 0.25,
     "focus": "负荷/短路电流/导体截面/保护定值在正文、计算书、设备表、图纸间是否一致，量纲是否统一"},
    {"key": "equipment",       "name": "设备选型",    "weight": 0.15,
     "focus": "设备电压/容量/开断能力/防护等级是否与计算结果匹配，裕度是否合理，型号是否可采购"},
    {"key": "drawing_text",    "name": "图文一致",    "weight": 0.15,
     "focus": "设备数量与图纸/材料表是否一致，图号是否连续可追溯，正文引用图纸是否在清单中"},
    {"key": "constructability","name": "可施工性",    "weight": 0.10,
     "focus": "安装方式、接线、接地、预留孔洞与通道是否交代清楚，交接界面是否明确"},
    {"key": "completeness",    "name": "交付完整性",  "weight": 0.05,
     "focus": "封面/目录/说明/计算书/设备表/图纸清单/签署栏是否齐全，版本与日期是否清楚"},
]


# ── 节点①②：本地模式空跑（对齐结构 / 预留对象存储扩展点）──
async def upload_to_minio_node(state: ReviewState) -> dict:
    """文件已在本地，无需上传对象存储，直接跳过。"""
    logger.info("upload_to_minio.skip", review_id=state["review_id"], reason="local_mode")
    return {}


async def download_pdf_node(state: ReviewState) -> dict:
    """文件已在 doc_local_path，无需下载，直接跳过。"""
    logger.info("download_pdf.skip", review_id=state["review_id"], reason="local_file_exists")
    return {}


# ── 节点③：extract_text —— PDF 文本提取（双栏处理 + 线程池）──
def _sync_extract_text(pdf_path: str) -> dict:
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


async def extract_text_node(state: ReviewState) -> dict:
    """异步节点：线程池跑同步解析，避免阻塞事件循环。"""
    pdf_path = state["doc_local_path"]
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, _sync_extract_text, pdf_path)
        raw_text, page_count = result["raw_text"], result["page_count"]
        if len(raw_text.strip()) < 200:               # 疑似扫描件：提示走 OCR 通道
            logger.warning("extract_text.text_too_short", text_length=len(raw_text.strip()))
        logger.info("extract_text.done", page_count=page_count, text_length=len(raw_text))
        return {"raw_text": raw_text, "page_count": page_count}
    except Exception as e:
        logger.error("extract_text.failed", error=str(e))
        raise


# ── 节点④：extract_structured —— LLM 结构化提取 ──
async def extract_structured_node(state: ReviewState) -> dict:
    """用 LLM Function Calling 把设计文件提取成结构化对象。"""
    raw_text = state["raw_text"]
    text_for_llm = raw_text[:4000] if len(raw_text) > 4000 else raw_text   # 超长截断
    prompt = EXTRACT_STRUCTURED_PROMPT.format(doc_text=text_for_llm)
    structured_llm = get_structured_llm("review", DesignDocStructured)
    structured_dict = None
    for attempt in range(2):                           # 结构化输出偶发返回 None → 判空+重试
        try:
            result = await structured_llm.ainvoke([
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=prompt),
            ])
            if result is None:
                raise ValueError("structured output returned None")
            structured_dict = result.model_dump()
            break
        except Exception as e:
            if attempt == 0:
                logger.warning("extract_structured.retry", error=str(e))
                await asyncio.sleep(1)
            else:
                logger.warning("extract_structured.failed", error=str(e))
    if structured_dict is None:
        structured_dict = DesignDocStructured(project_name="未能提取").model_dump()   # 降级空结构
    logger.info("extract_structured.done",
                project=structured_dict.get("project_name", ""),
                sections_count=len(structured_dict.get("sections", []))
                )
    return {"structured": structured_dict}


# ── 节点⑤：run_six_dimensions —— 六维度并行评审 ──
async def run_six_dimensions_node(state: ReviewState) -> dict:
    """六维度并行评审：asyncio.gather 同时评，算加权综合分。"""
    raw_text   = state["raw_text"]
    structured = state.get("structured") or {}
    structured_summary = _build_structured_summary(structured)

    async def review_one_dimension(dim: dict) -> dict:
        prompt_template = DIMENSION_REVIEW_PROMPTS.get(dim["key"], "")
        if not prompt_template:
            return _empty_dimension_score(dim)
        prompt = prompt_template.format(
            doc_text=raw_text[:3000], structured_summary=structured_summary, focus=dim["focus"],
        )
        for attempt in range(2):                      # 最多 2 次尝试
            try:
                structured_llm = get_structured_llm("review", DimensionScore)
                result: DimensionScore = await structured_llm.ainvoke([
                    SystemMessage(content=SYSTEM_PROMPT),
                    HumanMessage(content=prompt),
                ])
                if result is None:
                    raise ValueError("dimension score returned None")
                d = result.model_dump()
                d["dimension"], d["weight"], d["key"] = dim["name"], dim["weight"], dim["key"]
                return d
            except Exception as e:
                if attempt == 0:
                    logger.warning("six_dimensions.dimension_retry", dimension=dim["name"], error=str(e))
                    await asyncio.sleep(1)
                else:
                    logger.warning("six_dimensions.dimension_failed", dimension=dim["name"], error=str(e))
                    return _empty_dimension_score(dim)

    tasks = [review_one_dimension(dim) for dim in SIX_DIMENSIONS]
    dimension_scores = await asyncio.gather(*tasks)              # 并行
    weighted_score = sum(d["score"] * d["weight"] for d in dimension_scores)
    logger.info("six_dimensions.done", weighted_score=round(weighted_score, 2),
                scores={d["key"]: d["score"] for d in dimension_scores})
    return {"dimension_scores": list(dimension_scores), "weighted_score": round(weighted_score, 2)}


def _build_structured_summary(structured: dict) -> str:
    """把结构化数据浓缩成几行摘要，供评审使用（省 token）。"""
    lines = []
    if structured.get("project_name"):
        lines.append(f"工程名称：{structured['project_name']}")
    if structured.get("doc_title"):
        lines.append(f"文件名称：{structured['doc_title']}")
    if structured.get("voltage_level"):
        lines.append(f"电压等级：{structured['voltage_level']}")
    if structured.get("design_stage"):
        lines.append(f"设计阶段：{structured['design_stage']}｜专业卷册：{structured.get('discipline', '')}")
    if structured.get("sections"):
        sec_titles = [f"{s.get('section_no', '')} {s.get('title', '')}".strip()
                      for s in structured["sections"][:6]]
        lines.append(f"章节数：{len(structured['sections'])}（{'；'.join(sec_titles)}）")
    if structured.get("equipment"):
        lines.append(f"设备表条目：{len(structured['equipment'])} 条")
    if structured.get("drawings"):
        lines.append(f"图纸清单：{len(structured['drawings'])} 张")
    if structured.get("standards_cited"):
        lines.append(f"引用标准：{', '.join(structured['standards_cited'][:8])}")
    if structured.get("calc_refs"):
        lines.append(f"引用计算书：{', '.join(structured['calc_refs'][:5])}")
    return "\n".join(lines) if lines else "（结构化提取失败，请基于原文评审）"


def _empty_dimension_score(dim: dict) -> dict:
    """维度评审失败时的降级结果。"""
    return {"key": dim["key"], "dimension": dim["name"], "score": 50, "weight": dim["weight"],
            "issues": ["该维度评审失败，建议人工复核"], "suggestions": []}


# ── 节点⑥：diagnose_issues —— 逐条校审意见 ──
async def diagnose_issues_node(state: ReviewState) -> dict:
    """汇总维度问题 → Think 前置推理 → 结构化生成意见清单 → 按优先级排序。"""
    dimension_scores = state.get("dimension_scores", [])
    raw_text         = state["raw_text"]
    structured       = state.get("structured") or {}

    all_raw_issues = []
    for dim in dimension_scores:
        for issue_text in dim.get("issues", []):
            all_raw_issues.append(f"[{dim['dimension']}] {issue_text}")
    raw_issues_text = "\n".join(f"- {i}" for i in all_raw_issues) or "（暂无）"

    reasoning_trace = ""                              # Think 前置推理（可失败）
    try:
        dimension_scores_summary = "\n".join(
            f"- {d['dimension']}：{d['score']} 分 — 问题：{', '.join(d.get('issues', [])[:2])}"
            for d in dimension_scores
        )
        think_prompt = DIAGNOSE_THINK_PROMPT.format(
            dimension_scores_summary=dimension_scores_summary, raw_issues=raw_issues_text)
        think_llm = get_llm("review", temperature=0)
        think_resp = await think_llm.ainvoke([HumanMessage(content=think_prompt)])
        reasoning_trace = (
            think_resp.text if hasattr(think_resp, "text") and not callable(think_resp.text)
            else str(think_resp.content)
        ).strip()
    except Exception as e:
        logger.warning("diagnose_think.failed", error=str(e))

    think_context = f"\n\n【校审前宏观判断】\n{reasoning_trace}" if reasoning_trace else ""

    prompt = DIAGNOSE_ISSUES_PROMPT.format(
        doc_text=raw_text[:3000],
        structured_summary=_build_structured_summary(structured),
        raw_issues=raw_issues_text,
    ) + think_context

    try:
        structured_llm = get_structured_llm("review", IssueList)
        result: IssueList = await structured_llm.ainvoke([
            SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
        if result is None:
            raise ValueError("issue list returned None")
        issues = [item.model_dump() for item in result.items]
    except Exception as e:
        logger.warning("diagnose_issues.failed", error=str(e))
        issues = [                                    # 降级：用维度问题，统一 medium
            {"priority": "medium", "dimension": dim["dimension"], "description": issue,
             "location": "文件全文", "clause": "", "suggestion": "请参考该维度评审建议修改"}
            for dim in dimension_scores for issue in dim.get("issues", [])
        ]

    priority_order = {"high": 0, "medium": 1, "low": 2}          # 按优先级排序
    issues.sort(key=lambda x: priority_order.get(x.get("priority", "low"), 2))
    logger.info("diagnose_issues.done", total=len(issues),
                high=sum(1 for i in issues if i.get("priority") == "high"))
    return {"issues": issues}


# ── 节点⑦：generate_summary —— 整体校审结论 ──
async def generate_summary_node(state: ReviewState) -> dict:
    """综合结构化信息、评分、意见，生成面向设计人员的校审结论。"""
    structured       = state.get("structured") or {}
    dimension_scores = state.get("dimension_scores", [])
    issues           = state.get("issues", [])
    weighted_score   = state.get("weighted_score", 0.0)

    high_issues = [i["description"] for i in issues if i.get("priority") == "high"][:5]
    high_issues_text = "\n".join(f"- {i}" for i in high_issues) or "（无高优先级问题）"
    scores_text = "\n".join(
        f"- {d['dimension']}：{d['score']} 分（权重 {int(d['weight'] * 100)}%）" for d in dimension_scores)

    prompt = GENERATE_SUMMARY_PROMPT.format(
        structured_summary=_build_structured_summary(structured),
        scores_summary=scores_text, weighted_score=round(weighted_score, 1),
        high_issues=high_issues_text,
        discipline=structured.get("discipline", "电气"),
    )
    structured_llm = get_structured_llm("review", ReviewSummary)
    summary_dict = None
    for attempt in range(2):                           # 结构化输出偶发返回 None → 判空+重试
        try:
            result = await structured_llm.ainvoke([
                SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
            if result is None:
                raise ValueError("structured output returned None")
            summary_dict = result.model_dump()
            break
        except Exception as e:
            if attempt == 0:
                logger.warning("generate_summary.retry", error=str(e))
                await asyncio.sleep(1)
            else:
                logger.warning("generate_summary.failed", error=str(e))
    if summary_dict is None:
        summary_dict = {                              # 降级默认结论
            "highlights": ["文件已完整提交并完成自动校审"],
            "core_improvements": high_issues[:2] if high_issues else ["请参考各维度建议修改"],
            "overall_comment": f"综合得分 {round(weighted_score, 1)} 分，详见各维度反馈。",
            "review_conclusion": "存在待复核项，建议人工校审后再出版",
        }
    logger.info("generate_summary.done", highlights_count=len(summary_dict.get("highlights", [])))
    return {"summary": summary_dict}


# ── 节点⑧：save_results —— 持久化结果 ──
async def save_results_node(state: ReviewState) -> dict:
    """把完整结果写入 design_reviews（JSONB 字段），清理临时文件。"""
    review_id = state["review_id"]

    # 留一份完整结果给上层（API 可直接用）
    structured_output = {
        "review_id": review_id, "designer_id": state["designer_id"],
        "structured": state.get("structured"),
        "weighted_score": state.get("weighted_score", 0),
        "dimension_scores": state.get("dimension_scores", []),
        "issues": state.get("issues", []),
        "summary": state.get("summary"),
    }

    async with AsyncSessionLocal() as session:        # 统一的 SQLAlchemy 异步会话
        try:
            await session.execute(
                text("""
                    UPDATE design_reviews
                    SET doc_structure = :doc_structure,
                        scores        = :scores,
                        issues        = :issues,
                        summary       = :summary,
                        status        = 'pending_review',
                        updated_at    = NOW()
                    WHERE id = :review_id
                """),
                {
                    # JSONB 列：先 json.dumps 转 JSON 字符串；ensure_ascii=False 保留中文原文
                    "doc_structure": json.dumps(state.get("structured"), ensure_ascii=False),
                    "scores": json.dumps(
                        {"dimension_scores": state.get("dimension_scores", []),
                         "weighted_score": state.get("weighted_score", 0)},
                        ensure_ascii=False),
                    "issues":  json.dumps(state.get("issues", []), ensure_ascii=False),
                    "summary": json.dumps(state.get("summary"), ensure_ascii=False),
                    "review_id": review_id,
                },
            )
            await session.commit()
            logger.info("save_results.db_written", review_id=review_id)
        except Exception as e:
            await session.rollback()
            logger.error("save_results.db_failed", error=str(e))
            raise

    # 清理本地临时 PDF
    local_path = state.get("doc_local_path", "")
    if local_path and os.path.exists(local_path):
        os.remove(local_path)
        logger.info("save_results.tmp_cleaned", path=local_path)

    return {"fallback_used": False, "structured_output": structured_output}


# ── 节点⑨：reviewer_gate —— HITL 闸门（图在此暂停，等校审人决策）──
async def reviewer_gate_node(state: ReviewState) -> dict:
    """
    把 AI 预审结果冻结在检查点，等校审人确认后才对外发布。

    interrupt() 会让 graph.ainvoke 提前返回（不是异常）；API 收到
    POST /confirm 时用 Command(resume=decision) + 同一 thread_id 恢复执行。
    """
    issues = state.get("issues", [])
    payload = {
        "review_id":         state["review_id"],
        "weighted_score":    round(float(state.get("weighted_score", 0) or 0), 2),
        "dimension_scores":  [
            {"dimension": d.get("dimension"), "key": d.get("key"),
             "score": d.get("score"), "weight": d.get("weight")}
            for d in state.get("dimension_scores", [])
        ],
        "issue_count":       len(issues),
        "high_issue_count":  sum(1 for i in issues if i.get("priority") == "high"),
        "review_conclusion": (state.get("summary") or {}).get("review_conclusion", ""),
    }
    logger.info("reviewer_gate.waiting", review_id=state["review_id"],
                weighted_score=payload["weighted_score"], issue_count=payload["issue_count"])
    decision = interrupt(payload)
    return {"reviewer_decision": decision}


# ── 节点⑩：apply_reviewer_decision —— 应用校审人结论并发布 ──
async def apply_reviewer_decision_node(state: ReviewState) -> dict:
    """按校审人决策覆盖六维评分，写终评并把状态置为 published。"""
    review_id = state["review_id"]
    decision = state.get("reviewer_decision") or {}
    action = decision.get("action", "approve")
    modifications = decision.get("modifications") or []
    reviewer_id = decision.get("reviewer_id")
    reviewer_comment = (decision.get("reviewer_comment") or "").strip()

    if not reviewer_id:
        raise ValueError("reviewer_decision 缺少 reviewer_id")

    dims = [dict(d) for d in state.get("dimension_scores", [])]
    by_key: dict[str, dict] = {}
    for m in modifications:
        k = m.get("key") or m.get("dimension")
        if k:
            by_key[str(k)] = m

    for d in dims:
        m = by_key.get(str(d.get("key"))) or by_key.get(str(d.get("dimension")))
        if not m:
            continue
        raw = m.get("score")
        if isinstance(raw, (int, float)):
            d["score"] = max(0, min(100, int(round(raw))))
        note = (m.get("comment") or "").strip()
        if note:
            d["reviewer_note"] = note

    weighted = round(
        sum(float(d.get("score", 0)) * float(d.get("weight", 0)) for d in dims), 2)

    final_scores = {
        "dimension_scores":  dims,
        "weighted_score":    weighted,
        "ai_weighted_score": round(float(state.get("weighted_score", 0) or 0), 2),
        "action":            action,
    }

    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                UPDATE design_reviews
                SET final_scores     = :final_scores,
                    reviewer_id      = :reviewer_id,
                    reviewer_comment = :reviewer_comment,
                    reviewed_at      = NOW(),
                    status           = 'published',
                    updated_at       = NOW()
                WHERE id = :review_id
            """),
            {
                "final_scores": json.dumps(final_scores, ensure_ascii=False),
                "reviewer_id": reviewer_id,
                "reviewer_comment": reviewer_comment or None,
                "review_id": review_id,
            },
        )
        await session.commit()

    logger.info("reviewer_decision.applied", review_id=review_id, action=action,
                ai_score=final_scores["ai_weighted_score"], final_score=weighted,
                modified=len(modifications))

    return {
        "structured_output": {
            "review_id":        review_id,
            "reviewer_id":      reviewer_id,
            "reviewer_comment": reviewer_comment,
            "final_scores":     final_scores,
        }
    }


if __name__ == '__main__':
    # 离线自测：只跑文本提取与结构化摘要拼装，不依赖大模型/数据库
    import sys
    print("六维度:", [d["name"] for d in SIX_DIMENSIONS])
    print("权重合计:", round(sum(d["weight"] for d in SIX_DIMENSIONS), 4))
    print("摘要示例:", _build_structured_summary({
        "project_name": "某 35kV 变电站新建工程", "doc_title": "电气一次施工图设计说明",
        "voltage_level": "35kV", "design_stage": "施工图", "discipline": "电气一次",
        "sections": [{"section_no": "4.1", "title": "短路电流计算"}],
    }))
