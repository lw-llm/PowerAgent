# backend/api/v1/calc.py

import asyncio
import os
import tempfile
import uuid

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status
from pydantic import BaseModel
from langgraph.types import Command
from sqlalchemy import text

from backend.agents.calc.graph import build_calc_graph
from backend.agents.calc.nodes import parse_calc_docx
from backend.agents.calc.section_types import classify_section
from backend.dependencies import get_current_user, require_roles, AsyncSessionLocal
from backend.core.memory import build_config, build_thread_id
from backend.core.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)

# 模块级编译图（首次用到时才编译：lifespan 初始化持久化检查点后才建图，
# 否则模块导入期就把 MemorySaver 焊死，重启后的签审暂停态会丢）
_graph = None


def _get_calc_graph():
    global _graph
    if _graph is None:
        _graph = build_calc_graph()
    return _graph

# 持有 background task 引用，防止 asyncio GC 回收未完成的任务
_background_tasks: set[asyncio.Task] = set()


@router.get("/books")
async def list_calc_books(current_user: dict = Depends(get_current_user)):
    """
    可提交的标准计算书清单（设计人下拉选择用）。
    对外只暴露业务编号 book_code 与标题；UUID 留在内部做外键与日志关联。
    """
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            text("""
                SELECT b.id, b.book_code, b.title, b.description,
                       COUNT(i.id) AS item_count,
                       COALESCE(SUM(i.score), 0) AS total_score
                FROM calc_books b
                LEFT JOIN check_items i ON i.calc_book_id = b.id
                WHERE b.tenant_id = :tenant_id AND b.is_active
                GROUP BY b.id, b.book_code, b.title, b.description
                ORDER BY b.book_code, b.title
            """),
            {"tenant_id": current_user["tenant_id"]},
        )).mappings().all()

    return {
        "total": len(rows),
        "items": [
            {
                "book_code": r["book_code"],
                "title": r["title"],
                "description": r["description"],
                "item_count": int(r["item_count"]),
                "total_score": int(r["total_score"]),
            }
            for r in rows
        ],
    }


