# backend/agents/calc/graph.py

import os
import sys

# 把项目根目录（EduAgent/）插到 sys.path 最前面。
# 直接运行 `python backend/agents/calc/graph.py` 时，sys.path[0] 是
# backend/agents/calc 而不是项目根，下面 `from backend...` 会 ModuleNotFoundError。
_PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from langgraph.graph import StateGraph, START, END

from backend.agents.calc.state import CalcState
from backend.agents.calc.nodes import (
    parse_word_node,
    load_questions_meta_node,
    run_checks_by_type_node,
    aggregate_results_node,
    analyze_issue_tags_node,
    notify_reviewer_node,
    reviewer_review_node,
    apply_reviewer_decision_node,
    publish_results_node,
)
from backend.core.memory import get_checkpointer


def build_calc_graph():
    """
    构建并编译计算书校验 Agent 的 LangGraph 状态图。

    执行链路（线性）：
        parse_word → load_questions_meta → run_checks_by_type
        → aggregate_results → analyze_issue_tags
        → notify_reviewer → reviewer_review [interrupt]
        → apply_reviewer_decision → publish_results → END
    """
    builder = StateGraph(CalcState)

    # ── 注册节点 ──────────────────────────────────────────────
    builder.add_node("parse_word",             parse_word_node)
    builder.add_node("load_questions_meta",    load_questions_meta_node)
    builder.add_node("run_checks_by_type",     run_checks_by_type_node)
    builder.add_node("aggregate_results",      aggregate_results_node)
    builder.add_node("analyze_issue_tags",    analyze_issue_tags_node)
    builder.add_node("notify_reviewer",         notify_reviewer_node)
    builder.add_node("reviewer_review",         reviewer_review_node)
    builder.add_node("apply_reviewer_decision", apply_reviewer_decision_node)
    builder.add_node("publish_results",        publish_results_node)

    # ── 固定边（线性链）──────────────────────────────────────
    builder.add_edge(START,                    "parse_word")
    builder.add_edge("parse_word",             "load_questions_meta")
    builder.add_edge("load_questions_meta",    "run_checks_by_type")
    builder.add_edge("run_checks_by_type",     "aggregate_results")
    builder.add_edge("aggregate_results",      "analyze_issue_tags")
    builder.add_edge("analyze_issue_tags",    "notify_reviewer")
    builder.add_edge("notify_reviewer",         "reviewer_review")
    builder.add_edge("reviewer_review",         "apply_reviewer_decision")
    builder.add_edge("apply_reviewer_decision", "publish_results")
    builder.add_edge("publish_results",        END)

    # ── 编译，绑定检查点（校审人签审的暂停态重启后可恢复）────────
    checkpointer = get_checkpointer("calc")
    return builder.compile(checkpointer=checkpointer)
