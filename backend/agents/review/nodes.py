# backend/agents/review/nodes.py
# 设计文件校审 Agent 的 8 个节点

import asyncio
import json
import os
import re

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from sqlalchemy import text

from backend.agents.review.state import (
    ReviewState, DesignDocStructured, DimensionScore, IssueList, ReviewSummary,
)
from backend.agents.review.prompts import (
    SYSTEM_PROMPT, EXTRACT_STRUCTURED_PROMPT, DIMENSION_REVIEW_PROMPTS,
    DIAGNOSE_ISSUES_PROMPT, GENERATE_SUMMARY_PROMPT, DIAGNOSE_THINK_PROMPT,
    CHUNK_DIGEST_PROMPT,
)
from backend.agents.review.context import (
    build_profile, split_text, merge_digest, smart_excerpt,
)
from backend.agents.review.parsers import extract_text as _sync_extract_text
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


# ── 节点③：extract_text —— PDF/Word 文本提取（线程池）──
async def extract_text_node(state: ReviewState) -> dict:
    """异步节点：按扩展名分派 PDF/Word 解析，线程池跑同步解析，避免阻塞事件循环。"""
    doc_path = state["doc_local_path"]
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(None, _sync_extract_text, doc_path)
        raw_text, page_count = result["raw_text"], result["page_count"]
        if len(raw_text.strip()) < 200:               # PDF 疑似扫描件 / Word 内容过短
            logger.warning("extract_text.text_too_short", text_length=len(raw_text.strip()),
                           doc_path=doc_path)
        logger.info("extract_text.done", page_count=page_count, text_length=len(raw_text),
                    doc_path=doc_path)
        return {"raw_text": raw_text, "page_count": page_count}
    except Exception as e:
        logger.error("extract_text.failed", error=str(e), doc_path=doc_path)
        raise