@router.post("/books", status_code=201)
async def create_calc_book(
    book_code: str = Form(..., description="卷编号，如 10KV-PD-YC-002"),
    title: str = Form(..., description="卷名称"),
    description: str | None = Form(None, description="备注"),
    score_per_item: int = Form(10, description="每条分值"),
    file: UploadFile = File(..., description="标准计算书 .docx，按其章节生成条目"),
    current_user: dict = Depends(get_current_user),
):
    """
    用一份标准计算书新建「标准核查卷」。
    编号不是提交时手填的，而是随卷一起创建（租户内唯一），建完就出现在 /calc/books 下拉里。
    条目按章节自动分流：设计输入 / 负荷计算 → input_param（能抽到数值规格时）；
    公式 / 校验 / 结果表 → formula_table；其余 → calc_process。
    """
    code = (book_code or "").strip()
    name = (title or "").strip()

    if not (2 <= len(code) <= 64) or any(c.isspace() for c in code):
        raise HTTPException(400, "编号需 2~64 个字符且不含空格")
    if not name:
        raise HTTPException(400, "名称不能为空")
    if not (file.filename or "").endswith(".docx"):
        raise HTTPException(400, "仅支持 .docx 格式")
    if not (1 <= score_per_item <= 100):
        raise HTTPException(400, "每条分值需在 1~100 之间")

    # 先查重，给出明确文案；并发下的唯一约束冲突在下面兜住
    async with AsyncSessionLocal() as session:
        dup = (await session.execute(
            text("SELECT 1 FROM calc_books WHERE tenant_id = :t AND book_code = :c"),
            {"t": current_user["tenant_id"], "c": code},
        )).fetchone()
    if dup:
        raise HTTPException(409, f"编号 {code} 已存在，换一个编号或直接在下拉里选它")

    tmp_path = os.path.join(tempfile.gettempdir(), f"book_{uuid.uuid4()}.docx")
    with open(tmp_path, "wb") as f:
        f.write(await file.read())

    try:
        sections = await asyncio.to_thread(parse_calc_docx, tmp_path)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not sections:
        raise HTTPException(
            400,
            "没能从文档里识别出章节，请确认章节标题形如「1 设计输入」「第二章 负荷计算」，且章节号连续",
        )

    items = []
    for sec in sections:
        body = (sec["designer_input"] or "").strip()
        item_type, expected_value = classify_section(sec["header_text"], body)
        items.append({
            "item_no":    sec["item_no"],
            "item_type":  item_type,
            # 条目内容 = 章节标题 + 正文摘要，作为校审时的核查范围
            "content":    sec["header_text"] if not body else f"{sec['header_text']}\n{body[:200]}",
            "expected_value": expected_value,
            "score":      score_per_item,
        })

    book_id = str(uuid.uuid4())
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""INSERT INTO calc_books
                        (id, tenant_id, book_code, title, description, created_by, is_active)
                        VALUES (:id, :t, :code, :title, :desc, :by, TRUE)"""),
                {
                    "id": book_id, "t": current_user["tenant_id"], "code": code,
                    "title": name, "desc": description, "by": current_user["user_id"],
                },
            )
            for it in items:
                await session.execute(
                    text("""INSERT INTO check_items
                            (id, tenant_id, calc_book_id, item_no, item_type,
                             content, expected_value, score)
                            VALUES (:id, :t, :book, :no, :type,
                                    :content, :expected_value, :score)"""),
                    {
                        "id": str(uuid.uuid4()), "t": current_user["tenant_id"], "book": book_id,
                        "no": it["item_no"], "type": it["item_type"],
                        "content": it["content"], "expected_value": it["expected_value"],
                        "score": it["score"],
                    },
                )
            await session.commit()
    except Exception as e:                      # 唯一约束并发冲突
        if "uq_calc_books_tenant_book_code" in str(e) or "duplicate key" in str(e):
            raise HTTPException(409, f"编号 {code} 已存在，换一个编号或直接在下拉里选它")
        raise

    logger.info("calc.book_created", book_code=code, item_count=len(items),
                created_by=current_user["user_id"])

    return {
        "book_code":   code,
        "title":       name,
        "item_count":  len(items),
        "total_score": sum(i["score"] for i in items),
        "items": [
            {"item_no": i["item_no"], "item_type": i["item_type"], "score": i["score"],
             "content": i["content"][:60]}
            for i in items
        ],
    }


@router.post("/submit", status_code=202)
async def submit_calc_book(
    book_code: str | None = Form(None, description="计算书业务编号，如 35KV-DQ-YC-001"),
    calc_book_id: str | None = Form(None, description="计算书内部 UUID（兼容旧调用）"),
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    """
    设计人员提交计算书 Word，触发 AI 按题型分流校验（异步后台）。
    立即返回 202 和 submission_id，校验在后台异步完成。

    计算书用业务编号 book_code 指定；老调用方仍可传内部 UUID。
    """
    if not (file.filename or "").endswith(".docx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持 .docx 格式",
        )

    submission_id = str(uuid.uuid4())
    designer_id    = current_user["user_id"]
    tmp_path      = os.path.join(tempfile.gettempdir(), f"{submission_id}.docx")

    # 把上传文件保存到临时目录
    content = await file.read()
    with open(tmp_path, "wb") as f:
        f.write(content)

    # ── 解析计算书：优先业务编号 book_code，兼容内部 UUID ─────────────
    async with AsyncSessionLocal() as session:
        if book_code:
            calc_book_row = (await session.execute(
                text("""SELECT id, title FROM calc_books
                        WHERE book_code = :code AND tenant_id = :tenant_id AND is_active"""),
                {"code": book_code.strip(), "tenant_id": current_user["tenant_id"]},
            )).fetchone()
        elif calc_book_id:
            calc_book_row = (await session.execute(
                text("""SELECT id, title FROM calc_books
                        WHERE id = :calc_book_id AND tenant_id = :tenant_id"""),
                {"calc_book_id": calc_book_id, "tenant_id": current_user["tenant_id"]},
            )).fetchone()
        else:
            calc_book_row = None

    if not calc_book_row:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        if book_code:
            detail = f"计算书编号不存在或已停用（{book_code}），请在计算书列表中重新选择。"
        elif calc_book_id:
            detail = (f"计算书 ID 不存在（{calc_book_id}）。"
                      "本地开发环境请先运行 python scripts/seed_standard_calc.py。")
        else:
            detail = "缺少计算书标识：请传 book_code（推荐）或 calc_book_id。"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

    calc_book_id = str(calc_book_row[0])

    # ── 检查是否已有提交记录（同一设计人员同一计算书只能有一份）──────────
    existing_id: str | None = None
    async with AsyncSessionLocal() as session:
        row = (await session.execute(
            text("""
                SELECT id, status FROM calc_submissions
                WHERE calc_book_id = :calc_book_id AND designer_id = :designer_id
            """),
            {"calc_book_id": calc_book_id, "designer_id": designer_id},
        )).fetchone()

    if row:
        _existing_id, _existing_status = str(row[0]), row[1]
        if _existing_status in ("pending_review", "reviewed", "published"):
            # 已有待确认或已发布的结果，拒绝重新提交
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该计算书已有待确认或已发布的校验结果，无法重新提交。",
            )
        # ai_processing 或 submitted 状态：允许重提（删旧记录）
        existing_id = _existing_id

    # ── 写入提交记录 ───────────────────────────────────
    async with AsyncSessionLocal() as session:
        async with session.begin():
            if existing_id:
                await session.execute(
                    text("DELETE FROM calc_submissions WHERE id = :id"),
                    {"id": existing_id},
                )
            await session.execute(
                text("""
                    INSERT INTO calc_submissions
                        (id, tenant_id, calc_book_id, designer_id, status, submitted_at)
                    VALUES
                        (:id, :tenant_id, :calc_book_id, :designer_id, 'ai_processing', NOW())
                """),
                {
                    "id":         submission_id,
                    "tenant_id":  current_user["tenant_id"],
                    "calc_book_id":    calc_book_id,
                    "designer_id": designer_id,
                },
            )

    config = build_config(current_user["user_id"], submission_id)
    print(f'config: {config}')

    initial_state = {
        "messages":           [],
        "designer_id":         current_user["user_id"],
        "tenant_id":          current_user["tenant_id"],
        "session_id":         submission_id,
        "calc_book_id":            calc_book_id,
        "submission_id":      submission_id,
        "doc_file_path":     tmp_path,
        "parsed_items":   [],
        "param_results":  [],
        "calc_results": [],
        "formula_results":       [],
        "pre_review_summary": {},
        "issue_tags":        [],
        "issue_tags_summary": "",
        "reviewer_decision":   None,
        "final_results":      [],
        "structured_output":  None,
        "fallback_used":      False,
        "reviewer_notified":   False,
        "published":          False,
    }

    # ── 后台任务的 done callback ─────────────────────────
    def _on_task_done(t: asyncio.Task):
        _background_tasks.discard(t)   # 从 set 移除，允许 GC
        task_failed = not t.cancelled() and t.exception() is not None

        if task_failed:
            logger.error(
                "exam.background_task_failed",
                submission_id=submission_id,
                error=str(t.exception()),
                exc_info=t.exception(),
            )

        async def _cleanup():
            if task_failed:
                # 校验失败时，把状态回滚为 submitted，允许设计人员重新提交
                try:
                    async with AsyncSessionLocal() as db_sess:
                        async with db_sess.begin():
                            await db_sess.execute(
                                text("""
                                    UPDATE calc_submissions
                                    SET status = 'submitted', updated_at = NOW()
                                    WHERE id = :sid AND status = 'ai_processing'
                                """),
                                {"sid": submission_id},
                            )
                except Exception as db_err:
                    logger.warning(
                        "exam.status_reset_failed",
                        submission_id=submission_id,
                        error=str(db_err),
                    )
            # 无论成败都清理临时文件
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

        cleanup_task = asyncio.ensure_future(_cleanup())
        _background_tasks.add(cleanup_task)
        cleanup_task.add_done_callback(_background_tasks.discard)

    # ── 启动后台校验任务 ───────────────────────────────
    # graph.ainvoke 会在 reviewer_review_node 处 interrupt，自动返回；
    # 此时 task 完成，_on_task_done 被调用；图状态存在检查点里等待恢复
    task = asyncio.create_task(_get_calc_graph().ainvoke(initial_state, config=config))
    _background_tasks.add(task)
    task.add_done_callback(_on_task_done)

    logger.info(
        "exam.submitted",
        submission_id=submission_id,
        designer_id=current_user["user_id"],
        calc_book_id=calc_book_id,
    )

    return {
        "submission_id": submission_id,
        "status":        "ai_processing",
        "message":       "计算书已提交，AI 正在校验中，完成后等待校审人确认。",
    }


@router.get("/my-submissions")
async def list_my_submissions(
    current_user: dict = Depends(get_current_user),
):
    """设计人员查询自己所有的计算书提交记录"""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT es.id AS submission_id, e.title AS calc_title,
                       es.calc_book_id, es.status, es.submitted_at
                FROM calc_submissions es
                LEFT JOIN calc_books e ON e.id = es.calc_book_id
                WHERE es.designer_id = :designer_id
                ORDER BY es.submitted_at DESC
                LIMIT 20
            """),
            {"designer_id": current_user["user_id"]},
        )
        rows = result.mappings().all()

    return {
        "items": [
            {
                "submission_id": str(r["submission_id"]),
                "calc_book_id":       str(r["calc_book_id"]),
                "calc_title":    r["calc_title"] or "",
                "status":        r["status"],
                "submitted_at":  r["submitted_at"].isoformat() if r["submitted_at"] else None,
            }
            for r in rows
        ]
    }