if __name__ == '__main__':

    # 在项目根目录下运行：
    # conda activate power_agent
    # python backend/agents/calc/graph.py

    import sys, asyncio, uuid

    from dotenv import load_dotenv
    load_dotenv(os.path.join(_PROJECT_ROOT, ".env.local"))

    from sqlalchemy import text
    from langgraph.types import Command
    from backend.agents.calc.graph import build_calc_graph
    from backend.dependencies import AsyncSessionLocal

    graph    = build_calc_graph()
    CALC_BOOK_ID    = "e0000001-0000-0000-0000-000000000001"
    DESIGNER_NAME   = "designer01"     # 必须是 users 表里真实存在的 username
    REVIEWER_NAME   = "reviewer01"     # calc_reviews.reviewed_by 有 FK，也必须是真实用户
    DOC_FILE_PATH   = os.path.join(_PROJECT_ROOT, "samples", "计算书示例_35kV变电站电气一次.docx")


    async def _fetch_user_uuid(session, username: str, role: str) -> str:
        """按 username 取真实 UUID。取不到时直接报错，避免 str(None) 变成 'None'。"""
        row = await session.execute(
            text("SELECT id FROM users WHERE username = :u AND role = :r LIMIT 1"),
            {"u": username, "r": role},
        )
        uid = row.scalar()
        if uid is None:
            raise RuntimeError(
                f"users 表中不存在 username={username!r} 且 role={role!r} 的用户，"
                f"请先执行初始化脚本或改用真实账号"
            )
        return str(uid)


    async def main():
        # ── 测试准备：获取真实用户 UUID，写入临时提交记录 ────────
        # 原因①：calc_reviews.submission_id 有 FK 约束，必须先在
        #         calc_submissions 中存在对应记录，否则 INSERT 报 ForeignKeyViolationError
        # 原因②：calc_submissions.designer_id / calc_reviews.reviewed_by 都有 FK 约束，
        #         必须用 users 表中真实存在的 UUID，不能传 "test-student" 这种字符串，
        #         更不能让查询结果为空后 str(None) 得到 "None"
        async with AsyncSessionLocal() as session:
            student_uuid  = await _fetch_user_uuid(session, DESIGNER_NAME, "designer")
            reviewer_uuid = await _fetch_user_uuid(session, REVIEWER_NAME, "reviewer")

        submission_id = str(uuid.uuid4())

        async with AsyncSessionLocal() as session:
            async with session.begin():
                # 清除旧测试记录，避免 UNIQUE(calc_book_id, designer_id) 重跑冲突
                await session.execute(
                    text("""
                        DELETE FROM calc_reviews
                        WHERE submission_id IN (
                            SELECT id FROM calc_submissions
                            WHERE calc_book_id = :calc_book_id AND designer_id = :designer_id
                        )
                    """),
                    {"calc_book_id": CALC_BOOK_ID, "designer_id": student_uuid},
                )
                await session.execute(
                    text("DELETE FROM calc_submissions WHERE calc_book_id=:calc_book_id AND designer_id=:designer_id"),
                    {"calc_book_id": CALC_BOOK_ID, "designer_id": student_uuid},
                )
                await session.execute(
                    text("""
                        INSERT INTO calc_submissions (id, calc_book_id, designer_id, tenant_id, status)
                        VALUES (:id, :calc_book_id, :designer_id, 'tenant_default', 'ai_processing')
                    """),
                    {"id": submission_id, "calc_book_id": CALC_BOOK_ID, "designer_id": student_uuid},
                )

        # ── 提交文件必须真实存在，否则 parse_word 静默降级成空列表 ──────
        import os
        if not os.path.isfile(DOC_FILE_PATH):
            raise FileNotFoundError(
                f"待校验文件不存在：{os.path.abspath(DOC_FILE_PATH)}（请在项目根目录 EduAgent 下运行）"
            )
        print(f"校审人 {DESIGNER_NAME} UUID: {student_uuid}")
        print(f"复核人 {REVIEWER_NAME} UUID: {reviewer_uuid}")
        print(f"提交文件: {os.path.abspath(DOC_FILE_PATH)}")

        # ── thread_id：MemorySaver 用它区分不同的校验任务 ─────────────
        # 两次 ainvoke() 必须用同一个 thread_id，图才能在第二次找回冻结的 State
        thread_id = f"test-{uuid.uuid4()}"
        config    = {"configurable": {"thread_id": thread_id}}

        initial_state = {
            "messages":        [],
            "doc_file_path":  DOC_FILE_PATH,
            "calc_book_id":         CALC_BOOK_ID,
            "submission_id":   submission_id,
            "designer_id":      student_uuid,
            "tenant_id":       "tenant_default",
            "session_id":      "test-session",
            "reviewer_decision": None,
            "fallback_used":   False,
            "sandbox_skipped": False,
        }

        # ══ 第一次 ainvoke：跑到 reviewer_review_node 的 interrupt() 自动暂停 ══
        print("=" * 60)
        print("第一次 ainvoke：启动图，等待 interrupt 暂停...")
        print("=" * 60)
        result1 = await graph.ainvoke(initial_state, config=config)

        # interrupt() 暂停后，ainvoke 提前返回，State 已存入 MemorySaver
        # result1 包含截止到暂停时刻的所有 state 字段
        summary = result1.get("pre_review_summary", {})
        print(f"\n图已暂停（interrupt 触发）")
        print(f"AI 预评总分：{summary.get('total_score')} / {summary.get('full_score')}")
        print(f"需复核题数：{summary.get('needs_review_count')}")
        print(f"高频问题数量：{len(result1.get('issue_tags', []))}")
        print(f"\n>>> 此刻图冻结，等待校审人决策 <<<\n")

        # ══ 模拟校审人操作：构造 decision，第二次 ainvoke 恢复图 ══════
        decision = {
            "action":        "approve",   # 或 "modify"，见说明②
            "modifications": [],
            "reviewer_id":    reviewer_uuid,  # reviewed_by 有 FK，必须是 users 里的真实 UUID
        }

        print("=" * 60)
        print("第二次 ainvoke：Command(resume=decision)，恢复图执行...")
        print("=" * 60)
        result2 = await graph.ainvoke(Command(resume=decision), config=config)

        final = result2.get("final_results", [])
        print(f"\n图执行完毕")
        print(f"最终校验题数：{len(final)}")
        for q in final:
            print(f"  题{q['item_no']} [{q['item_type']}] "
                  f"最终得分 {q['final_score']}/{q['full_score']}")


    asyncio.run(main())
