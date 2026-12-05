# PowerAgent —— 面向电力设计院校审场景的多 Agent 系统

> 项目名：**PowerAgent**。代码目录因历史原因仍叫 `EduAgent`，等价于本项目。

把「规范问答 / 设计文件校审 / 计算书校验 / 技术答辩陪练」四类能力装进一套统一入口，

按设计院真实的整卷校审流程组织：**先查规范依据 → 再审文件 → 核计算书 → 答辩讲清方案**。

> 本仓库是在 EduAgent 多 Agent 架构基础上做的
>
> **换域改造**
>
> ：分层架构、LangGraph 编排、
> SSE 流式、三层兜底、Memory / 摘要等基础设施沿用；四个 Agent 的业务域、提示词、
> 数据结构、数据表与前端页面全部按电力设计场景重写。



***

## 1. 四个 Agent



| Agent            | 路由前缀       | 做什么                       | 关键设计                                                                                                        |
| ---------------- | ---------- | ------------------------- | ----------------------------------------------------------------------------------------------------------- |
| 规范智能问答 `qa`      | `/qa`      | 规范条文、参数取值、计算方法问答          | 父子块检索 + Hybrid（Dense+Sparse）+ Reranker；精确 / 模糊 / 宽泛三档策略（直接检索 / HyDE / Multi-Query）；引用条文号并标注强条               |
| 设计文件校审 `review`  | `/review`  | 上传 PDF / Word（.docx）卷册，输出六维度评分与逐条校审意见  | 规则前置 + 六维度并行（规范符合性 0.30 / 计算与参数自洽 0.25 / 设备选型 0.15 / 图文一致 0.15 / 可施工性 0.10 / 交付完整性 0.05）；PDF 用 PyMuPDF 处理双栏，Word 用 python-docx 按段落/表格真实顺序抽取；Think 两步法先宏观判断再出意见；AI 只出预审，校审人 `interrupt` 确认（可逐维度改分）后才 `published` |
| 计算书校验 `calc`     | `/calc`    | 上传计算书，按章节分题型校验并回归高频问题         | 条目按计算书章节组织（`input_param` / `calc_process` / `formula_table`）：设计输入数值复算（单位换算 + 相对容差）+ 计算过程分步复核 + 公式 / 表格 / 引用核查；一条章节只走一种评法，规则路径与 LLM 路径并发；低置信度标 `needs_review`；校审人 `interrupt` 签审后幂等发布                           |
| 技术答辩陪练 `defense` | `/defense` | 方案评审式答辩：开场→技术基础→方案深挖→反向提问 | 四阶段双阈值轮数控制；回答质量标签驱动追问 / 换题；可关联设计文件校审结果做方案深挖；输出五维度报告                                                         |

统一入口 `POST /api/v1/chat/stream`（SSE）先做意图路由，再决定单 Agent 直达或多 Agent 串联

（`delivery_prep`：先校审设计文件，再据此答辩）。

### 语音输入 / 朗读（答辩页）

答辩聊天页支持“点麦克风开始录音 → 再点一次结束 → 自动转文字并发送 → 回复自动朗读”，原有 SSE 文本链路不变。

- **零配置**：未配置云端语音时，自动使用浏览器 Web Speech API（Chrome / Edge）。语音识别依赖浏览器实现，国内网络下可能不稳定；TTS 使用系统语音。
- **云端模式**：ASR 与 TTS 可以分开配置，任一未配置时该能力单独降级到浏览器。服务需兼容 OpenAI `/audio/transcriptions` 或 `/audio/speech`：

```env
VOICE_ASR_BASE_URL=https://api.openai.com/v1
VOICE_ASR_API_KEY=
VOICE_ASR_MODEL=whisper-1
VOICE_ASR_LANGUAGE=zh
VOICE_TTS_BASE_URL=https://api.openai.com/v1
VOICE_TTS_API_KEY=
VOICE_TTS_MODEL=tts-1
VOICE_TTS_VOICE=alloy
VOICE_TIMEOUT_SECONDS=60
VOICE_MAX_AUDIO_MB=10
VOICE_MAX_TTS_CHARS=2000
```

- 后端接口：`GET /api/v1/defense/voice/status`、`POST /api/v1/defense/voice/asr`（multipart）、`POST /api/v1/defense/voice/tts`（返回 mp3）。
- 云端 ASR/TTS 任一未配置时，`/voice/status` 对应字段返回 `false`，前端单独降级；语音调用失败不会阻断文本对话。



***

## 2. 技术栈



