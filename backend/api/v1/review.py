# backend/api/v1/review.py

import asyncio
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from langgraph.types import Command
from pydantic import BaseModel
from sqlalchemy import text

from backend.agents.review.graph import build_review_graph
from backend.core.logger import get_logger
from backend.dependencies import AsyncSessionLocal, get_current_user, require_roles

router = APIRouter()
logger = get_logger(__name__)


def _review_thread_id(review_id: str) -> str:
    """HITL 检查点的 thread_id：一次校审一个线程，确认时靠它找回暂停的 State。"""
    return f"review_{review_id}"

# ── 线程本地图：每个线程一份独立的图实例，避免并发竞争 ──
import threading
_graph_local = threading.local()

def _get_graph():
    """获取线程本地的图实例（当前线程没有就编译一个）。"""
    if not hasattr(_graph_local, "graph"):
        _graph_local.graph = build_review_graph()
    return _graph_local.graph

# ── GC 保护：模块级集合持有后台任务的强引用，防止被垃圾回收 ──
_background_tasks: set[asyncio.Task] = set()
DESIGN_REVIEW_TIMEOUT_SECONDS = 15 * 60          # 校审超时阈值：15 分钟


async def _mark_review_failed(review_id: str, error_msg: str) -> None:
    """把仍处于 processing 的记录标记为 failed（幂等：仅当当前是 processing 才改）。"""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                UPDATE design_reviews
                SET status = 'failed', error_msg = :error_msg, updated_at = NOW()
                WHERE id = :review_id AND status = 'processing'
            """),
            {"review_id": review_id, "error_msg": error_msg[:1000]},
        )
        await session.commit()


@router.post("/upload", status_code=202)         # 202 Accepted：已接受、正在处理
async def upload_design_doc(
    file: UploadFile = File(...),                # 上传的文件
    current_user: dict = Depends(get_current_user),   # 鉴权：拿到当前用户
):
    """上传 PDF / Word（.docx）设计文件，触发异步校审，立即返回 review_id。"""
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in (".pdf", ".docx"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 或 Word（.docx）格式，.doc 请先另存为 .docx")

    review_id  = str(uuid.uuid4())
    designer_id = current_user["user_id"]
    tenant_id  = current_user["tenant_id"]

    # 1. 读取并校验文件（用 await 读，避免阻塞事件循环）
    MAX_DESIGN_DOC_SIZE = 20 * 1024 * 1024       # 20MB 上限
    file_bytes = await file.read()
    if len(file_bytes) > MAX_DESIGN_DOC_SIZE:
        raise HTTPException(status_code=413, detail="文件过大，最大支持 20MB")
    if not file_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")

    # 暂存到临时目录（保留原扩展名，解析器按扩展名分派）
    import tempfile
    tmp_path = os.path.join(tempfile.gettempdir(), f"{review_id}_upload{suffix}")
    with open(tmp_path, "wb") as f:
        f.write(file_bytes)
    logger.info("upload_design_doc.file_saved", review_id=review_id, tmp_path=tmp_path,
                suffix=suffix)

    # 2. 写入 design_reviews 初始记录（status=processing）
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO design_reviews (id, tenant_id, designer_id, doc_minio_path, status)
                VALUES (:id, :tenant_id, :designer_id, :doc_minio_path, 'processing')
            """),
            {"id": review_id, "tenant_id": tenant_id, "designer_id": designer_id,
             "doc_minio_path": f"design_docs/{designer_id}/{review_id}{suffix}"},
        )
        await session.commit()

    # 3. 准备初始 State，后台启动图执行
    initial_state = {
        "messages": [], "designer_id": designer_id, "tenant_id": tenant_id,
        "review_id": review_id, "doc_minio_path": "", "doc_local_path": tmp_path,
        "raw_text": "", "page_count": 0, "structured": None,
        "dimension_scores": [], "weighted_score": 0.0, "issues": [],
        "summary": None, "fallback_used": False, "structured_output": None,
        "reviewer_decision": None,
    }

    def _on_task_done(t: asyncio.Task):
        """任务结束回调：移除引用、清理临时文件、失败则标记 failed。"""
        _background_tasks.discard(t)                  # 从集合移除（释放强引用）
        if os.path.exists(tmp_path):                  # 清理临时文件
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        mark_failed_msg = None
        if t.cancelled():                             # 任务被取消（如服务重启）
            mark_failed_msg = "校审任务被服务重启中断，请重试。"
            logger.warning("review.background_task_cancelled", review_id=review_id)
        else:
            exc = t.exception()                       # 任务抛了异常
            if exc:
                mark_failed_msg = f"校审任务执行失败：{exc}"
                logger.error("review.background_task_failed", review_id=review_id,
                             error=str(exc), exc_info=exc)
        if mark_failed_msg:                           # 异步把记录标记为 failed
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(_mark_review_failed(review_id, mark_failed_msg))
            except RuntimeError:
                pass                                  # 循环已关闭：下次查询走超时兜底

    graph = _get_graph()                              # 拿线程本地图
    config = {"configurable": {"thread_id": _review_thread_id(review_id)}}  # HITL 恢复用
    task = asyncio.create_task(graph.ainvoke(initial_state, config=config))
    _background_tasks.add(task)                       # GC 保护：持有强引用
    task.add_done_callback(_on_task_done)             # 注册完成回调
    logger.info("upload_design_doc.task_started", review_id=review_id)

    return {                                          # 立即返回（不等校审完成）
        "review_id": review_id, "status": "processing",
        "message": "设计文件已上传，正在校审中，预计 30-60 秒完成。",
    }


