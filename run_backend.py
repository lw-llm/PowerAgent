# -*- coding: utf-8 -*-
"""
PowerAgent 后端启动入口（Windows 专用注意事项）。

为什么不用 `python -m uvicorn backend.main:app`：
    Windows 默认事件循环是 ProactorEventLoop，psycopg 3 的异步模式不支持它，
    会导致持久化检查点（AsyncPostgresSaver）初始化失败、退化回进程内存。
    这里在创建事件循环之前切到 SelectorEventLoop，Postgres 检查点才能生效。

用法：
    .\.venv\Scripts\python.exe run_backend.py
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
    )