* **后端**：FastAPI + LangGraph（StateGraph / interrupt / Checkpointer：`AsyncPostgresSaver` 优先，`MemorySaver` 兜底）+ SQLAlchemy Async + PostgreSQL

* **检索**：Milvus（BGE-M3 稠密 + 稀疏双向量，WeightedRanker）+ BGE-Reranker + jieba/BM25 兜底

* **分类**：BERT 二分类（general /specialized），阈值 0.85，宁可多走一次 RAG 不漏答规范问题

* **前端**：Vue 3 + Vite + Element Plus + Pinia，SSE 流式渲染；答辩页支持语音输入 / 自动朗读

* **语音**：OpenAI 兼容 ASR/TTS（可分开配置）+ 浏览器 Web Speech API 兜底

* **工程底座**：LLM 工厂、重试与降级（`MAX_RETRIES` / 退避 / 超时分级）、结构化日志、统一异常体系



***

## 3. 目录结构



```
backend/
  api/v1/        auth / qa / review / calc / defense / unified_chat（六个路由）
  agents/        qa / review / calc / defense（各含 graph / nodes / prompts / state）
  core/          orchestrator（意图路由 + Pipeline）、knowledge_base（Milvus 客户端）、
                 reranker、memory、retry、llm_factory、query_classifier、voice、logger、exceptions
  mcp/           MCP server（知识库、Web 搜索）
frontend/src/    views（qa / review / calc / defense / reviewer / 统一入口）、
                 components、composables（含 useDefenseVoice）、api
scripts/         init_db.sql、init_milvus.py、build_knowledge_base.py、
                 seed_data.py、seed_standard_calc.py、gen_training_data.py
samples/         计算书示例_35kV变电站电气一次.docx（计算书校验演示输入，按章节可解析出 5 章）
                 设计文件示例_110kV变电站电气一次说明书.pdf / .docx（设计文件校审演示输入，PDF 与 Word 同内容，含若干典型问题）
                 standard_demo.md（演示规范语料，非正式规范文本）
```



***

## 4. 本地启动（已在 Windows + Python 3.13 实测）



```
# 0) 环境文件：复制模板后填入数据库账号 / JWT / LLM Key
copy .env.example .env.local   # 首次；已有 .env.local 则跳过，别覆盖真实配置

# 1) 基础设施（PostgreSQL 5433 / Milvus 19531 / Attu 30000）
#    容器名与卷统一挂在 poweragent 项目下，避免和旧 EduAgent 数据卷串味
docker compose -p poweragent --env-file .env.local up -d
docker ps --filter "name=power_agent"        # 5 个容器应为 healthy

# 2) Python 环境（3.13 下部分旧 pin 不可用，requirements.txt 已按实测版本修正）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3) 建表（容器首启会自动执行 init_db.sql）；再灌向量库与种子数据
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe scripts\init_milvus.py
.\.venv\Scripts\python.exe scripts\build_knowledge_base.py --file samples\standard_demo.md
.\.venv\Scripts\python.exe scripts\seed_data.py
.\.venv\Scripts\python.exe scripts\seed_standard_calc.py

# 4) 后端（首次启动会加载 BGE-M3 / reranker / 意图分类器，约 90s）
#    注意：Windows 必须用 run_backend.py 启动，它把事件循环切成 SelectorEventLoop，
#    psycopg 3 的异步模式才能工作，持久化检查点（多轮记忆 / 签审暂停态）才会生效。
.\.venv\Scripts\python.exe run_backend.py
curl.exe http://127.0.0.1:8000/health        # {"status":"ok","env":"local"}

# 5) 前端（Vite 3000，/api 已代理到 8000）
cd frontend
npm install
npm run dev
```

种子账号（`scripts/seed_data.py`）：`designer01` / `designer02`（`Designer@123456`）、

`reviewer01`（`Reviewer@123456`）、`admin`（`Admin@123456`）。

> **LLM 不可用时的行为**
>
> ：
>
> `/qa/chat`
>
>  与 
>
> `/qa/chat/stream`
>
>  会自动降级为 “纯检索兜底”，
> 直接返回 Reranker 精排后的条文原文（
>
> `answer_mode=evidence_only`
>
> ），不会 500；
> `/defense/sessions`
>
>  返回 
>
> `status=degraded`
>
>  的会话而不是报错。校审与计算书的 LLM 维度
> 失败会标记 “建议人工复核” 并继续落库，计算书转 
>
> `pending_review`
>
>  等校审人签审。



***

## 5. 关键业务约束（写进提示词与代码里的）



