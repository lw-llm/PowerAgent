# -*- coding: utf-8 -*-
"""规范问答消息落库：新建 qa_messages（刷新/重启后历史不丢）。"""
import asyncio
import os
import sys

sys.path.insert(0, r"D:\workspace\python\edu_agent\EduAgent")

from dotenv import load_dotenv
from sqlalchemy import text

from backend.dependencies import AsyncSessionLocal

load_dotenv(os.path.join(r"D:\workspace\python\edu_agent\EduAgent", ".env.local"))

DDL = [
    ("建 qa_messages", """
        CREATE TABLE IF NOT EXISTS qa_messages (
            id           BIGSERIAL PRIMARY KEY,
            tenant_id    VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
            designer_id  UUID REFERENCES users(id),
            thread_id    VARCHAR(160) NOT NULL,
            session_id   VARCHAR(128) NOT NULL,
            role         VARCHAR(16) NOT NULL CHECK (role IN ('user', 'assistant')),
            content      TEXT NOT NULL,
            answer_mode  VARCHAR(32),
            confidence   DOUBLE PRECISION,
            sources      JSONB,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """),
    ("索引：按线程取消息", "CREATE INDEX IF NOT EXISTS idx_qa_messages_thread ON qa_messages (thread_id, created_at)"),
    ("索引：按用户列会话", "CREATE INDEX IF NOT EXISTS idx_qa_messages_designer ON qa_messages (designer_id, created_at DESC)"),
]


async def main():
    async with AsyncSessionLocal() as session:
        for name, sql in DDL:
            await session.execute(text(sql))
            print("OK ", name)
        await session.commit()

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(text(
            "SELECT count(*) AS n FROM qa_messages"
        ))).mappings().one()
        print(f"\nqa_messages 现有 {rows['n']} 条")


asyncio.run(main())
