# backend/agents/review/graph.py

from langgraph.graph import StateGraph, START, END

from backend.agents.review.state import ReviewState
from backend.agents.review.nodes import (          # 导入 10 个节点函数
    upload_to_minio_node,
    download_pdf_node,
    extract_text_node,
    build_review_digest_node,
    extract_structured_node,
    run_six_dimensions_node,
    diagnose_issues_node,
    generate_summary_node,
    save_results_node,
    reviewer_gate_node,
    apply_reviewer_decision_node,
)
from backend.core.memory import get_checkpointer


def build_review_graph():
    """构建并编译设计文件校审 Agent 的状态图。

    链路：START → 文本提取 → 全文摘要 → 8 个处理节点 → reviewer_gate [interrupt]
          → 应用校审人结论 → END
    AI 只出预审结论；报告要经校审人确认（HITL）才置为 published 对外交付。
    六维度并行仍是性能关键路径，闸门只在末尾加一道。"""
    builder = StateGraph(ReviewState)              # 用 ReviewState 作为图的状态类型

    # ① 注册节点（节点名 → 节点函数）
    builder.add_node("upload_to_minio",    upload_to_minio_node)
    builder.add_node("download_pdf",       download_pdf_node)
    builder.add_node("extract_text",       extract_text_node)
    builder.add_node("build_review_digest", build_review_digest_node)
    builder.add_node("extract_structured", extract_structured_node)
    builder.add_node("run_six_dimensions", run_six_dimensions_node)
    builder.add_node("diagnose_issues",    diagnose_issues_node)
    builder.add_node("generate_summary",   generate_summary_node)
    builder.add_node("save_results",       save_results_node)
    builder.add_node("reviewer_gate",      reviewer_gate_node)
    builder.add_node("apply_reviewer_decision", apply_reviewer_decision_node)

    # ② 连边：START → … → save_results → 闸门 → 应用决策 → END
    builder.add_edge(START,                 "upload_to_minio")
    builder.add_edge("upload_to_minio",     "download_pdf")
    builder.add_edge("download_pdf",        "extract_text")
    builder.add_edge("extract_text",        "build_review_digest")
    builder.add_edge("build_review_digest", "extract_structured")
    builder.add_edge("extract_structured",  "run_six_dimensions")
    builder.add_edge("run_six_dimensions",  "diagnose_issues")
    builder.add_edge("diagnose_issues",     "generate_summary")
    builder.add_edge("generate_summary",    "save_results")

    # 模型服务不可用（如余额不足/鉴权失败）时直接结束，不把假分数送进 HITL 签审
    def route_after_save(state: dict) -> str:
        return "failed" if state.get("pipeline_error") else "review"

    builder.add_conditional_edges(
        "save_results",
        route_after_save,
        {"failed": END, "review": "reviewer_gate"},
    )
    builder.add_edge("reviewer_gate",       "apply_reviewer_decision")
    builder.add_edge("apply_reviewer_decision", END)

    # ③ 编译：挂 checkpointer，闸门暂停后要靠它把 State 找回来
    return builder.compile(checkpointer=get_checkpointer("review"))
