# backend/agents/calc/state.py
# 计算书校验 Agent：核查点评分、计算过程复核、问题归并、签审决策、主 State

from typing import Annotated, Optional
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.messages import BaseMessage
from pydantic import BaseModel


class CheckItemResult(BaseModel):
    """单个核查点的判定结果（参数取值/公式/表格逐项）。"""
    criterion_id:    str
    criterion:       str    # 核查点描述，如“短路电流计算采用次暂态电抗”
    criterion_score: int    # 该核查点权重
    earned:          bool
    evidence:        str    # earned=True 时填计算书中对应原文（含数值）
    missing:         str    # earned=False 时填不通过原因


class CalcStepReviewResult(BaseModel):
    """计算过程复核结果（LLM 结构化输出）。"""
    item_id:        str
    designer_input: str
    total_score:    int
    full_score:     int
    confidence:     float       # [0, 1]，低于 0.7 时标记需人工复核
    check_results:  list[CheckItemResult]
    overall_comment: str


class IssueTag(BaseModel):
    """一类反复出现的问题（按规范条文/技术要点归并）。"""
    tag:         str          # 问题标签，如“导体截面未按短路热稳定校验”
    hit_count:   int          # 命中次数
    total_count: int          # 该类核查点总数
    item_nos:    list[int]    # 涉及的计算书条目序号
    suggestion:  str          # 针对该类问题的整改建议


class IssueTagReport(BaseModel):
    """高频问题归并报告（LLM 结构化输出）。"""
    issue_tags:      list[IssueTag]
    overall_summary: str         # 整体评价，不超过 50 字


class ReviewerDecision(BaseModel):
    """校审人签审决策（interrupt 恢复时传入）。"""
    action:        str           # "approve" / "modify"
    modifications: list[dict]    # [{item_id, new_score, comment}, ...]
    reviewer_id:   str


class CalcState(TypedDict):
    """计算书校验 Agent 完整 State"""

    # ── 请求上下文 ──────────────────────────────────────────────
    messages:        Annotated[list[BaseMessage], add_messages]
    designer_id:     str
    tenant_id:       str
    session_id:      str
    calc_book_id:    str         # 计算书模板 ID（calc_books 表）
    submission_id:   str         # 提交记录 ID（calc_submissions 表）
    doc_file_path:   str         # 提交的计算书 Word 本地临时路径

    # ── 解析结果 ───────────────────────────────────────────────
    parsed_items: list[dict] # 解析 + DB 合并后的完整核查条目列表

    # ── 三轨校验结果 ────────────────────────────────────────────
    param_results:   list[dict]  # 参数取值自动核对
    calc_results:    list[dict]  # 计算过程分步复核
    formula_results: list[dict]  # 公式、表格与引用核查

    # ── 汇总预校验结果 ─────────────────────────────────────────
    pre_review_summary: dict

    # ── 高频问题归并 ───────────────────────────────────────────
    issue_tags:         list[dict]
    issue_tags_summary: str

    # ── Human-in-the-Loop ──────────────────────────────────────
    reviewer_notified: bool
    reviewer_decision: Optional[dict]

    # ── 最终结果 ───────────────────────────────────────────────
    final_results: list[dict]
    published:     bool

    # ── 降级标记 ───────────────────────────────────────────────
    fallback_used:     bool
    structured_output: Optional[dict]
