# backend/api/v1/qa.py

import json
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse
from langchain_core.messages import HumanMessage
from sqlalchemy import text as sa_text

from backend.agents.qa.graph import build_qa_graph
from backend.core.memory import build_thread_id
from backend.dependencies import get_current_user, AsyncSessionLocal
from backend.core.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)


# ── 请求 / 响应模型 ───────────────────────────────────────────

class ChatRequest(BaseModel):
    session_id:        str        = Field(..., description="会话 ID")
    discipline_id:         str | None = Field(None, description="规范 ID（可选，限定检索范围）")
    message:           str        = Field(..., min_length=1, max_length=2000)
    enable_web_search: bool       = Field(False, description="低置信度时是否先走 Web Search 再给 LLM")


class ChatResponse(BaseModel):
    session_id:    str
    answer:        str
    answer_mode:   str        # "rag" / "web_augmented" / "llm_direct" / "general"
    confidence:    float
    sources:       list[str]
    fallback_used: bool


class SessionMessage(BaseModel):
    role:       str   # "user" / "assistant"
    content:    str
    created_at: str


class HistoryResponse(BaseModel):
    session_id:  str
    messages:    list[SessionMessage]
    summary:     str | None
    total_turns: int


class SessionListItem(BaseModel):
    session_id:    str
    title:         str
    message_count: int
    last_at:       str


class SessionListResponse(BaseModel):
    total: int
    items: list[SessionListItem]


# ── 消息落库 ─────────────────────────────────────────────────
# 为什么不只靠 checkpointer：
#   1) 刷新页面要能按用户列出「我有哪些会话」，checkpointer 只按 thread_id 存，不支持列表查询；
#   2) 会话列表要显示标题、条数、最后时间，这些是业务字段，不该塞进图状态；
#   3) 图状态会被消息窗口裁剪，历史展示要完整原文。
async def _persist_message(
    user: dict,
    session_id: str,
    thread_id: str,
    role: str,
    content: str,
    *,
    answer_mode: str | None = None,
    confidence: float | None = None,
    sources: list[str] | None = None,
) -> None:
    """把一轮问答写进 qa_messages；失败只告警，不影响答题。"""
    if not content:
        return
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                sa_text("""
                    INSERT INTO qa_messages
                        (tenant_id, designer_id, thread_id, session_id, role,
                         content, answer_mode, confidence, sources)
                    VALUES
                        (:tenant_id, :designer_id, :thread_id, :session_id, :role,
                         :content, :answer_mode, :confidence, CAST(:sources AS JSONB))
                """),
                {
                    "tenant_id":   user["tenant_id"],
                    "designer_id": user["user_id"],
                    "thread_id":   thread_id,
                    "session_id":  session_id,
                    "role":        role,
                    "content":     content,
                    "answer_mode": answer_mode,
                    "confidence":  confidence,
                    "sources":     json.dumps(sources or [], ensure_ascii=False),
                },
            )
            await session.commit()
    except Exception as e:
        logger.warning("qa.persist_message_failed | role=%s error=%s", role, e)