@router.get("/my-submissions/{submission_id}")
async def get_my_submission(
    submission_id: str,
    current_user:  dict = Depends(get_current_user),
):
    """
    设计人员查询校验状态与结果。
    - 未发布（ai_processing / pending_review）：只返回状态，等待
    - 已发布（published）：返回完整校验结果（逐条 + 高频问题）
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT id, status, issue_tags, issue_tags_summary
                FROM calc_submissions
                WHERE id = :sid AND designer_id = :designer_id
            """),
            {"sid": submission_id, "designer_id": current_user["user_id"]},
        )
        row = result.mappings().fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="提交记录不存在")

    # 未发布：只返回状态，让设计人员继续轮询
    if row["status"] != "published":
        return {"submission_id": submission_id, "status": row["status"]}

    # 已发布：从 calc_reviews 读取完整结果
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT er.item_id, er.item_type, er.clause_tag,
                       er.designer_input, er.ai_score, er.ai_feedback,
                       er.reviewer_score, er.reviewer_comment, er.final_score,
                       er.needs_review, er.ai_raw_result,
                       q.item_no, q.content, q.expected_value, q.score AS full_score
                FROM calc_reviews er
                JOIN check_items q ON q.id = er.item_id
                WHERE er.submission_id = :sid
                ORDER BY q.item_no
            """),
            {"sid": submission_id},
        )
        reviews = result.mappings().all()

    by_question      = []
    total_score      = 0
    full_score_total = 0

    for r in reviews:
        import json as _json
        raw = r["ai_raw_result"] or {}
        if isinstance(raw, str):
            try:
                raw = _json.loads(raw)
            except Exception:
                raw = {}
        final = r["final_score"] if r["final_score"] is not None else r["ai_score"]
        by_question.append({
            "item_id":       str(r["item_id"]),
            "item_no":       r["item_no"],
            "item_type":     r["item_type"],
            "full_score":        r["full_score"],
            "score":             r["ai_score"],
            "final_score":       final,
            "designer_input":    r["designer_input"] or "",
            "expected_value":    r["expected_value"] or "",
            "ai_feedback":       r["ai_feedback"] or "",
            "reviewer_comment":   r["reviewer_comment"] or "",
            "needs_review":      r["needs_review"],
            "check_results":     raw.get("check_results", []),
            "quality_feedback":  raw.get("quality_feedback", []),
        })
        total_score      += final or 0
        full_score_total += r["full_score"] or 0

    issue_tags         = row["issue_tags"] if isinstance(row["issue_tags"], list) else []
    issue_tags_summary = row["issue_tags_summary"] or ""

    return {
        "submission_id": submission_id,
        "status":        "published",
        "pre_review_summary": {
            "total_score": total_score,
            "full_score":  full_score_total,
            "score_rate":  round(total_score / full_score_total, 4) if full_score_total else 0,
            "by_question": by_question,
        },
        "issue_tags":         issue_tags,
        "issue_tags_summary": issue_tags_summary,
    }



@router.get("/submissions/{submission_id}/review")
async def get_submission_review(
    submission_id: str,
    current_user:  dict = Depends(require_roles("reviewer", "admin")),
):
    """校审人获取 AI 预校验详情（从检查点读取图暂停时的 State）"""
    config = {"configurable": {"thread_id": await _get_thread_id(submission_id, current_user["tenant_id"])}}

    try:
        state_snapshot = await _get_calc_graph().aget_state(config)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"找不到该提交记录的校验状态：{e}")

    if not state_snapshot or not state_snapshot.values:
        raise HTTPException(status_code=404, detail="校验尚未完成或记录不存在")

    sv = state_snapshot.values
    return {
        "submission_id":       submission_id,
        "designer_id":          sv.get("designer_id", ""),
        "pre_review_summary":  sv.get("pre_review_summary", {}),
        "issue_tags":         sv.get("issue_tags", []),
        "issue_tags_summary": sv.get("issue_tags_summary", ""),
    }

# ── 辅助函数：从 DB 获取 thread_id ─────────────────────

async def _get_thread_id(submission_id: str, tenant_id: str, *, pending_only: bool = False) -> str:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT designer_id, status FROM calc_submissions "
                 "WHERE id = :sid AND tenant_id = :tenant_id"),
            {"sid": submission_id, "tenant_id": tenant_id},
        )
        row = result.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="提交记录不存在")
    if pending_only and row.status != "pending_review":
        raise HTTPException(status_code=409, detail="仅待签审的提交可以确认")
    return build_thread_id(str(row.designer_id), submission_id)


@router.get("/pending-reviews")
async def get_pending_reviews(
    current_user: dict = Depends(require_roles("reviewer", "admin")),
):
    """校审人获取所有待确认的提交（status=pending_review）"""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT
                    es.id           AS submission_id,
                    es.designer_id,
                    u.username      AS designer_name,
                    e.title         AS calc_title,
                    es.submitted_at
                FROM calc_submissions es
                JOIN users u ON u.id = es.designer_id
                JOIN calc_books e ON e.id = es.calc_book_id
                WHERE es.tenant_id = :tenant_id
                  AND es.status    = 'pending_review'
                ORDER BY es.submitted_at DESC
            """),
            {"tenant_id": current_user["tenant_id"]},
        )
        rows = result.mappings().all()

    items = []
    for row in rows:
        submission_id = str(row["submission_id"])
        pre_review    = {"total_score": 0, "full_score": 0, "needs_review_count": 0}
        issue_tags   = []

        # 从检查点读取 AI 预校验结果（图暂停时保存的 State）
        try:
            thread_id = build_thread_id(str(row["designer_id"]), submission_id)
            config    = {"configurable": {"thread_id": thread_id}}
            snapshot  = await _get_calc_graph().aget_state(config)
            if snapshot and snapshot.values:
                sv         = snapshot.values
                summary    = sv.get("pre_review_summary", {})
                pre_review = {
                    "total_score":        summary.get("total_score", 0),
                    "full_score":         summary.get("full_score", 0),
                    "needs_review_count": summary.get("needs_review_count", 0),
                }
                issue_tags = sv.get("issue_tags", [])
        except Exception as _e:
            logger.warning("exam.pending_review_state_read_failed",
                           submission_id=submission_id, error=str(_e))

        items.append({
            "submission_id": submission_id,
            "designer_name":  row["designer_name"],
            "calc_title":    row["calc_title"],
            "submitted_at":  row["submitted_at"].isoformat() if row["submitted_at"] else None,
            "pre_review":    pre_review,
            "issue_tags":   issue_tags[:3],  # 列表只显示前 3 个
        })

    return {"items": items, "total": len(items)}