@router.get("/reviews/pending")
async def list_pending_design_reviews(
    current_user: dict = Depends(require_roles("reviewer", "admin")),
):
    """校审人待办：AI 预审完成、等待人工确认的设计文件校审记录。"""
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            text("""
                SELECT r.id, r.created_at, r.scores, r.issues, r.summary,
                       u.username AS designer_name
                FROM design_reviews r
                LEFT JOIN users u ON u.id = r.designer_id
                WHERE r.tenant_id = :tenant_id AND r.status = 'pending_review'
                ORDER BY r.created_at ASC
            """),
            {"tenant_id": current_user["tenant_id"]},
        )).mappings().all()

    def _json(v):
        if v is None:
            return {}
        if isinstance(v, (dict, list)):
            return v
        import json as _json_mod
        return _json_mod.loads(v)

    items = []
    for r in rows:
        scores = _json(r["scores"])
        issues = _json(r["issues"]) or []
        items.append({
            "review_id":      str(r["id"]),
            "designer_name":  r["designer_name"] or "",
            "created_at":     r["created_at"].isoformat() if r["created_at"] else None,
            "weighted_score": scores.get("weighted_score", 0),
            "issue_count":    len(issues),
            "high_issue_count": sum(1 for i in issues if i.get("priority") == "high"),
            "review_conclusion": (_json(r["summary"]) or {}).get("review_conclusion", ""),
        })
    return {"items": items, "total": len(items)}