async def _evidence_only_answer(
    query: str,
    tenant_id: str,
    discipline_id: str | None,
    session_id: str,
    config: dict | None = None,
) -> ChatResponse | None:
    """纯检索兜底：不走 LLM，直接返回 rerank 后的条文原文，供人工核对。"""
    import asyncio
    import re
    from backend.core.reranker import retrieve

    loop = asyncio.get_running_loop()
    docs, _ = await loop.run_in_executor(
        None,
        lambda: retrieve(query, tenant_id, discipline_id, recall_top_k=10, rerank_top_k=4),
    )
    if not docs:
        return None

    lines = []
    sources = []
    lead_clause = re.compile(r"^第\s*[0-9一二三四五六七八九十百千零〇.]+\s*条(?:之[一二三四五六七八九十]+)?\s*[：:、]?\s*")
    for i, doc in enumerate(docs[:3], 1):
        meta = doc.metadata or {}
        clause = meta.get("clause_no") or ""
        name = meta.get("source_name") or "规范条文"
        # source_name 里已带条号时不再重复拼接（如 “standard_demo 第5.1.2条”）
        label = name if clause and clause in name else f"{name} {clause}".strip()
        body = doc.content.strip()
        body = lead_clause.sub("", body)
        body = " ".join(ln.strip() for ln in body.splitlines() if not ln.strip().startswith("#"))
        lines.append(f"{i}. {label}：{body[:260]}")
        if label not in sources:
            sources.append(label)

    answer = (
        "【检索兜底】模型服务暂时不可用，以下为规范库中检索到的原文条款，"
        "请以正式版本条文为准并由设计人复核：\n" + "\n".join(lines)
    )

    # 兜底回答也写入会话记忆，保证历史记录里能看到这一轮
    if config:
        try:
            from langchain_core.messages import AIMessage
            from backend.agents.qa.graph import build_qa_graph

            await build_qa_graph().aupdate_state(
                config, {"messages": [AIMessage(content=answer)]}, as_node="generate_rag"
            )
        except Exception as e:
            logger.warning("chat.evidence_persist_failed", error=str(e))

    return ChatResponse(
        session_id=session_id,
        answer=answer,
        answer_mode="evidence_only",
        confidence=float(docs[0].score or 0.0),
        sources=sources,
        fallback_used=True,
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    current_user: dict = Depends(get_current_user),
):
    """规范智能问答：发送消息，获取 RAG 或 LLM 直答（非流式）"""
    graph     = build_qa_graph()
    thread_id = build_thread_id(current_user["user_id"], req.session_id)

    initial_state = {
        "messages":            [HumanMessage(content=req.message)],
        "designer_id":          current_user["user_id"],
        "tenant_id":           current_user["tenant_id"],
        "session_id":          req.session_id,
        "discipline_id":           req.discipline_id,
        "query_type":          "PRECISE",     # 占位初始值，classify_query_node 内部会动态覆盖
        "enable_web_search":   req.enable_web_search,
        "web_search_results":  [],            # 每轮重置，防止上轮搜索结果污染本轮 sources
    }
    config: dict = {"configurable": {"thread_id": thread_id}}

    # 先落用户消息：即使模型失败，问题本身也不该消失
    await _persist_message(current_user, req.session_id, thread_id, "user", req.message)

    try:
        result = await graph.ainvoke(initial_state, config=config)
    except Exception as e:
        logger.error("chat.invoke_error", error=str(e), exc_info=True)
        # 模型不可用（余额不足/限流/超时）时降级为“纯检索”：直接回条文原文，不编答案
        try:
            fallback = await _evidence_only_answer(
                req.message, current_user["tenant_id"], req.discipline_id, req.session_id,
                config=config,
            )
            if fallback:
                logger.warning("chat.degraded_to_evidence", session_id=req.session_id)
                await _persist_message(
                    current_user, req.session_id, thread_id, "assistant", fallback.answer,
                    answer_mode=fallback.answer_mode, confidence=fallback.confidence,
                    sources=fallback.sources,
                )
                return fallback
        except Exception as fe:
            logger.error("chat.evidence_fallback_failed", error=str(fe))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"agent": "qa", "code": "AGENT_ERROR", "message": str(e)[:300]},
        )

    answer = result.get("answer", "")
    await _persist_message(
        current_user, req.session_id, thread_id, "assistant", answer,
        answer_mode=result.get("answer_mode", "llm_direct"),
        confidence=result.get("confidence", 0.0),
        sources=result.get("sources", []),
    )

    return ChatResponse(
        session_id=req.session_id,
        answer=answer,
        answer_mode=result.get("answer_mode", "llm_direct"),
        confidence=result.get("confidence", 0.0),
        sources=result.get("sources", []),
        fallback_used=result.get("fallback_used", False),
    )

