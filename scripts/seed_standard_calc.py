"""
把「标准计算书核查条目」灌进数据库 calc_books / check_items / check_criteria。
这是计算书校验前的数据准备：库里有了这套标准条目，load_questions_meta 才有东西可读。

示例卷：某 35kV 变电站电气一次计算书（5 条，总分 35）
    1 设计输入·系统短路容量      input_param   （规则引擎，数值容差）
    2 负荷计算·有功计算负荷      input_param   （规则引擎，数值容差）
    3 短路电流计算                calc_process  （LLM 分步复核）
    4 无功补偿容量计算            calc_process  （LLM 分步复核）
    5 电缆热稳定校验（含结果表）  formula_table （LLM 一致性核查）

item_no 与计算书章节号一一对应，因此设计人提交的 Word 必须按同样的章节编号组织。
input_param 的 expected_value 是数值规格 JSON：
    {"label": 在正文中定位该参数的名称, "value": 标准值, "unit": 单位, "tolerance": 相对容差}
其余两类存文本/JSON 参考答案，供 LLM 比对。

- 幂等：先按固定 calc_book_id 删除（级联清掉 check_items / check_criteria），再插入
用法：
    $env:PYTHONPATH="D:\\workspace\\python\\edu_agent\\EduAgent"
    .\\.venv\\Scripts\\python.exe scripts\\seed_standard_calc.py
"""
import asyncio
import json

from sqlalchemy import text
from backend.dependencies import AsyncSessionLocal

TENANT = "tenant_default"

# ── 固定 ID（幂等 + 方便测试脚本引用）──────────────────────────
# 业务编号给人看、给脚本做幂等；UUID 只在系统间传递
BOOK_CODE = "35KV-DQ-YC-001"
CALC_BOOK_ID = "e0000001-0000-0000-0000-000000000001"
Q = {  # item_no -> 固定 item_id
    1: "e0000001-0000-0000-0000-0000000000a1",
    2: "e0000001-0000-0000-0000-0000000000a2",
    3: "e0000001-0000-0000-0000-0000000000a3",
    4: "e0000001-0000-0000-0000-0000000000a4",
    5: "e0000001-0000-0000-0000-0000000000a5",
}


def _spec(label: str, value: float, unit: str, tol: float = 0.02) -> str:
    """构造 input_param 的数值规格（存进 expected_value）。"""
    return json.dumps({"label": label, "value": value, "unit": unit, "tolerance": tol},
                      ensure_ascii=False)


# ── 标准卷条目 ──────────────────────────────────────────────────
ITEMS = [
    # (no, type, content, expected_value, score, clause_tag)
    (1, "input_param",
     "设计输入中的系统短路容量（Sk，MVA）应与供电部门提供的系统资料一致。",
     _spec("系统短路容量", 500, "MVA"), 5,
     "供电部门系统资料 / GB 50059-2011"),

    (2, "input_param",
     "10kV 侧有功计算负荷（Pc，kW）应与负荷计算书、上游专业提资一致。",
     _spec("有功计算负荷", 800, "kW"), 5,
     "GB 50054-2011 负荷计算"),

    (3, "calc_process",
     "10kV 母线三相短路电流计算：应采用标幺值法，基准容量 100 MVA、基准电压 10.5 kV，"
     "计入系统电抗与主变电抗，给出三相短路电流周期分量 I″ 与冲击电流 ich，并注明单位。",
     "", 10, "GB 50054-2011 / 短路电流计算"),

    (4, "calc_process",
     "10kV 侧无功补偿容量计算：由有功计算负荷与补偿前后功率因数求所需补偿容量 Qc，"
     "并说明补偿方式（集中/分组投切）与电容器组配置。",
     "", 8, "GB 50052-2009 无功补偿"),

    (5, "formula_table",
     "10kV 出线电缆短路热稳定校验：给出最小截面计算公式 S_min = I″·√t / K、"
     "代入过程、结果，以及校验结论；计算表内的短路电流、时间、系数、截面应与正文一致。",
     json.dumps([{
         "input": "I″=4.4 kA，t=0.6 s，K=143（交联聚乙烯铜芯），选用 YJV 3×70 mm²",
         "expected_output": "S_min = 4400×√0.6/143 ≈ 23.8 mm²；70 mm² ≥ 23.8 mm²，满足热稳定",
     }], ensure_ascii=False),
     7, "GB 50054-2011 / GB 50217-2018 热稳定校验"),
]