def _llm_text(resp) -> str:
    """兼容不同 LangChain 模型返回：优先 .text，其次字符串/分段 content。"""
    text_attr = getattr(resp, "text", None)
    if isinstance(text_attr, str) and text_attr.strip():
        return text_attr.strip()
    content = getattr(resp, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("text"):
                parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(content).strip()


# ── 节点③b：build_review_digest —— 长文档分块抽事实 ──
async def build_review_digest_node(state: ReviewState) -> dict:
    """把整份文件压成"文档画像 + 各块事实摘要"。

    没有这一步时，下游只拿 raw_text[:3000]，完整可研会被误判成"只有封面目录"。
    短文档（<=16000 字）直接全文送入；长文档按 11000 字切块，每块抽 700 字内
    的客观事实，再按原文顺序拼回。单块失败时用关键词摘录兜底，不阻塞整单。
    """
    raw_text = state.get("raw_text") or ""
    page_count = int(state.get("page_count", 0) or 0)
    profile = build_profile(raw_text, page_count)
    doc_stats = {
        "page_count": profile.page_count,
        "char_count": profile.char_count,
        "line_count": profile.line_count,
        "table_row_count": profile.table_row_count,
        "heading_count": len(profile.headings),
        "standard_count": len(profile.standards),
        "drawing_ref_count": len(profile.drawing_refs),
        "signature_hits": profile.signature_hits,
        "headings": profile.headings[:60],
    }

    if len(raw_text) <= 16000:
        digest = f"{profile.as_text()}\n\n【全文】\n{raw_text}"
        logger.info("review_digest.short_doc", chars=len(raw_text), digest_chars=len(digest))
        return {"review_digest": digest, "doc_stats": doc_stats}

    chunks = split_text(raw_text, max_chars=11000)
    sampled_note = ""
    if len(chunks) > 32:                           # 极端长文：等距抽样，避免调用次数失控
        step = len(chunks) / 32
        chunks = [chunks[int(i * step)] for i in range(32)]
        sampled_note = "（原文过长，以下为等距抽取的 32 个片段摘要）"

    semaphore = asyncio.Semaphore(3)               # 控制并发，避免上游限流

    async def summarize_chunk(index: int, chunk_text: str) -> str:
        prompt = CHUNK_DIGEST_PROMPT.format(
            chunk_index=index + 1, chunk_total=len(chunks), chunk_text=chunk_text)
        async with semaphore:
            for attempt in range(3):
                try:
                    llm = get_llm("review", temperature=0)
                    resp = await llm.ainvoke([HumanMessage(content=prompt)])
                    summary = _llm_text(resp)
                    if summary:
                        return summary
                    raise ValueError("empty chunk summary")
                except Exception as e:
                    if attempt < 2:
                        await asyncio.sleep(2 * (attempt + 1))
                    else:
                        logger.warning("review_digest.chunk_failed",
                                       chunk=index + 1, error=repr(e))
            return smart_excerpt(chunk_text, max_chars=900)

    summaries = await asyncio.gather(
        *(summarize_chunk(i, c) for i, c in enumerate(chunks)),
        return_exceptions=False,
    )
    digest = merge_digest(profile, summaries)
    if sampled_note:
        digest = f"{sampled_note}\n\n{digest}"
    logger.info("review_digest.done", chunks=len(chunks), chars=len(raw_text),
                digest_chars=len(digest), headings=len(profile.headings))
    return {"review_digest": digest, "doc_stats": doc_stats}


# ── 节点④：extract_structured —— LLM 结构化提取 ──
async def extract_structured_node(state: ReviewState) -> dict:
    """用 LLM Function Calling 把设计文件提取成结构化对象。"""
    raw_text = state.get("review_digest") or state.get("raw_text") or ""
    text_for_llm = raw_text[:30000] if len(raw_text) > 30000 else raw_text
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
    # LLM 从摘要里可能提不出完整章节树；用本地识别到的标题兜底，保证"文档确实有章节"。
    if not structured_dict.get("sections"):
        headings = (state.get("doc_stats") or {}).get("headings") or []
        sections = []
        for heading in headings[:60]:
            m = re.match(r"^\s*((?:第[一二三四五六七八九十百]+章)|(?:\d+(?:\.\d+){0,4}))\s*(.*)$", heading)
            if m:
                sections.append({"section_no": m.group(1), "title": m.group(2)[:60], "summary": ""})
        structured_dict["sections"] = sections
    logger.info("extract_structured.done",
                project=structured_dict.get("project_name", ""),
                sections_count=len(structured_dict.get("sections", []))
                )
    return {"structured": structured_dict}


# ── 节点⑤：run_six_dimensions —— 六维度并行评审 ──
async def run_six_dimensions_node(state: ReviewState) -> dict:
    """六维度并行评审：asyncio.gather 同时评，算加权综合分。"""
    raw_text   = state.get("review_digest") or state["raw_text"]
    review_text = raw_text[:30000] if len(raw_text) > 30000 else raw_text
    structured = state.get("structured") or {}
    structured_summary = _build_structured_summary(structured, state.get("doc_stats"))

    async def review_one_dimension(dim: dict) -> dict:
        prompt_template = DIMENSION_REVIEW_PROMPTS.get(dim["key"], "")
        if not prompt_template:
            return _empty_dimension_score(dim)
        prompt = prompt_template.format(
            doc_text=review_text, structured_summary=structured_summary, focus=dim["focus"],
        )
        for attempt in range(3):                      # 并发时限流 + 退避重试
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
                if attempt < 2:
                    logger.warning("six_dimensions.dimension_retry",
                                   dimension=dim["name"], attempt=attempt + 1, error=repr(e))
                    await asyncio.sleep(2 * (attempt + 1))
                else:
                    logger.warning("six_dimensions.dimension_failed",
                                   dimension=dim["name"], error=repr(e))
                    return _empty_dimension_score(dim, repr(e))

    # 单次评审同时只打 3 个维度，避免六个请求一起触发上游限流。
    sem = asyncio.Semaphore(3)

    async def guarded_review(dim: dict) -> dict:
        async with sem:
            return await review_one_dimension(dim)

    tasks = [guarded_review(dim) for dim in SIX_DIMENSIONS]
    dimension_scores = await asyncio.gather(*tasks)
    errors = [d.get("_error", "") for d in dimension_scores if d.get("_error")]
    for d in dimension_scores:
        d.pop("_error", None)
    if len(errors) == len(SIX_DIMENSIONS):
        message = _friendly_llm_error(errors[0])
        logger.error("six_dimensions.all_failed", error=errors[0][:500])
        return {"dimension_scores": list(dimension_scores), "weighted_score": 0.0,
                "pipeline_error": message}

    weighted_score = sum(d["score"] * d["weight"] for d in dimension_scores)
    logger.info("six_dimensions.done", weighted_score=round(weighted_score, 2),
                scores={d["key"]: d["score"] for d in dimension_scores})
    return {"dimension_scores": list(dimension_scores), "weighted_score": round(weighted_score, 2)}


def _build_structured_summary(structured: dict, doc_stats: dict | None = None) -> str:
    """把结构化数据浓缩成几行摘要，供评审使用（省 token）。"""
    lines = []
    if doc_stats:
        lines.append(
            f"文档规模：{doc_stats.get('page_count', 0)} 页｜{doc_stats.get('char_count', 0)} 字｜"
            f"表格行 {doc_stats.get('table_row_count', 0)}｜识别章节 {doc_stats.get('heading_count', 0)} 个｜"
            f"检出标准 {doc_stats.get('standard_count', 0)} 个"
        )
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
                      for s in structured["sections"][:12]]
        lines.append(f"章节数：{len(structured['sections'])}（{'；'.join(sec_titles)}）")
    if structured.get("equipment"):
        lines.append(f"设备表条目：{len(structured['equipment'])} 条")
    if structured.get("drawings"):
        lines.append(f"图纸清单：{len(structured['drawings'])} 张")
    if structured.get("standards_cited"):
        lines.append(f"引用标准：{', '.join(structured['standards_cited'][:12])}")
    if structured.get("calc_refs"):
        lines.append(f"引用计算书：{', '.join(structured['calc_refs'][:5])}")
    return "\n".join(lines) if lines else "（结构化提取失败，请基于原文评审）"