@router.post("/chat/stream")
async def chat_stream(
    req: ChatRequest,
    current_user: dict = Depends(get_current_user),
):
    """规范智能问答流式接口（SSE），与 /chat 入参相同，响应改为流式推送"""
    graph     = build_qa_graph()
    thread_id = build_thread_id(current_user["user_id"], req.session_id)

    initial_state = {
        "messages":            [HumanMessage(content=req.message)],
        "designer_id":          current_user["user_id"],
        "tenant_id":           current_user["tenant_id"],
        "session_id":          req.session_id,
        "discipline_id":           req.discipline_id,
        "query_type":          "PRECISE",
        "enable_web_search":   req.enable_web_search,
        "web_search_results":  [],            # 每轮重置，防止上轮搜索结果污染本轮 sources
    }
    config: dict = {"configurable": {"thread_id": thread_id}}

    # 只对这三个节点做 token 级流式推送
    _GENERATE_NODES = {"generate_rag", "generate_direct", "generate_general"}

    # 节点开始时推送的进度文案
    _PROGRESS_LABELS = {
        "classify_query":      "理解问题中...",
        "hyde_generate":       "理解问题中...",
        "multi_query_rewrite": "改写查询中...",
        "retrieve":            "召回相关文档...",
        "web_search":          "搜索互联网...",
        "generate_general":    "思考中...",
    }

    async def event_generator():
        answer_mode = "llm_direct"
        confidence  = 0.0
        sources: list[str] = []
        answer_parts: list[str] = []

        # 先落用户消息（流断了问题也还在）
        await _persist_message(current_user, req.session_id, thread_id, "user", req.message)

        try:
            async for event in graph.astream_events(
                initial_state, config=config, version="v2"
            ):
                print(f"received event: {event}")
                print("*"*80)
                evt  = event["event"]
                node = event.get("metadata", {}).get("langgraph_node", "")


                # ── 节点开始：推送进度提示 ──────────────────────
                if evt == "on_chain_start" and node in _PROGRESS_LABELS:
                    yield {
                        "data": json.dumps(
                            {"type": "progress", "stage": _PROGRESS_LABELS[node]},
                            ensure_ascii=False,
                        )
                    }

                # ── LLM 实时 token ──────────────────────────────
                elif evt == "on_chat_model_stream" and node in _GENERATE_NODES:
                    chunk = event["data"].get("chunk")
                    if chunk and chunk.content:
                        answer_parts.append(chunk.content)
                        yield {
                            "data": json.dumps(
                                {"type": "token", "content": chunk.content},
                                ensure_ascii=False,
                            )
                        }

                # ── 节点结束：捕获元数据 ────────────────────────
                elif evt == "on_chain_end" and node in _GENERATE_NODES:
                    output = event["data"].get("output", {})
                    if isinstance(output, dict):
                        _mode = output.get("answer_mode")
                        if _mode:
                            answer_mode = _mode
                        _srcs = output.get("sources")
                        if _srcs is not None:
                            sources = _srcs
                        _conf = (output.get("structured_output") or {}).get("confidence")
                        if _conf is not None:
                            confidence = _conf

        except Exception as e:
            logger.error("chat_stream.error", error=str(e), exc_info=True)
            # 与 /chat 一致：模型不可用时降级为纯检索，流式回条文原文
            try:
                fb = await _evidence_only_answer(
                    req.message, current_user["tenant_id"], req.discipline_id, req.session_id,
                    config=config,
                )
            except Exception as fe:
                logger.error("chat_stream.evidence_fallback_failed", error=str(fe))
                fb = None
            if fb:
                await _persist_message(
                    current_user, req.session_id, thread_id, "assistant", fb.answer,
                    answer_mode="evidence_only", confidence=fb.confidence, sources=fb.sources,
                )
                yield {
                    "data": json.dumps(
                        {"type": "token", "content": fb.answer}, ensure_ascii=False
                    )
                }
                yield {
                    "data": json.dumps(
                        {
                            "type": "meta",
                            "session_id": req.session_id,
                            "answer_mode": "evidence_only",
                            "confidence": fb.confidence,
                            "sources": fb.sources,
                            "fallback_used": True,
                        },
                        ensure_ascii=False,
                    )
                }
                yield {"data": json.dumps({"type": "done"})}
                return
            yield {
                "data": json.dumps(
                    {"type": "error", "message": "流式输出异常，请使用普通接口重试"},
                    ensure_ascii=False,
                )
            }
            return

        # ── 元数据帧（流结束后一次性推送）──────────────────────
        await _persist_message(
            current_user, req.session_id, thread_id, "assistant", "".join(answer_parts),
            answer_mode=answer_mode, confidence=confidence, sources=sources,
        )
        yield {
            "data": json.dumps(
                {
                    "type":        "meta",
                    "session_id":  req.session_id,
                    "answer_mode": answer_mode,
                    "confidence":  confidence,
                    "sources":     sources,
                },
                ensure_ascii=False,
            )
        }
        yield {"data": json.dumps({"type": "done"})}

    return EventSourceResponse(event_generator())

@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(current_user: dict = Depends(get_current_user)):
    """当前用户的会话列表（刷新页面后靠它恢复左侧列表）"""
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            sa_text("""
                SELECT m.session_id,
                       MIN(m.created_at) AS started_at,
                       MAX(m.created_at) AS last_at,
                       COUNT(*)          AS message_count,
                       (SELECT f.content FROM qa_messages f
                         WHERE f.thread_id = m.thread_id AND f.role = 'user'
                         ORDER BY f.id ASC LIMIT 1) AS first_question
                FROM qa_messages m
                WHERE m.designer_id = :designer_id
                  AND m.tenant_id   = :tenant_id
                GROUP BY m.session_id, m.thread_id
                ORDER BY last_at DESC
                LIMIT 50
            """),
            {"designer_id": current_user["user_id"], "tenant_id": current_user["tenant_id"]},
        )).mappings().all()

    items: list[SessionListItem] = []
    for r in rows:
        q = (r["first_question"] or "新会话").strip().replace("\n", " ")
        items.append(SessionListItem(
            session_id=   r["session_id"],
            title=        (q[:20] + "…") if len(q) > 20 else q,
            message_count=int(r["message_count"]),
            last_at=      r["last_at"].isoformat() if r["last_at"] else "",
        ))

    return SessionListResponse(total=len(items), items=items)