# ── 分步核查点（calc_process 条目）─────────────────────────────
CRITERIA = {
    3: [
        ("基准值选取正确：Sj=100 MVA、Uj=10.5 kV、基准电流 Ij≈5.5 kA", 3),
        ("系统电抗与主变电抗标幺值计算正确，总电抗 X*≈1.25（允许 ±0.02）", 4),
        ("三相短路电流 I″≈4.4 kA、冲击电流 ich≈11.2 kA，数值与量纲均正确", 3),
    ],
    4: [
        ("补偿容量公式 Qc = Pc(tanφ1 − tanφ2) 正确，φ 由 cosφ 正确换算", 3),
        ("代入 Pc=800 kW 得 Qc≈364.8 kvar（允许 ±5 kvar），单位正确", 3),
        ("补偿方式（低压侧集中补偿/分组投切）与电容器组配置说明合理", 2),
    ],
}


async def main():
    async with AsyncSessionLocal() as session:
        # 按业务编号幂等：已存在就复用它的 id，不存在才用固定 UUID 新建
        row = (await session.execute(
            text("SELECT id FROM calc_books WHERE tenant_id = :t AND book_code = :c"),
            {"t": TENANT, "c": BOOK_CODE},
        )).fetchone()
        book_id = str(row[0]) if row else CALC_BOOK_ID
        meta = {"id": book_id, "tenant": TENANT, "code": BOOK_CODE,
                "title": "35kV 变电站电气一次计算书（标准核查卷）",
                "desc": "按计算书章节组织：2 条设计输入参数核对、2 条计算过程复核、"
                        "1 条公式与结果表核查，总分 35"}

        if row:
            await session.execute(
                text("""UPDATE calc_books
                           SET title = :title, description = :desc,
                               is_active = TRUE, updated_at = NOW()
                         WHERE id = :id"""), meta)
        else:
            await session.execute(
                text("""INSERT INTO calc_books
                            (id, tenant_id, book_code, title, description, is_active)
                        VALUES (:id, :tenant, :code, :title, :desc, TRUE)"""), meta)

        # 条目定义变了，旧提交的评分口径已不可比，
        # 因此连同该卷的历史提交与逐条校审记录一并清掉（只影响本卷，其它数据不动）。
        for stmt in (
            "DELETE FROM calc_reviews WHERE item_id IN "
            "(SELECT id FROM check_items WHERE calc_book_id = :id)",
            "DELETE FROM calc_submissions WHERE calc_book_id = :id",
            "DELETE FROM check_items WHERE calc_book_id = :id",
        ):
            await session.execute(text(stmt), {"id": book_id})

        for no, itype, content, expected, score, tag in ITEMS:
            await session.execute(
                text("""INSERT INTO check_items
                            (id, tenant_id, calc_book_id, item_no, item_type,
                             content, expected_value, score, clause_tag)
                        VALUES (:id, :tenant, :calc_book_id, :no, :itype,
                                :content, :expected, :score, :tag)"""),
                {
                    "id": Q[no], "tenant": TENANT, "calc_book_id": book_id, "no": no,
                    "itype": itype, "content": content, "expected": expected,
                    "score": score, "tag": tag,
                },
            )

        for no, criteria in CRITERIA.items():
            for desc, pts in criteria:
                await session.execute(
                    text("""INSERT INTO check_criteria
                                (item_id, criterion, criterion_score, is_active)
                            VALUES (:qid, :desc, :pts, TRUE)"""),
                    {"qid": Q[no], "desc": desc, "pts": pts},
                )

        await session.commit()

        total = (await session.execute(
            text("SELECT SUM(score) FROM check_items WHERE calc_book_id = :id"),
            {"id": book_id})).scalar()
        n_item = (await session.execute(
            text("SELECT COUNT(*) FROM check_items WHERE calc_book_id = :id"),
            {"id": book_id})).scalar()
        n_criteria = (await session.execute(
            text("""SELECT COUNT(*) FROM check_criteria
                    WHERE item_id IN (:a, :b)"""),
            {"a": Q[3], "b": Q[4]})).scalar()

    print(f"OK 已写入标准卷：book_code={BOOK_CODE}  id={book_id}")
    print(f"   核查条目 {n_item} 条，总分 {total}；计算过程条目核查点 {n_criteria} 个")
    print("   提交时传 book_code 即可（book_code 为空的老脚本仍可传 calc_book_id）")


if __name__ == "__main__":
    asyncio.run(main())
