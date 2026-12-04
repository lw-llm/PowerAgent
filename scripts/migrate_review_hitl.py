# -*- coding: utf-8 -*-
"""设计文件校审：补 HITL 所需字段与状态机。

处理顺序必须是「先删 CHECK → 迁移旧值 done → 再加新 CHECK」，
否则旧约束会挡住 'published'，'done' 也过不了新约束。
"""
import asyncio
import os
import sys

sys.path.insert(0, r"D:\workspace\python\edu_agent\EduAgent")

from dotenv import load_dotenv
from sqlalchemy import text

from backend.dependencies import AsyncSessionLocal

load_dotenv(os.path.join(r"D:\workspace\python\edu_agent\EduAgent", ".env.local"))

DDL = [
    ("加 reviewer_id", "ALTER TABLE design_reviews ADD COLUMN IF NOT EXISTS reviewer_id UUID REFERENCES users(id)"),
    ("加 reviewer_comment", "ALTER TABLE design_reviews ADD COLUMN IF NOT EXISTS reviewer_comment TEXT"),
    ("加 final_scores", "ALTER TABLE design_reviews ADD COLUMN IF NOT EXISTS final_scores JSONB"),
    ("加 reviewed_at", "ALTER TABLE design_reviews ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ"),
    ("删旧状态约束", "ALTER TABLE design_reviews DROP CONSTRAINT IF EXISTS design_reviews_status_check"),
    ("done→published", "UPDATE design_reviews SET status='published' WHERE status='done'"),
    ("加新状态约束", """ALTER TABLE design_reviews ADD CONSTRAINT design_reviews_status_check
                        CHECK (status IN ('pending','processing','pending_review','published','failed'))"""),
]


async def main():
    async with AsyncSessionLocal() as session:
        for name, sql in DDL:
            await session.execute(text(sql))
            print(f"OK  {name}")
        await session.commit()

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(text(
            "SELECT status, count(*) AS n FROM design_reviews GROUP BY status ORDER BY status"
        ))).mappings().all()
        print("\n当前记录状态分布：", {r["status"]: r["n"] for r in rows} or "（空表）")

        cols = (await session.execute(text("""
            SELECT column_name, data_type FROM information_schema.columns
            WHERE table_name='design_reviews' ORDER BY ordinal_position
        """))).mappings().all()
        print("列：", ", ".join(c["column_name"] for c in cols))


asyncio.run(main())