* 引用规范必须带 **标准编号 + 版本年 + 条款号**；GB（强制性）与 GB/T（推荐性）不得混写

* 涉及强条、人身 / 设备 / 消防 / 并网安全的问题，校审意见一律 `high` 优先级

* 数值类判定保留原文单位与限值，量纲问题（kA/A、kV/V、Mvar/kvar、mm²）按实质错误处理

* 不确定即降级：结构化输出失败重试一次后走兜底；评分置信度低于 0.7 标记人工复核

* 不编造条文：提示词明确要求「条号不确定时留空并注明需核对原文」

***

## 5.1 计算书条目体系（按章节组织，按题型分流）

计算书是**技术文件**，不是试卷：没有题号、没有选项、没有「答：」。因此 `check_items.item_type` 只有三值，
对应三种评法，执行时按题型分流，不是三道独立校验交叉投票；`item_no` 直接对齐计算书的章节号，上传的 Word 按章节标题切段（`1 设计输入` / `一、短路电流计算` /
`第 5 节 电缆热稳定校验`），段内正文与表格一起作为该条目的送审内容。

| 类型 | 对应章节内容 | 校验方式 | `expected_value` 形态 |
| ---- | ------------ | -------- | --------------------- |
| `input_param`   | 设计输入参数（系统短路容量、计算负荷…） | 规则引擎：抽「标签→数值+单位」，折到同一量纲后按相对容差判（默认 ±2%）；量纲不符直接判实质错误 | 数值规格 JSON；一个章节多项参数时用对象数组 |
| `calc_process`  | 计算过程与结论（短路电流、无功补偿…） | LLM 两步：先独立验算思路（Think），再按核查点逐条判成败 | 文本（为空时按核查点综合评） |
| `formula_table` | 公式、结果表、规范引用 | LLM 五角度：公式选用 / 取值可追溯 / 单位量纲 / 表内自洽 / 引用准确 | 参考答案 JSON 或标准正文 |

章节识别带防误判约束：只接受「紧接上一章节号的下一号」，标题 2~20 字、无句读、不以量词开头，
因此正文里的 `2 台 10 MVA 主变`、`35kV 侧基准电压` 不会被当成章节。

**计算书怎么标识**：`calc_books.id` 是 UUID，只做内部主键（外键、日志、URL 关联），不给人看；
对外一律用业务编号 `book_code`（如 `35KV-DQ-YC-001`）——一本计算书一个号，**必填**，租户内唯一。
设计人先 `GET /calc/books` 拉可提交清单（编号 + 标题 + 条目数 + 总分），下拉选中后
`POST /calc/submit` 传 `book_code`；老调用方仍可传 `calc_book_id`，两个都不传才报 400。

**新编号从哪来**：编号属于「卷」，不在提交时手填。`POST /calc/books` 上传一份标准计算书
（`book_code` + `title` + 每条分值 + `.docx`），系统按章节自动分流——设计输入/负荷计算且能抽到数值规格的章判
`input_param`；带表格且标题/正文明确是公式、校验、结果表的章判 `formula_table`；其余判 `calc_process`。
设计输入的数值规格会随卷写入 `expected_value`，公式/结果表则把标准正文当参考实现。建完即出现在下拉里。
前端「提交计算书」页的「＋ 新建」就是这个入口。同一租户重复编号返回 409；章节标题需形如「1 设计输入」「第二章 负荷计算」，
识别不出章节返回 400。
（演示环境未限制建卷角色；生产建议收敛到 `reviewer` / `admin`。）

**设计文件校审怎么签审**：AI 跑完六维度后不直接对外——图在 `reviewer_gate` 处 `interrupt`，
`design_reviews.status` 置 `pending_review`；校审人在「设计文件复核」页（`/reviewer/design-review`）
看报告、逐维度改分（`modify`）或直接通过（`approve`），`POST /review/reviews/{id}/confirm`
携带 `Command(resume=...)` 恢复图，写入 `final_scores` / `reviewer_comment` / `reviewed_at`
并置 `published`。状态机：`processing → pending_review → published`，异常落 `failed`；
表里同时保留 AI 分（`scores`）与终评分（`final_scores`），报告页两者都显示。
（图挂持久化检查点：Postgres 可用时，暂停态跨重启可恢复；若环境不满足降级为内存版，
confirm 会返回 409，需重新上传。）

## 5.2 问答会话怎么不丢

三层各管一件事，缺一层就会出现「刷新 / 重启后问题消失」：

