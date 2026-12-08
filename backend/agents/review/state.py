# backend/agents/review/state.py
# 设计文件校审 Agent：结构化提取结果 + 六维度评分 + 问题清单 + 主 State

from typing import Annotated, Optional
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages      # 消息列表的「追加」合并器
from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────
# 一、设计文件结构化提取（LLM Function Calling 的输出目标）
# ──────────────────────────────────────────────────────────────

class DocSectionItem(BaseModel):
    """设计文件中的一个章节/小节。"""
    section_no: str = Field(description="章节号，如 4.2、5.1.3；无编号填“无”")
    title:      str = Field(description="章节标题，如“无功补偿计算”")
    summary:    str = Field(description="该章节核心内容摘要，保留原文关键参数，不要改写")


class EquipmentItem(BaseModel):
    """设备/材料表中的一个条目。"""
    name:       str = Field(description="设备或材料名称，如“并联电容器组”“35kV 断路器”")
    model:      str = Field(default="", description="型号规格，如“BAM11/√3-334kvar”")
    quantity:   str = Field(default="", description="数量（含单位，如 6 组）")
    key_params: str = Field(default="", description="关键技术参数原文，如额定电压/容量/短路开断电流")
    remark:     str = Field(default="", description="备注原文（可选）")


class DrawingItem(BaseModel):
    """图纸清单中的一个条目。"""
    drawing_no: str = Field(default="", description="图号，如 D-01")
    title:      str = Field(description="图纸名称，如“35kV 配电装置平面布置图”")
    scale:      str = Field(default="", description="比例，如 1:100；未标注填空串")


class DesignDocStructured(BaseModel):
    """设计文件结构化提取结果（完整 Schema）—— extract_structured 节点的输出目标。"""
    # 工程基本信息
    project_name:    str = Field(description="工程/项目名称")
    project_no:      str = Field(default="", description="工程编号（可选）")
    voltage_level:   str = Field(default="", description="电压等级，如 35kV / 110kV / 220kV")
    design_stage:    str = Field(default="", description="设计阶段：可研/初步设计/施工图/竣工图")
    discipline:      str = Field(default="", description="专业卷册，如“电气一次”“继电保护”“总图”")
    doc_title:       str = Field(default="", description="文件/卷册名称")
    # 签署信息
    designer:        str = Field(default="", description="设计人")
    checker:         str = Field(default="", description="校核人")
    approver:        str = Field(default="", description="审核/审定人")
    issue_date:      str = Field(default="", description="出图/出版日期，如 2025.03")
    # 正文结构
    sections:        list[DocSectionItem] = Field(default_factory=list, description="章节列表（按原文顺序）")
    # 设备与图纸
    equipment:       list[EquipmentItem] = Field(default_factory=list, description="设备材料表条目")
    drawings:        list[DrawingItem] = Field(default_factory=list, description="图纸清单条目")
    # 依据与引用
    standards_cited: list[str] = Field(default_factory=list, description="文中引用的规范/标准编号列表")
    calc_refs:       list[str] = Field(default_factory=list, description="引用的计算书/计算成果文件名")
    notes:           str = Field(default="", description="其他需要保留的说明、遗留问题、待定事项原文")


# ──────────────────────────────────────────────────────────────
# 二、六维度评审结果
# ──────────────────────────────────────────────────────────────

class DimensionScore(BaseModel):
    """单个评审维度结果。dimension/weight 由代码层填入 SIX_DIMENSIONS。"""
    dimension:   str       = Field(default="", description="维度名称（代码层覆盖，LLM 可留空）")
    score:       int       = Field(description="得分 0-100")
    weight:      float     = Field(default=0.0, description="权重（代码层覆盖，LLM 可填 0）")
    issues:      list[str] = Field(default_factory=list, description="该维度问题列表")
    suggestions: list[str] = Field(default_factory=list, description="改进建议列表")


class IssueItem(BaseModel):
    """单条校审意见。"""
    priority:    str = Field(description="优先级：high（强条/安全隐患）/ medium / low")
    dimension:   str = Field(description="所属维度")
    description: str = Field(description="问题描述（1 句话，指出不符合哪条规定或哪处不自洽）")
    location:    str = Field(description="问题定位，如：4.2 无功补偿计算-第 3 段 / 设备表第 5 行")
    clause:      str = Field(default="", description="涉及的规范条文号，如 GB 50059-2011 第 3.1.3 条；无则留空")
    suggestion:  str = Field(description="具体修改建议（可操作，给出应改成什么）")


class IssueList(BaseModel):
    """IssueItem 列表包装类（with_structured_output 要求顶层是对象）。"""
    items: list[IssueItem]


class ReviewSummary(BaseModel):
    """整体校审结论 —— generate_summary 节点的输出目标。"""
    highlights:        list[str] = Field(description="2-3 条做得好的地方（有依据）")
    core_improvements: list[str] = Field(description="2-3 条必须修改的问题方向")
    overall_comment:   str       = Field(description="1-2 句综合评语")
    review_conclusion: str       = Field(description="校审结论：是否具备提交校审/出版条件，1 句话")


# ──────────────────────────────────────────────────────────────
# 三、主 State
# ──────────────────────────────────────────────────────────────

class ReviewState(TypedDict):
    """设计文件校审 Agent 完整 State。"""

    # ── 请求上下文 ──
    messages:       Annotated[list[BaseMessage], add_messages]
    designer_id:    str
    tenant_id:      str
    review_id:      str        # design_reviews 表的 UUID
    doc_minio_path: str        # 对象存储路径（本地模式留空，预留字段）
    doc_local_path: str        # 本地临时文件路径（实际使用）

    # ── 解析中间结果 ──
    raw_text:       str        # extract_text 产出：PDF / Word 全文
    page_count:     int        # PDF 页数；Word 无固定分页，固定为 0
    review_digest:  str        # build_review_digest 产出：全文分块事实摘要 + 文档画像
    doc_stats:      Optional[dict]   # 页数/字数/章节数/表格行/标准数等客观统计

    # ── 结构化提取结果 ──
    structured:     Optional[dict]   # DesignDocStructured.model_dump()

    # ── 六维度评审结果 ──
    dimension_scores: list[dict]
    weighted_score:   float

    # ── 逐条校审意见 ──
    issues:          list[dict]

    # ── 整体结论 ──
    summary:         Optional[dict]

    # ── 校审人决策（HITL：图在 reviewer_gate 暂停，Command(resume=...) 回填）──
    reviewer_decision: Optional[dict]

    # ── 降级标记 ──
    fallback_used:     bool
    structured_output: Optional[dict]
    pipeline_error:    Optional[str]   # 模型服务不可用等致命错误；有值时不进入 HITL 签审