class ConfirmRequest(BaseModel):
    action:        str
    modifications: list[dict] = []


@router.post("/submissions/{submission_id}/confirm")
async def confirm_review(
    submission_id: str,
    req:           ConfirmRequest,
    current_user:  dict = Depends(require_roles("reviewer", "admin")),
):
    """
    校审人确认校验结果，恢复 interrupt，触发 apply_reviewer_decision 与 publish_results。
    """
    if req.action not in ("approve", "modify"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="action 只能是 approve 或 modify",
        )

    thread_id = await _get_thread_id(submission_id, current_user["tenant_id"], pending_only=True)
    config    = {"configurable": {"thread_id": thread_id}}

    decision = {
        "action":        req.action,
        "modifications": req.modifications,
        "reviewer_id":    current_user["user_id"],
    }

    try:
        # Command(resume=decision) 让图从 reviewer_review_node 的 interrupt() 处继续
        result = await _get_calc_graph().ainvoke(Command(resume=decision), config=config)
    except KeyError as e:
        # 检查点没初始化成功时，服务重启后旧提交的 checkpoint 已丢失，无法 resume
        logger.error("exam.confirm_state_lost", submission_id=submission_id, key=str(e))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="签审状态已丢失（服务可能重启过），请让设计人重新提交计算书后再签审。",
        )
    except Exception as e:
        logger.error("exam.confirm_failed", submission_id=submission_id, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"发布失败：{e}",
        )

    structured = result.get("structured_output", {}) or {}

    logger.info(
        "calc.published",
        submission_id=submission_id,
        reviewer_id=current_user["user_id"],
        final_score=structured.get("final_score", 0),
    )

    return {
        "submission_id":       submission_id,
        "status":              "published",
        "final_score":         structured.get("final_score", 0),
        "full_score":          structured.get("full_score", 0),
        "score_rate":          structured.get("score_rate", 0),
        "issue_tags":         structured.get("issue_tags", []),
        "issue_tags_summary": structured.get("issue_tags_summary", ""),
    }