def _friendly_llm_error(error: str) -> str:
    """把上游异常翻译成可操作的中文提示。"""
    low = (error or "").lower()
    if "insufficient_balance" in low or "402" in low:
        return "模型服务账户余额不足（402 Insufficient Balance），本次评审未完成。请充值或更换模型密钥后重试。"
    if "401" in low or "invalid_api_key" in low or "unauthorized" in low:
        return "模型服务鉴权失败（API Key 无效或过期），本次评审未完成。请检查模型密钥配置。"
    if "429" in low or "rate limit" in low or "rate_limit" in low:
        return "模型服务触发限流（429），本次评审未完成。请稍后重试，或降低并发。"
    if "timeout" in low or "timed out" in low:
        return "模型服务响应超时，本次评审未完成。请稍后重试。"
    return "模型服务调用失败，本次评审未完成。请检查模型服务状态后重试。"


def _empty_dimension_score(dim: dict, error: str = "") -> dict:
    """维度评审失败时的降级结果；_error 仅用于内部判定，返回前会移除。"""
    return {"key": dim["key"], "dimension": dim["name"], "score": 50, "weight": dim["weight"],
            "issues": ["该维度评审失败，建议人工复核"], "suggestions": [], "_error": error}


def _limit_issues(issues: list[dict], max_items: int = 20) -> list[dict]:
    """去重、按优先级排序，并保证六个维度至少各留一条，总数不超过 max_items。"""
    priority_order = {"high": 0, "medium": 1, "low": 2}
    cleaned: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in issues:
        if not isinstance(item, dict):
            continue
        item = dict(item)
        item["priority"] = item.get("priority") if item.get("priority") in priority_order else "medium"
        desc = re.sub(r"\s+", "", str(item.get("description", "")))
        key = (str(item.get("dimension", "")), desc[:100])
        if not desc or key in seen:
            continue
        seen.add(key)
        cleaned.append(item)

    cleaned.sort(key=lambda x: priority_order.get(x.get("priority", "medium"), 1))
    selected: list[dict] = []
    selected_keys: set[tuple[str, str]] = set()
    dimension_names = [d["name"] for d in SIX_DIMENSIONS]
    # 先保证每个维度至少有一条（取该维度优先级最高的一条）
    for dim_name in dimension_names:
        for item in cleaned:
            key = (str(item.get("dimension", "")), re.sub(r"\s+", "", str(item.get("description", "")))[:100])
            if item.get("dimension") == dim_name and key not in selected_keys:
                selected.append(item)
                selected_keys.add(key)
                break
    # 剩余名额按优先级补足
    for item in cleaned:
        if len(selected) >= max_items:
            break
        key = (str(item.get("dimension", "")), re.sub(r"\s+", "", str(item.get("description", "")))[:100])
        if key not in selected_keys:
            selected.append(item)
            selected_keys.add(key)
    selected.sort(key=lambda x: priority_order.get(x.get("priority", "medium"), 1))
    return selected[:max_items]