@router.get("/reviews/{review_id}")
async def get_review(review_id: str, current_user: dict = Depends(get_current_user)):
    """查询校审状态/结果。设计人看自己的，校审人可看本租户全部。"""
    is_reviewer = current_user.get("role") in ("reviewer", "admin")

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT r.id, r.status, r.scores, r.issues, r.summary, r.error_msg,
                       r.created_at, r.updated_at, r.designer_id,
                       r.reviewer_comment, r.final_scores, r.reviewed_at,
                       u.username AS designer_name
                FROM design_reviews r
                LEFT JOIN users u ON u.id = r.designer_id
                WHERE r.id = :review_id AND r.tenant_id = :tenant_id
            """),
            {"review_id": review_id, "tenant_id": current_user["tenant_id"]},
        )
        row = result.mappings().fetchone()

    if not row:                                       # 不存在或不属于本租户
        raise HTTPException(status_code=404, detail="校审记录不存在")
    if not is_reviewer and str(row["designer_id"]) != current_user["user_id"]:
        raise HTTPException(status_code=403, detail="无权查看他人的校审记录")

    if row["status"] == "processing":
        # 超时兜底：防止后台任务中断后长期卡 processing
        last_ts = row["updated_at"] or row["created_at"]
        if isinstance(last_ts, datetime):
            elapsed = (datetime.now(timezone.utc) - last_ts).total_seconds()
            if elapsed >= DESIGN_REVIEW_TIMEOUT_SECONDS:
                timeout_msg = "校审任务超时或被中断，请重新上传后重试。"
                await _mark_review_failed(review_id, timeout_msg)
                return {"review_id": review_id, "status": "failed", "error_msg": timeout_msg}
        return {"review_id": review_id, "status": "processing"}

    if row["status"] == "failed":
        return {"review_id": review_id, "status": "failed",
                "error_msg": row.get("error_msg") or "校审任务失败，请重新上传。"}

    # pending_review / published：JSONB 列已被 asyncpg 自动反序列化，无需 json.loads
    def _to_dict(v):
        if v is None:
            return {}
        if isinstance(v, (dict, list)):
            return v
        import json as _json
        return _json.loads(v)

    scores_data = _to_dict(row["scores"])
    final_scores = row["final_scores"]
    return {
        "review_id":        review_id,
        "status":           row["status"],
        "designer_name":    row["designer_name"] or "",
        "weighted_score":   scores_data.get("weighted_score", 0),
        "dimension_scores": scores_data.get("dimension_scores", []),
        "issues":           _to_dict(row["issues"]),
        "summary":          _to_dict(row["summary"]),
        "final_scores":     _to_dict(final_scores) if final_scores else None,
        "reviewer_comment": row["reviewer_comment"] or "",
        "reviewed_at":      row["reviewed_at"].isoformat() if row["reviewed_at"] else None,
    }


class ReviewConfirmRequest(BaseModel):
    """校审人对 AI 预审报告的确认/改分。"""
    action:           str = "approve"                 # approve | modify
    reviewer_comment: str = ""
    modifications:    list[dict] = []                 # [{key|dimension, score, comment}]


@router.post("/reviews/{review_id}/confirm")
async def confirm_design_review(
    review_id: str,
    req: ReviewConfirmRequest,
    current_user: dict = Depends(require_roles("reviewer", "admin")),
):
    """
    校审人确认 AI 预审报告：恢复暂停的图，写入终评并置为 published。

    图挂 MemorySaver，进程重启后检查点会丢——这种情况返回 409，让设计人重提。
    """
    if req.action not in ("approve", "modify"):
        raise HTTPException(400, "action 只能是 approve 或 modify")
    if req.action == "modify" and not req.modifications:
        raise HTTPException(400, "modify 至少要给一个维度的修改")

    async with AsyncSessionLocal() as session:
        row = (await session.execute(
            text("""SELECT status FROM design_reviews
                    WHERE id = :review_id AND tenant_id = :tenant_id"""),
            {"review_id": review_id, "tenant_id": current_user["tenant_id"]},
        )).fetchone()
    if not row:
        raise HTTPException(404, "校审记录不存在")
    if row[0] != "pending_review":
        raise HTTPException(409, f"该记录当前状态为 {row[0]}，只能确认 pending_review 的记录")

    decision = {
        "action":           req.action,
        "reviewer_id":      current_user["user_id"],
        "reviewer_comment": req.reviewer_comment,
        "modifications":    req.modifications,
    }
    config = {"configurable": {"thread_id": _review_thread_id(review_id)}}
    graph = _get_graph()

    try:
        await graph.ainvoke(Command(resume=decision), config=config)
    except Exception as e:
        logger.error("review_confirm.resume_failed", review_id=review_id, error=str(e))
        raise HTTPException(
            409,
            "校验状态已丢失（服务重启或已被确认过），请让设计人重新提交后再复核。",
        )

    async with AsyncSessionLocal() as session:
        saved = (await session.execute(
            text("""SELECT final_scores, reviewer_comment, reviewed_at, status
                    FROM design_reviews WHERE id = :review_id"""),
            {"review_id": review_id},
        )).mappings().fetchone()

    fs = saved["final_scores"] if saved else None
    if isinstance(fs, str):
        import json as _json
        fs = _json.loads(fs)

    logger.info("review_confirm.done", review_id=review_id, action=req.action)
    return {
        "review_id":        review_id,
        "status":           saved["status"] if saved else "published",
        "reviewer_comment": (saved["reviewer_comment"] if saved else "") or "",
        "reviewed_at":      saved["reviewed_at"].isoformat() if saved and saved["reviewed_at"] else None,
        "final_scores":     fs or {},
    }


@router.delete("/reviews/{review_id}", status_code=204)
async def delete_review(review_id: str, current_user: dict = Depends(get_current_user)):
    """删除校审记录（WHERE 带 designer_id，只能删自己的）。"""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                DELETE FROM design_reviews
                WHERE id = :review_id AND designer_id = :designer_id
            """),
            {"review_id": review_id, "designer_id": current_user["user_id"]},
        )
        await session.commit()
    if result.rowcount == 0:                          # 没删到任何行 = 不存在/无权限
        raise HTTPException(status_code=404, detail="记录不存在")


@router.get("/reviews")
async def list_reviews(current_user: dict = Depends(get_current_user)):
    """列出本人历史校审记录（摘要，按时间倒序）。"""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT id, status, created_at,
                       COALESCE((final_scores::jsonb ->> 'weighted_score')::float,
                                (scores::jsonb ->> 'weighted_score')::float) AS weighted_score
                FROM design_reviews
                WHERE designer_id = :designer_id
                ORDER BY created_at DESC
                LIMIT 50
            """),
            {"designer_id": current_user["user_id"]},
        )
        rows = result.mappings().all()

    items = [
        {"review_id": row["id"], "status": row["status"],
         "created_at": row["created_at"].isoformat() if row["created_at"] else None,
         "weighted_score": row["weighted_score"]}
        for row in rows
    ]
    return {"items": items, "total": len(items)}