| 层 | 存哪 | 解决什么 | 失效场景 |
| --- | --- | --- | --- |
| 前端本地快照 | `localStorage`（`power-agent-qa-sessions`） | 刷新、切路由、HMR 后左侧列表与当前对话秒回 | 换浏览器 / 清缓存 |
| 消息落库 | `qa_messages`（tenant / designer / thread / session / role / content / sources） | 会话列表、标题、条数、完整历史都可查 | 数据库没起 |
| 持久化检查点 | `AsyncPostgresSaver`（`checkpoints` 等四表） | 多轮记忆、校审 `interrupt` 暂停态跨进程恢复 | 未装 psycopg / Windows 用错事件循环 |

接口：`GET /qa/sessions`（当前用户会话列表）、`GET /qa/sessions/{id}/messages`（点开才拉正文）、
`GET /qa/sessions/{id}/history`（优先读库，旧会话回退检查点）、`DELETE /qa/sessions/{id}`
（消息 + 摘要 + 检查点一起清，刷新不会又冒出来）。`/qa/chat` 与 `/qa/chat/stream`
在请求开始就写用户消息、流结束写回答——模型失败也不会把问题弄丢。



***

## 6. 换域改造范围（如实说明）

**已改**：Agent 包与模块命名（`review`/`calc`/`defense`）、API 路由、数据表与字段

（`design_reviews` / `calc_books` / `check_items` / `check_criteria` / `calc_submissions` /

`calc_reviews` / `defense_questions` / `defense_sessions`）、四套提示词、校审六维度与

答辩五维度、统一入口文案与 Pipeline、前端视图与路由、种子数据、示例规范语料、

意图分类训练数据（`gen_training_data.py` 可重新生成）。

**运行态验证（2026-11-27 实测）**：Docker 五容器 healthy、PostgreSQL 建出 11 张表、

种子账号与 35kV 标准计算卷入库、Milvus 写入 11 条条文级 chunk 且检索 Top-1 命中

（“配电线路何时装剩余电流保护”→ 第 4.2.6 条）。后端 `/health` 200、登录 200、

设计文件上传 202 → 10s 完成（六维度失败降级写库）、计算书提交 202 → `pending_review`

（校验合计 28/35、1 条待人工）、校审人待办可见、前端 3000 端口页面与 `/api` 代理正常。

**受限于 DeepSeek 账户余额（HTTP 402）**，当时依赖 LLM 的生成内容（问答作答、六维度实评、答辩对话）未产出正常文案；

问答降级为条文原文返回（`evidence_only`），答辩返回 `degraded` 会话。余额恢复后已复测通过，
2026-12-03 计算书提交可正常产出分题型校验结果（28/35，其中公式/结果表条目抓出「热稳定公式漏开方」）。

补充两条实测结论：



* 计算书签审链路（`submit → pending_review → 校审人 approve → published`）在同一进程内跑通；

  满分固定取计算书总分 35，LLM 路径整体失败时对应条目按 0 分占位并标 `needs_review`，

  不让分母缩小、得分率虚高。

* LangGraph 检查点：`qa` / `calc` / `review` 默认优先用 `AsyncPostgresSaver`（Postgres 可用时，服务重启后旧提交的 checkpoint 仍在）；
  `defense` 图当前固定用 `MemorySaver`，服务重启后多轮答辩历史会丢，生产建议改成 `get_checkpointer("defense")` + 懒建图。
  其他图在环境不满足（没装 psycopg / 连不上库 / Windows 事件循环不对）时也会退回 `MemorySaver`；
  签审状态丢失时，再签审返回 409「签审状态已丢失」。

**已知待办**：`backend/core/data/training_data.jsonl` 已换成电力域语料，但

`backend/models/classifier/` 仍是原教育域权重，需在有依赖的环境执行一次

`QueryClassifier.train()` 重训后，意图分类才会按电力域生效（当前不影响路由兜底逻辑）。



***

## 7. 简历可写的量化点（按真实实现取值，不虚标）



* 四 Agent 统一入口，意图路由 + 单 Agent / Pipeline 双执行模式，SSE 七类事件

* 设计文件校审：六维度并行评审，权重合计 1.00；单卷输出 8–20 条带定位与条文依据的校审意见

* 计算书校验：按题型分流（规则引擎 + 统一 LLM 池：计算过程 / 公式表格），单条复核失败不影响其余条目

* 规范问答：Dense+Sparse 混合检索 + Reranker 精排，FAQ 命中阈值 0.85，三档检索策略可降级

* 三层兜底：重试（最多 2 次，退避 1s/3s）→ 降级 → 系统兜底文案；超时 30s