# ── 节点⑥：diagnose_issues —— 逐条校审意见 ──
async def diagnose_issues_node(state: ReviewState) -> dict:
    """汇总维度问题 → Think 前置推理 → 结构化生成意见清单 → 按优先级排序。"""
    if state.get("pipeline_error"):
        logger.warning("diagnose_issues.skipped", reason=state["pipeline_error"])
        return {"issues": []}
    dimension_scores = state.get("dimension_scores", [])
    raw_text         = state.get("review_digest") or state["raw_text"]
    review_text      = raw_text[:20000] if len(raw_text) > 20000 else raw_text
    structured       = state.get("structured") or {}

    all_raw_issues = []
    for dim in dimension_scores:
        for issue_text in dim.get("issues", [])[:8]:   # 每维度最多带 8 条进汇总，避免撑爆输出
            text_value = str(issue_text).strip()
            if text_value and "评审失败" not in text_value:
                all_raw_issues.append(f"[{dim['dimension']}] {text_value[:400]}")
    raw_issues_text = "\n".join(f"- {i}" for i in all_raw_issues) or "（暂无）"
    if len(raw_issues_text) > 12000:
        raw_issues_text = raw_issues_text[:12000] + "\n（原始问题过多，已截断，按优先级合并）"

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
        reasoning_trace = _llm_text(think_resp)
    except Exception as e:
        logger.warning("diagnose_think.failed", error=str(e))

    think_context = f"\n\n【校审前宏观判断】\n{reasoning_trace}" if reasoning_trace else ""

    prompt = DIAGNOSE_ISSUES_PROMPT.format(
        doc_text=review_text,
        structured_summary=_build_structured_summary(structured, state.get("doc_stats")),
        raw_issues=raw_issues_text,
    ) + think_context

    issues: list[dict] = []
    for attempt in range(3):
        try:
            structured_llm = get_structured_llm("review", IssueList)
            result: IssueList = await structured_llm.ainvoke([
                SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
            if result is None:
                raise ValueError("issue list returned None")
            issues = [item.model_dump() for item in result.items]
            break
        except Exception as e:
            if attempt < 2:
                logger.warning("diagnose_issues.retry", attempt=attempt + 1, error=repr(e))
                await asyncio.sleep(2 * (attempt + 1))
            else:
                logger.warning("diagnose_issues.failed", error=repr(e))
                # 降级：只取每个维度的前几条，避免一次性倾倒几十条原始问题
                issues = [
                    {"priority": "medium", "dimension": dim["dimension"], "description": issue,
                     "location": "文件全文", "clause": "", "suggestion": "请参考该维度评审建议修改"}
                    for dim in dimension_scores for issue in dim.get("issues", [])[:4]
                    if "评审失败" not in str(issue)
                ]

    raw_count = len(issues)
    issues = _limit_issues(issues, max_items=20)
    logger.info("diagnose_issues.done", raw_count=raw_count, total=len(issues),
                high=sum(1 for i in issues if i.get("priority") == "high"))
    return {"issues": issues}


# ── 节点⑦：generate_summary —— 整体校审结论 ──
async def generate_summary_node(state: ReviewState) -> dict:
    """综合结构化信息、评分、意见，生成面向设计人员的校审结论。"""
    if state.get("pipeline_error"):
        message = state["pipeline_error"]
        logger.warning("generate_summary.skipped", reason=message)
        return {"summary": {
            "highlights": ["本次评审未完成：模型服务不可用，未生成有效校审意见"],
            "core_improvements": ["请恢复模型服务后重新上传文件评审"],
            "overall_comment": message,
            "review_conclusion": "评审失败：模型服务不可用，本次结果不可作为设计文件校审依据",
        }}
    structured       = state.get("structured") or {}
    dimension_scores = state.get("dimension_scores", [])
    issues           = state.get("issues", [])
    weighted_score   = state.get("weighted_score", 0.0)

    high_issues = [i["description"] for i in issues if i.get("priority") == "high"][:5]
    high_issues_text = "\n".join(f"- {i}" for i in high_issues) or "（无高优先级问题）"
    scores_text = "\n".join(
        f"- {d['dimension']}：{d['score']} 分（权重 {int(d['weight'] * 100)}%）" for d in dimension_scores)

    prompt = GENERATE_SUMMARY_PROMPT.format(
        structured_summary=_build_structured_summary(structured, state.get("doc_stats")),
        scores_summary=scores_text, weighted_score=round(weighted_score, 1),
        high_issues=high_issues_text,
        discipline=structured.get("discipline", "电气"),
    )
    structured_llm = get_structured_llm("review", ReviewSummary)
    summary_dict = None
    for attempt in range(3):                           # 结构化输出偶发返回 None → 判空+重试
        try:
            result = await structured_llm.ainvoke([
                SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=prompt)])
            if result is None:
                raise ValueError("structured output returned None")
            summary_dict = result.model_dump()
            break
        except Exception as e:
            if attempt < 2:
                logger.warning("generate_summary.retry", attempt=attempt + 1, error=repr(e))
                await asyncio.sleep(2 * (attempt + 1))
            else:
                logger.warning("generate_summary.failed", error=repr(e))
    if summary_dict is None:
        summary_dict = {                              # 降级默认结论：不谎称文件完整
            "highlights": ["六个维度评分已完成，但整体结论生成失败，请以维度评分和问题清单为准"],
            "core_improvements": high_issues[:3] if high_issues else ["请参考各维度建议修改"],
            "overall_comment": f"综合得分 {round(weighted_score, 1)} 分；AI 整体评语生成失败，维度评分仍可参考。",
            "review_conclusion": "存在待复核项，建议人工校审后再决定是否出版",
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
        "pipeline_error": state.get("pipeline_error"),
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
                        status        = :status,
                        error_msg      = :error_msg,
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
                    "status": "failed" if state.get("pipeline_error") else "pending_review",
                    "error_msg": state.get("pipeline_error"),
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