@router.get("/sessions/{session_id}/messages")
async def get_session_messages(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    """某个会话的完整消息（点会话时拉，含角色/正文/时间/引用）"""
    thread_id = build_thread_id(current_user["user_id"], session_id)
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            sa_text("""
                SELECT role, content, answer_mode, confidence, sources, created_at
                FROM qa_messages
                WHERE thread_id = :tid AND designer_id = :sid
                ORDER BY id
            """),
            {"tid": thread_id, "sid": current_user["user_id"]},
        )).mappings().all()

    return {
        "session_id": session_id,
        "total":      len(rows),
        "messages": [
            {
                "role":        r["role"],
                "content":     r["content"],
                "answer_mode": r["answer_mode"],
                "confidence":  r["confidence"],
                "sources":     r["sources"] or [],
                "created_at":  r["created_at"].isoformat() if r["created_at"] else "",
            }
            for r in rows
        ],
    }


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    """删除会话：消息表 + 摘要 + 检查点一起清，避免刷新后又冒出来"""
    thread_id = build_thread_id(current_user["user_id"], session_id)
    async with AsyncSessionLocal() as session:
        await session.execute(
            sa_text("DELETE FROM qa_messages WHERE thread_id = :tid AND designer_id = :sid"),
            {"tid": thread_id, "sid": current_user["user_id"]},
        )
        await session.execute(
            sa_text("DELETE FROM qa_sessions WHERE thread_id = :tid AND designer_id = :sid"),
            {"tid": thread_id, "sid": current_user["user_id"]},
        )
        await session.commit()

    # 检查点里的多轮记忆也删掉（失败不影响接口返回）
    try:
        from backend.core.memory import get_checkpointer
        cp = get_checkpointer("qa")
        if hasattr(cp, "adelete_thread"):
            await cp.adelete_thread(thread_id)
    except Exception as e:
        logger.warning("qa.delete_checkpoint_failed | error=%s", e)

    return {"session_id": session_id, "deleted": True}


@router.get("/sessions/{session_id}/history", response_model=HistoryResponse)
async def get_session_history(
    session_id: str,
    current_user: dict = Depends(get_current_user),
):
    """获取会话历史消息与摘要（优先读 qa_messages，旧会话退回检查点）"""
    from langchain_core.messages import HumanMessage as LCHuman, AIMessage as LCAi

    designer_id = current_user["user_id"]
    thread_id  = build_thread_id(designer_id, session_id)

    # ── ① 从 DB 读摘要 ────────────────────────────────────────
    summary = None
    try:
        async with AsyncSessionLocal() as db_session:
            row = (await db_session.execute(
                sa_text(
                    "SELECT summary FROM qa_sessions "
                    "WHERE thread_id = :tid AND designer_id = :sid"
                ),
                {"tid": thread_id, "sid": designer_id},
            )).fetchone()
            if row:
                summary = row[0]
    except Exception as e:
        logger.warning("get_history.db_error", error=str(e))

    # ── ② 从 qa_messages 读消息（刷新/重启都不丢）────────────
    messages: list[SessionMessage] = []
    try:
        async with AsyncSessionLocal() as db_session:
            rows = (await db_session.execute(
                sa_text("""
                    SELECT role, content, created_at
                    FROM qa_messages
                    WHERE thread_id = :tid AND designer_id = :sid
                    ORDER BY id
                """),
                {"tid": thread_id, "sid": designer_id},
            )).mappings().all()
        for r in rows:
            messages.append(SessionMessage(
                role=       r["role"],
                content=    r["content"],
                created_at= r["created_at"].isoformat() if r["created_at"] else "",
            ))
    except Exception as e:
        logger.warning("get_history.messages_error", error=str(e))

    # ── ③ 旧会话兜底：落库上线前只存在 checkpointer 里的消息 ──
    if not messages:
        try:
            graph  = build_qa_graph()
            config = {"configurable": {"thread_id": thread_id}}
            state  = await graph.aget_state(config)
            if state and state.values:
                for msg in state.values.get("messages", []):
                    content = (
                        msg.text
                        if hasattr(msg, "text") and not callable(msg.text)
                        else str(msg.content)
                    )
                    if isinstance(msg, LCHuman):
                        messages.append(SessionMessage(role="user", content=content, created_at=""))
                    elif isinstance(msg, LCAi):
                        messages.append(SessionMessage(role="assistant", content=content, created_at=""))
        except Exception as e:
            logger.warning("get_history.checkpoint_error", error=str(e))

    return HistoryResponse(
        session_id=session_id,
        messages=messages,
        summary=summary,
        total_turns=sum(1 for m in messages if m.role == "user"),
    )
