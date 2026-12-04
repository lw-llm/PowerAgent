# scripts/manual_tests/itv_07_08_resp_project_closing.py
# 07-08 实测：generate_response_node 在 PROJECT 和 CLOSING 阶段的回应生成。
# 演示：① PROJECT 新项目第1问（注入设计文件项目，带过渡语）
#       ② PROJECT 追问（基于设计人员回答深挖混合检索细节）
#       ③ CLOSING 反问邀请  ④ CLOSING 回应设计人员提问
# 需 DeepSeek API。运行：python scripts/manual_tests/itv_07_08_resp_project_closing.py

import asyncio

from itv_fixtures import ( section,
    make_state_project_new, make_state_project_followup,
    make_state_closing_opening, make_state_closing_respond,
)

from backend.agents.defense.nodes import generate_response_node


async def run(title: str, state: dict):
    print(f"\n[{title}]")
    updates = await generate_response_node(state)
    reply = updates["messages"][0].content
    print("答辩专家输出：")
    print("  " + reply.replace("\n", "\n  "))
    if "projects_asked" in updates:
        print(f"\n  （已深挖项目: {updates['projects_asked']}）")


async def main():
    section("① PROJECT 新项目第1问（注入设计文件「RAG 问答系统」+ 过渡语）")
    await run("new_project", make_state_project_new())

    section("② PROJECT 追问（基于设计人员对项目背景的回答继续深挖）")
    await run("followup_with_feedback", make_state_project_followup())

    section("③ CLOSING 反问邀请")
    await run("closing opening", make_state_closing_opening())

    section("④ CLOSING 回应设计人员提问")
    await run("closing respond", make_state_closing_respond())

    section("✅ 07-08 PROJECT & CLOSING 回应生成完成")


if __name__ == "__main__":
    asyncio.run(main())
