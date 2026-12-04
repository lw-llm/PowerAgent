-- ============================================================
-- PowerAgent PostgreSQL 数据库初始化脚本
-- 场景：电力设计院校审（设计文件校审 / 计算书校验 / 规范问答 / 技术答辩）
-- Docker 启动时自动执行（挂载到 /docker-entrypoint-initdb.d/）
-- ============================================================

-- 启用 UUID 自动生成扩展
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================
-- 用户与权限表
-- ============================================================
CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    username        VARCHAR(64) NOT NULL,
    email           VARCHAR(128) NOT NULL,
    password_hash   VARCHAR(256) NOT NULL,
    role            VARCHAR(16) NOT NULL CHECK (role IN ('designer', 'reviewer', 'admin')),
    department_id   UUID,                                  -- 所属部门/专业室（原 class_id）
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, email)
);
CREATE INDEX idx_users_tenant_id ON users (tenant_id);
CREATE INDEX idx_users_role ON users (role);
CREATE INDEX idx_users_department_id ON users (department_id);

-- ============================================================
-- 知识库待补充队列（低置信度问题回流，供规范管理员补录）
-- ============================================================
CREATE TABLE IF NOT EXISTS knowledge_pending_queue (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    question        TEXT NOT NULL,
    designer_id     UUID REFERENCES users(id),
    confidence      FLOAT NOT NULL,
    status          VARCHAR(16) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'resolved', 'dismissed')),
    resolved_by     UUID REFERENCES users(id),
    resolved_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_knowledge_pending_queue_tenant_id ON knowledge_pending_queue (tenant_id);
CREATE INDEX idx_knowledge_pending_queue_status ON knowledge_pending_queue (status);

-- ============================================================
-- 计算书校验相关表
-- ============================================================
-- calc_books：一套计算书模板（如「35kV 变电站电气一次计算书」）
--   id        —— 内部主键，只在系统间传递（外键、URL、日志），不给人看
--   book_code —— 业务编号，必填；一本计算书一个号，租户内唯一
CREATE TABLE IF NOT EXISTS calc_books (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    book_code       VARCHAR(64) NOT NULL,
    title           VARCHAR(256) NOT NULL,
    description     TEXT,
    due_date        TIMESTAMPTZ,
    created_by      UUID REFERENCES users(id),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_calc_books_tenant_book_code UNIQUE (tenant_id, book_code)
);
CREATE INDEX idx_calc_books_tenant_id ON calc_books (tenant_id);

