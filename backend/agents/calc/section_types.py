# backend/agents/calc/section_types.py
# 计算书章节分类：只做纯文本判断，不碰 DB / LLM。
#
# 这层的职责是把「章节」映射成「用哪种评法」：
#   input_param   → 设计输入参数，走纯规则数值核对
#   calc_process  → 计算过程，走 LLM 分步评分
#   formula_table → 公式 / 结果表 / 规范引用，走 LLM 一致性核查
#
# 注意：这不是三道交叉校验，一条章节只会落到一种评法。

import json
import re


# 单位与 nodes._UNIT_ALT 保持一致；这里只用于从标准计算书里抽数值规格。
_UNIT_ALT = (
    "GVA|MVA|mVA|kVA|VA|Gvar|Mvar|mvar|kvar|var|"
    "GW|MW|mW|kW|W|kV|mV|V|kA|mA|A|mm²|mm2|km|ms|m|s|%|MΩ|kΩ|Ω"
)

# 一行里只认「标签 = 数值 单位」这种明确写法，避免把叙述句里的
# “本工程为 35kV 变电站”“装设 2 台主变”误抽成参数。
_PARAM_SEGMENT_RE = re.compile(
    r"^\s*(?P<label>[^=＝]{2,40}?)\s*[=＝]\s*"
    rf"(?P<value>[-+]?\d+(?:\.\d+)?)\s*(?P<unit>{_UNIT_ALT})"
)

_INPUT_HEADER_HINTS = ("设计输入", "原始资料", "基础数据", "提资", "负荷计算")
_FORMULA_HEADER_HINTS = (
    "公式", "校验", "结果表", "计算表", "热稳定", "短路电流",
    "载流量", "电压损失", "保护整定",
)
_TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$", re.M)

# 标签末尾常带的符号/代号：Sk、Uj、Ud%、SN、Pc……
_LABEL_TAIL_RE = re.compile(r"\s*[A-Za-z%（）()·]+\s*$")


def _clean_label(label: str) -> str:
    """去掉「系统短路容量 Sk」里的 Sk，留下人类可读的参数名。"""
    label = _LABEL_TAIL_RE.sub("", (label or "").strip()).strip()
    return re.sub(r"\s+", " ", label)


def extract_param_specs(body: str) -> list[dict]:
    """
    从标准计算书的「设计输入」章节里抽取参数规格。

    返回 [{"label": ..., "value": ..., "unit": ..., "tolerance": 0.02}, ...]。
    抽不出来就返回空列表，调用方应回退到 calc_process，不能硬造规则项。
    """
    specs: list[dict] = []
    seen: set[tuple[str, str]] = set()

    # 按中文/英文句读切段，避免一行里多个参数互相污染。
    for segment in re.split(r"[，。；;\n]", body or ""):
        segment = segment.strip()
        if not segment:
            continue
        m = _PARAM_SEGMENT_RE.match(segment)
        if not m:
            continue

        label = _clean_label(m.group("label"))
        unit = m.group("unit")
        if len(label) < 2 or not re.search(r"[\u4e00-\u9fa5]", label):
            continue

        # 同一章节重复写同一个参数时只保留第一次。
        key = (label, unit)
        if key in seen:
            continue
        seen.add(key)

        try:
            value = float(m.group("value"))
        except ValueError:
            continue

        specs.append({
            "label": label,
            "value": value,
            "unit": unit,
            "tolerance": 0.02,
        })

    return specs


def classify_section(header: str, body: str) -> tuple[str, str | None]:
    """
    返回 (item_type, expected_value)。

    - 设计输入 / 负荷计算且能抽到数值规格 → input_param，expected_value 存 JSON 数组；
    - 有表格且标题/正文明确是公式、校验、结果表 → formula_table，expected_value 存标准正文；
    - 其余 → calc_process，expected_value 为空。

    这样建卷时就不会再把「带一张设备表」的普通章节误判成公式核查。
    """
    header = header or ""
    body = body or ""

    if any(hint in header for hint in _INPUT_HEADER_HINTS):
        specs = extract_param_specs(body)
        if specs:
            return "input_param", json.dumps(specs, ensure_ascii=False)

    has_table = bool(_TABLE_LINE_RE.search(body))
    if has_table and any(hint in header for hint in _FORMULA_HEADER_HINTS):
        # 标准计算书正文本身就是公式轨的参考实现，直接留给 LLM 对照。
        return "formula_table", body

    return "calc_process", None
