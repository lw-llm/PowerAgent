# scripts/gen_training_data.py
# 生成规范问答意图分类的训练数据（general / specialized 二分类）
# 用法：python scripts/gen_training_data.py
# 输出：backend/core/data/training_data.jsonl（每行 {"text": ..., "label": ...}）

import json
import os
import random

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "backend", "core", "data", "training_data.jsonl")

random.seed(20260501)

# ── specialized：与电力规范/计算/设备/校审强相关 ──────────────
STD = ["GB 50054-2011", "GB 50059-2011", "GB 50217-2018", "GB/T 14285-2023",
       "GB/T 19964-2024", "DL/T 5222-2021", "GB 50057-2010", "GB/T 51048-2025"]
TOPIC = ["短路电流计算", "导体截面选择", "电缆热稳定校验", "无功补偿", "接地电阻",
         "继电保护定值", "低压配电保护", "防雷与 SPD", "母线载流量", "电压损失",
         "变压器容量选择", "并网低电压穿越", "储能电站消防", "二次回路抗干扰"]
QUESTION_TPL = [
    "{std} 对{topic}是怎么规定的",
    "{topic}要按哪条规范做",
    "{topic}的计算公式是什么，代入值怎么取",
    "{std} 第 {clause} 条讲的是什么",
    "{topic}的限值是多少，单位是什么",
    "校审时{topic}要重点看什么",
    "{topic}没做会违反强条吗",
    "10kV 配电工程里{topic}怎么做",
    "35kV 变电站{topic}的常规取值是多少",
    "{topic}和相邻条款冲突时以哪个为准",
    "施工图阶段{topic}要出哪些计算书",
    "{topic}计算书里参数前后不一致怎么判",
]
CLAUSES = ["3.1.3", "4.2.6", "3.1.4", "7.4.1", "5.2.3", "6.1.7", "4.3.5", "3.2.13"]
EQUIP = ["并联电容器组", "35kV 断路器", "环网柜", "干式变压器", "电缆桥架",
         "避雷器", "接地网", "储能电池簇", "光伏逆变器", "SVG"]
CALC = ["短路电流", "热稳定", "电压损失", "载流量修正", "保护灵敏度", "功率因数",
        "冲击系数", "经济电流密度", "接地电阻", "防雷保护范围"]

def specialized_samples() -> list[str]:
    out = []
    for tpl in QUESTION_TPL:
        for topic in TOPIC[:10]:
            out.append(tpl.format(std=random.choice(STD), topic=topic,
                                  clause=random.choice(CLAUSES)))
    for e in EQUIP:
        out.append(f"{e}选型要校核哪些参数")
        out.append(f"{e}的额定参数怎么和计算结果对应")
        out.append(f"{e}在设备表里漏了型号算不算交付缺陷")
    for c in CALC:
        out.append(f"请给出{c}的计算步骤和规范依据")
        out.append(f"{c}结果偏小会导致什么后果")
    out += [
        "这份电气一次卷册哪些地方不符合强条",
        "帮我看看设备表和图纸数量对不对得上",
        "这条意见涉及的规范条文号是多少",
        "设计说明里引用的标准有过期版本吗",
        "电缆截面按热稳定校验够不够",
        "无功补偿投切方式怎么选才不过补偿",
        "保护定值和上级怎么配合",
        "接地电阻要求 4 欧还是 10 欧，依据哪条",
        "并网方案需要满足哪些并网标准",
        "储能电站消防设计要执行哪本规范",
    ]
    return out

# ── general：与规范无关，走直答通道 ─────────────────────────────
GENERAL_TPL = [
    "你好", "在吗", "谢谢", "辛苦了", "你是谁", "你能做什么", "怎么用这个系统",
    "今天几号", "现在几点", "帮我写个会议通知", "帮我改一下这段周报的措辞",
    "明天成都天气怎么样", "推荐一本讲设计的书", "怎么提高工作效率",
    "帮我把这段话翻译成英文", "公司附近有什么好吃的", "我想请两天假怎么走流程",
    "帮我把这段文字排版一下", "这个软件怎么导出 PDF", "帮我列个出差清单",
    "中午吃什么好", "周末去哪玩", "帮我起个文件名", "这个字怎么读",
    "帮我总结一下上面这段话", "我电脑有点卡怎么办", "打印机连不上怎么办",
]
GENERAL_Q = ["能帮我个忙吗", "这个流程怎么走", "有没有模板可以套", "帮我润色一下",
             "今天心情不太好", "讲个笑话", "推荐个电影", "附近有咖啡店吗"]
def general_samples() -> list[str]:
    out = list(GENERAL_TPL)
    for q in GENERAL_Q:
        out.append(q)
    out += [
        "帮我写一封请假邮件", "帮我把这段会议纪要整理成要点", "这个表格怎么合并单元格",
        "帮我把图片压缩一下", "我的账号登不上了", "怎么修改密码",
        "帮我把这份 PPT 的标题改一下", "这段话有没有错别字", "帮我想个文件名",
    ]
    # 组合扩充：办公杂事 + 生活问题（与规范无关）
    verbs = ["帮我", "麻烦帮我", "能不能帮我", "帮忙"]
    objs = ["写个通知", "整理一下表格", "润色这段文字", "翻译成英文", "总结成三条",
            "列个清单", "起个标题", "排一下版", "压缩一下图片", "导出一份 PDF"]
    for v in verbs:
        for o in objs:
            out.append(f"{v}{o}")
    life = ["今天几号", "现在几点", "明天天气怎么样", "附近有地铁站吗", "推荐个午饭",
            "周末去哪玩", "这个字怎么读", "讲个笑话", "推荐部电影", "怎么提高效率"]
    for q in life:
        out.append(q)
        out.append("请问" + q)
    return out


def main() -> None:
    data = []
    for t in sorted(set(specialized_samples())):
        data.append({"text": t, "label": "specialized"})
    for t in sorted(set(general_samples())):
        data.append({"text": t, "label": "general"})
    # 简单同义扰动，扩充到约 500 条（保持标签不变）
    noise_prefix = ["请问", "想问下", "麻烦问一下", "咨询一下", ""]
    augmented = []
    for row in data:
        augmented.append(row)
        if row["label"] == "specialized" and len(row["text"]) > 6:
            augmented.append({"text": random.choice(noise_prefix) + row["text"], "label": "specialized"})
    augmented = [{"text": r["text"].strip(), "label": r["label"]} for r in augmented if r["text"].strip()]

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        for r in augmented:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    n_spec = sum(1 for r in augmented if r["label"] == "specialized")
    print(f"写入 {len(augmented)} 条：specialized {n_spec} / general {len(augmented) - n_spec}")
    print("输出：", OUT)


if __name__ == "__main__":
    main()
