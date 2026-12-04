# scripts/manual_tests/all_agents_health.py
# 4 个 Agent 健康冒烟测试
# 运行前提：后端已启动（uvicorn backend.main:app --reload --port 8000）
# 可选：设置环境变量 API_PORT 指向其他端口，默认 8000

import os
import sys
import json

import httpx

sys.path.insert(0, ".")

PORT     = int(os.getenv("API_PORT", "8000"))
BASE_URL = f"http://localhost:{PORT}/api/v1"


def login():
    resp = httpx.post(
        f"{BASE_URL}/auth/login",
        json={"username": "student01", "password": "Designer@123456"},
        trust_env=False,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


if __name__ == "__main__":
    token   = login()
    headers = {"Authorization": f"Bearer {token}"}
    results = []

    # ── QA Agent：真实路由是 /qa/chat/stream（不是 /qa/stream）──
    try:
        chunks = []
        with httpx.stream(
            "POST",
            f"{BASE_URL}/qa/chat/stream",
            headers={**headers, "Content-Type": "application/json"},
            json={"session_id": "health001", "message": "什么是多态？"},
            timeout=120.0,
            trust_env=False,
        ) as r:
            if r.status_code != 200:
                r.read()
                raise RuntimeError(f"HTTP {r.status_code}")
            for line in r.iter_lines():
                if line.startswith("data:"):
                    chunks.append(json.loads(line[5:].strip()))

        err = next((c for c in chunks if c.get("type") == "error"), None)
        if err:
            results.append(("QA Agent", f"❌ {err.get('message', '流式异常')}"))
        elif any(c.get("type") == "done" for c in chunks):
            results.append(("QA Agent", "✅"))
        else:
            results.append(("QA Agent", "❌ 未收到 done 帧（可能是 404 或空响应）"))
    except Exception as e:
        results.append(("QA Agent", f"❌ {e}"))

    # ── 设计文件校审 Agent（仅测试接口响应，不上传文件）──
    try:
        resp = httpx.get(f"{BASE_URL}/review/reviews", headers=headers, trust_env=False, timeout=10.0)
        results.append(("Resume Agent", "✅" if resp.status_code == 200 else f"❌ HTTP {resp.status_code}"))
    except Exception as e:
        results.append(("Resume Agent", f"❌ {e}"))

    # ── 计算书校验 Agent：设计人员历史列表真实路由是 /calc/my-submissions ──
    try:
        resp = httpx.get(f"{BASE_URL}/calc/my-submissions", headers=headers, trust_env=False, timeout=10.0)
        results.append(("Exam Agent", "✅" if resp.status_code == 200 else f"❌ HTTP {resp.status_code}"))
    except Exception as e:
        results.append(("Exam Agent", f"❌ {e}"))

    # ── 答辩 Agent（查询历史列表）──
    try:
        resp = httpx.get(f"{BASE_URL}/defense/sessions", headers=headers, trust_env=False, timeout=10.0)
        results.append(("Interview Agent", "✅" if resp.status_code == 200 else f"❌ HTTP {resp.status_code}"))
    except Exception as e:
        results.append(("Interview Agent", f"❌ {e}"))

    print("\nAgent 健康检查结果：")
    for name, status in results:
        print(f"  {name}: {status}")