-- check_items：计算书中的一个核查条目
--   input_param    → 设计输入参数取值核对（规则引擎：单位换算 + 数值容差）
--   calc_process   → 计算过程与结论复核（LLM 分步判定）
--   formula_table  → 公式、表格、规范引用核查（LLM 一致性）
CREATE TABLE IF NOT EXISTS check_items (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    calc_book_id    UUID REFERENCES calc_books(id) ON DELETE CASCADE,
    item_no         INT NOT NULL,
    item_type       VARCHAR(16) NOT NULL
                    CHECK (item_type IN ('input_param', 'calc_process', 'formula_table')),
    content         TEXT NOT NULL,
    expected_value  TEXT,
    score           INT NOT NULL DEFAULT 10,
    clause_tag      VARCHAR(128),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_check_items_calc_book_id ON check_items (calc_book_id);
CREATE INDEX idx_check_items_clause_tag ON check_items (clause_tag);

-- check_criteria：计算过程条目的分步核查点
CREATE TABLE IF NOT EXISTS check_criteria (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    item_id         UUID REFERENCES check_items(id) ON DELETE CASCADE,
    criterion       TEXT NOT NULL,
    criterion_score INT NOT NULL,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    confirmed_by    UUID REFERENCES users(id),
    confirmed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_check_criteria_item_id ON check_criteria (item_id);

-- calc_submissions：设计人提交的计算书
CREATE TABLE IF NOT EXISTS calc_submissions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    calc_book_id    UUID REFERENCES calc_books(id),
    designer_id     UUID REFERENCES users(id),
    source          VARCHAR(16) NOT NULL DEFAULT 'docx'
                    CHECK (source IN ('docx', 'online', 'miniapp')),
    doc_minio_path  VARCHAR(512),
    status          VARCHAR(16) NOT NULL DEFAULT 'submitted'
                    CHECK (status IN ('submitted', 'ai_processing', 'pending_review', 'reviewed', 'published')),
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at    TIMESTAMPTZ,
    issue_tags      JSONB,
    issue_tags_summary TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (calc_book_id, designer_id)
);
CREATE INDEX idx_calc_submissions_tenant_id ON calc_submissions (tenant_id);
CREATE INDEX idx_calc_submissions_calc_book_id ON calc_submissions (calc_book_id);
CREATE INDEX idx_calc_submissions_designer_id ON calc_submissions (designer_id);
CREATE INDEX idx_calc_submissions_status ON calc_submissions (status);

-- calc_reviews：每条核查条目的 AI 判定 + 校审人确认
CREATE TABLE IF NOT EXISTS calc_reviews (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    submission_id   UUID REFERENCES calc_submissions(id) ON DELETE CASCADE,
    item_id         UUID REFERENCES check_items(id),
    item_type       VARCHAR(16) NOT NULL,
    clause_tag      VARCHAR(128),
    designer_input  TEXT,
    ai_score        INT,
    ai_feedback     TEXT,
    ai_raw_result   JSONB,
    reviewer_score  INT,
    reviewer_comment TEXT,
    final_score     INT,
    needs_review    BOOLEAN NOT NULL DEFAULT FALSE,
    reviewed_by     UUID REFERENCES users(id),
    reviewed_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_calc_reviews_submission_id ON calc_reviews (submission_id);
CREATE INDEX idx_calc_reviews_needs_review ON calc_reviews (needs_review);
CREATE INDEX idx_calc_reviews_clause_tag ON calc_reviews (clause_tag);

-- ============================================================
-- 设计文件校审相关表
-- ============================================================
CREATE TABLE IF NOT EXISTS design_reviews (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    designer_id     UUID REFERENCES users(id),
    doc_minio_path  VARCHAR(512) NOT NULL,
    doc_structure   JSONB,      -- 结构化提取结果（工程信息/章节/设备表/图纸/引用规范）
    scores          JSONB,      -- AI 六维度评分 + 加权总分
    issues          JSONB,      -- 逐条校审意见（优先级/定位/条文/建议）
    summary         JSONB,      -- 整体结论
    reviewer_id     UUID REFERENCES users(id),   -- 确认该报告的校审人
    reviewer_comment TEXT,                       -- 校审人意见
    final_scores    JSONB,      -- 校审人确认后的六维评分 + 加权总分
    reviewed_at     TIMESTAMPTZ,
    status          VARCHAR(16) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'processing', 'pending_review', 'published', 'failed')),
    error_msg       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_design_reviews_tenant_id ON design_reviews (tenant_id);
CREATE INDEX idx_design_reviews_designer_id ON design_reviews (designer_id);
CREATE INDEX idx_design_reviews_status ON design_reviews (status);

-- ============================================================
-- 技术答辩陪练相关表
-- ============================================================
CREATE TABLE IF NOT EXISTS defense_questions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    content         TEXT NOT NULL,
    difficulty      VARCHAR(8) NOT NULL DEFAULT 'medium'
                    CHECK (difficulty IN ('easy', 'medium', 'hard')),
    tags            JSONB NOT NULL DEFAULT '[]',
    specialty       VARCHAR(128) NOT NULL DEFAULT 'general',   -- 专业方向：电气一次/继电保护/线路/新能源…
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      UUID REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_defense_questions_tenant_id ON defense_questions (tenant_id);
CREATE INDEX idx_defense_questions_specialty ON defense_questions (specialty);
CREATE INDEX idx_defense_questions_difficulty ON defense_questions (difficulty);
CREATE INDEX idx_defense_questions_is_active ON defense_questions (is_active);

CREATE TABLE IF NOT EXISTS defense_sessions (
    id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id        VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    designer_id      UUID REFERENCES users(id),
    session_id       VARCHAR(128) NOT NULL,
    thread_id        VARCHAR(128) NOT NULL UNIQUE,
    specialty        VARCHAR(128) NOT NULL DEFAULT '',
    design_review_id UUID REFERENCES design_reviews(id),
    summary          TEXT,
    report           JSONB,
    overall_score    INT,
    status           VARCHAR(16) NOT NULL DEFAULT 'in_progress'
                     CHECK (status IN ('in_progress', 'finished')),
    finished_at      TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_defense_sessions_tenant_id  ON defense_sessions (tenant_id);
CREATE INDEX idx_defense_sessions_designer_id ON defense_sessions (designer_id);
CREATE INDEX idx_defense_sessions_session_id ON defense_sessions (session_id);
CREATE INDEX idx_defense_sessions_status     ON defense_sessions (status);

-- ============================================================
-- 规范问答会话表
-- ============================================================
CREATE TABLE IF NOT EXISTS qa_sessions (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    designer_id     UUID REFERENCES users(id),
    thread_id       VARCHAR(128) NOT NULL UNIQUE,
    summary         TEXT,
    summary_version INT NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_qa_sessions_tenant_id ON qa_sessions (tenant_id);
CREATE INDEX idx_qa_sessions_designer_id ON qa_sessions (designer_id);
CREATE INDEX idx_qa_sessions_thread_id ON qa_sessions (thread_id);

-- ============================================================
-- 规范问答消息表（刷新/重启后历史不丢）
-- ============================================================
CREATE TABLE IF NOT EXISTS qa_messages (
    id              BIGSERIAL PRIMARY KEY,
    tenant_id       VARCHAR(64) NOT NULL DEFAULT 'tenant_default',
    designer_id     UUID REFERENCES users(id),
    thread_id       VARCHAR(160) NOT NULL,
    session_id      VARCHAR(128) NOT NULL,
    role            VARCHAR(16) NOT NULL CHECK (role IN ('user', 'assistant')),
    content         TEXT NOT NULL,
    answer_mode     VARCHAR(32),          -- rag / web_augmented / llm_direct / general
    confidence      DOUBLE PRECISION,
    sources         JSONB,                -- 引用条文列表
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_qa_messages_thread   ON qa_messages (thread_id, created_at);
CREATE INDEX idx_qa_messages_designer ON qa_messages (designer_id, created_at DESC);

-- ============================================================
-- 自动更新 updated_at 触发器
-- ============================================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'users',
        'calc_books', 'calc_submissions', 'calc_reviews',
        'design_reviews', 'defense_sessions',
        'defense_questions', 'qa_sessions'
    ]
    LOOP
        EXECUTE format('
            CREATE TRIGGER trg_%s_updated_at
            BEFORE UPDATE ON %s
            FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
        ', t, t);
    END LOOP;
END;
$$;
