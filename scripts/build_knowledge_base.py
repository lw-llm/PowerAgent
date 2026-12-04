# scripts/build_knowledge_base.py（阶段版：文档加载 + 分块，5.4 / 5.5 继续补全）

from pathlib import Path
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
    MarkdownTextSplitter,
)

# ── 模块级分块器单例 ──────────────────────────────────────────
_MD_HEADER_SPLITTER = MarkdownHeaderTextSplitter(
    headers_to_split_on=[
        ("#",   "H1"),
        ("##",  "H2"),
        ("###", "H3"),
        ("####", "H4"),
    ],
    strip_headers=False,
)

_CHAR_SPLITTER = RecursiveCharacterTextSplitter(
    chunk_size=512,
    chunk_overlap=100,
    separators=["\n\n", "\n", "。", "，", " ", ""],
)


# ── 文档加载（5.2 内容，此处合并为完整文件）────────────────────

def load_document(file_path: str) -> list[Document]:
    """统一文档加载入口，根据扩展名选择 Loader"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        loader = PyPDFLoader(file_path)
        pages = loader.load()
        print(f"  [PDF] 加载完成：{len(pages)} 页 ← {path.name}")
        return pages
    elif ext in (".md", ".markdown"):
        loader = TextLoader(file_path, encoding="utf-8")
        docs = loader.load()
        print(f"  [MD]  加载完成：{len(docs[0].page_content)} 字符 ← {path.name}")
        return docs
    else:
        raise ValueError(
            f"不支持的文件类型：{ext}\n"
            f"当前支持：.pdf / .md / .markdown\n"
            f"提示：可用 markitdown 将 Word/PPT 转换为 .md 后再导入"
        )


# ── PDF 分块 ──────────────────────────────────────────────────

def split_pdf_documents(pages: list[Document]) -> list[Document]:
    """PDF 文档分块：过滤空页 + RecursiveCharacterTextSplitter"""
    non_empty_pages = [p for p in pages if len(p.page_content.strip()) > 20]
    skipped = len(pages) - len(non_empty_pages)
    if skipped > 0:
        print(f"  过滤空页：{skipped} 页（图片/扫描件页）")

    chunks = _CHAR_SPLITTER.split_documents(non_empty_pages)
    # print(f'chunks-->{chunks}')
    for chunk in chunks:
        filename = Path(chunk.metadata.get("source", "未知文件")).stem
        page_num = chunk.metadata.get("page", 0) + 1
        chunk.metadata["source_name"] = f"{filename} 第{page_num}页"

    print(f"  [PDF] 分块完成：{len(non_empty_pages)} 页 → {len(chunks)} 个 chunk")
    return chunks


# ── Markdown 分块 ─────────────────────────────────────────────

def split_markdown_documents(
    docs: list[Document],
    chunk_size: int = 512,      # 代码类内容默认 512，纯文字可调低到 600~800
    chunk_overlap: int = 100,
) -> list[Document]:
    """Markdown 文档分块：MarkdownHeaderTextSplitter + MarkdownTextSplitter 两阶段"""
    splitter = MarkdownTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    header_chunks: list[Document] = []
    for doc in docs:
        # print(f'doc:{doc}')
        sections = _MD_HEADER_SPLITTER.split_text(doc.page_content)
        # print('*'*80)
        # print(f'sections: {sections}')
        # print(f'sections: {len(sections)}')
        source_path = doc.metadata.get("source", "")
        for section in sections:
            section.metadata["source"] = source_path
        header_chunks.extend(sections)
    # print(f'长度header_chunks-->{len(header_chunks)}')
    # print(f'header_chunks-->{header_chunks[0]}')
    final_chunks = splitter.split_documents(header_chunks)
    print(f'len(final_chunks) = {len(final_chunks)}')
    print(f"final_chunks[0] = {final_chunks[0]}")
    for chunk in final_chunks:
        source_path = chunk.metadata.get("source", "")
        filename    = Path(source_path).stem if source_path else "未知文件"
        parts = [
            chunk.metadata.get("H1", ""),
            chunk.metadata.get("H2", ""),
            chunk.metadata.get("H3", ""),
            chunk.metadata.get("H4", ""),
        ]
        parts = [p for p in parts if p]
        chunk.metadata["source_name"] = (
            f"{filename} > {' > '.join(parts)}" if parts else filename
        )

    print(f"  [MD]  分块完成：{len(docs)} 个文件 → {len(final_chunks)} 个 chunk")
    return final_chunks


# ── 条文级分块（规范/标准专用）────────────────────────────────
import re

_CLAUSE_START_RE = re.compile(
    # 支持「第 4.2.1 条」「第十二条」「第 5.1.1 条之三」等写法：
    # 条号允许小数分段（GB 规范的主流写法），行首锚定用 MULTILINE。
    r"^\s*(第\s*[0-9一二三四五六七八九十百千零〇]+(?:\.[0-9]+)*\s*条"
    r"(?:之[一二三四五六七八九十]+)?)\s*",
    re.MULTILINE,
)


def _looks_like_standard(docs: list[Document]) -> bool:
    """粗判是否为规范条文型文档：出现 5 次以上“第 X 条”即认为是。"""
    text = "\n".join(d.page_content for d in docs[:20])
    return len(_CLAUSE_START_RE.findall(text)) >= 5


def split_clause_documents(docs: list[Document], max_clause_len: int = 800) -> list[Document]:
    """按“第 X 条”切块，保持条文完整性；超长条文再按句子二次切分。

    规范问答最怕“一条被切断成两半”：检索到半条会答错取值或漏掉“应/不应”。
    """
    chunks: list[Document] = []
    for doc in docs:
        text = doc.page_content
        source = doc.metadata.get("source", "")
        filename = Path(source).stem if source else "未命名规范"

        # 按条文起始位置切分（保留条号在正文开头）
        matches = list(_CLAUSE_START_RE.finditer(text))
        if not matches:
            chunks.append(doc)
            continue
        for i, m in enumerate(matches):
            start = m.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            clause_text = text[start:end].strip()
            if len(clause_text) < 10:
                continue
            clause_no = re.sub(r"\s+", "", m.group(1))  # 统一成「第4.2.1条」，便于检索与引用比对
            pieces = (
                [clause_text] if len(clause_text) <= max_clause_len
                else [p for p in _CHAR_SPLITTER.split_text(clause_text) if p.strip()]
            )
            for piece in pieces:
                chunks.append(Document(
                    page_content=piece,
                    metadata={
                        "source": source,
                        "source_name": f"{filename} {clause_no}",
                        "clause_no": clause_no,
                        "chunk_type": "clause",
                    },
                ))
    print(f"  [规范] 条文级分块完成：{len(docs)} 个文件 → {len(chunks)} 个条文块")
    return chunks


# ── 统一分块入口 ──────────────────────────────────────────────

def split_documents(docs: list[Document], file_path: str) -> list[Document]:
    """统一分块入口：规范型文档走条文级切分，其余按扩展名选择策略。"""
    if _looks_like_standard(docs):
        return split_clause_documents(docs)
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        return split_pdf_documents(docs)
    elif ext in (".md", ".markdown"):
        return split_markdown_documents(docs)
    else:
        raise ValueError(f"不支持的文件类型：{ext}")

import uuid
from langchain_core.documents import Document
from backend.core.knowledge_base import BGEMEmbedder, DocumentChunk, generate_chunk_id

BATCH_SIZE = 12   # BGE-M3 批量推理大小（12 = 速度与显存的经验平衡点）


def embed_chunks(
    chunks: list[Document],
    discipline_id: str,
    document_id: str,
    tenant_id: str = "tenant_default",
    version: str = "1.0",
) -> list[DocumentChunk]:
    """
    对 split_documents() 产出的 chunk 列表做 BGE-M3 嵌入，返回 DocumentChunk 列表。

    BGE-M3 推理为 CPU / GPU-bound，按 BATCH_SIZE 批量处理：
    - 减少模型推理次数（每次推理有固定启动开销）
    - 控制显存/内存峰值（整批一次性推理会爆显存）

    Args:
        chunks:      split_documents() 返回的 list[Document]
        discipline_id:   所属规范 UUID
        document_id: 文档的 UUID（用于 Milvus 幂等更新，删旧插新）
        tenant_id:   租户 ID，用于 Milvus 多租户过滤
        version:     规范版本号

    Returns:
        list[DocumentChunk]，每项包含 dense + sparse 向量，可直接写入 Milvus
    """
    embedder = BGEMEmbedder.get_instance()   # 单例，首次调用加载模型
    all_doc_chunks: list[DocumentChunk] = []

    total = len(chunks)
    for batch_start in range(0, total, BATCH_SIZE):
        batch = chunks[batch_start: batch_start + BATCH_SIZE]
        texts = [c.page_content for c in batch]
        # print(f"texts: {texts}")
        # BGE-M3 批量推理：同时拿到 dense 和 sparse
        dense_vecs, sparse_vecs = embedder.encode(texts, batch_size=BATCH_SIZE)

        for i, (chunk, dense, sparse) in enumerate(zip(batch, dense_vecs, sparse_vecs)):
            global_index = batch_start + i  # 在整个文档中的顺序编号

            all_doc_chunks.append(DocumentChunk(
                id=generate_chunk_id(chunk.page_content, document_id, global_index),
                content=chunk.page_content,
                embedding=dense,
                sparse_embedding=sparse,
                discipline_id=discipline_id,
                document_id=document_id,
                source_name=chunk.metadata.get("source_name", ""),
                chunk_type=chunk.metadata.get("chunk_type", "text"),
                chunk_index=global_index,
                version=version,
                clause_no=chunk.metadata.get("clause_no", ""),
                tenant_id=tenant_id,
            ))
        done = min(batch_start + BATCH_SIZE, total)
        print(f"  嵌入进度：{done}/{total}")

    print(f"  嵌入完成：{len(all_doc_chunks)} 个 DocumentChunk")
    return all_doc_chunks

# ── 常量 ─────────────────────────────────────────────────────

MAX_CONTEXT_CONCURRENCY = 5    # Contextual 上下文生成的最大并发 LLM 请求数

CONTEXTUAL_CHUNK_PROMPT = """\
<document>
{document_text}
</document>

以下是需要在整个规范文件中定位的条文块：
<chunk>
{chunk_content}
</chunk>

请用一句简洁的中文，说明这条内容在整份规范中的位置与适用范围（如“位于第 4 章配电线路保护，适用于低压配电回路”），以便改善检索效果。
只输出这一句描述，不要加任何前缀或标签。"""
# ── Step 2.5：Contextual RAG 上下文增强 ─────────────────────

from backend.core.llm_factory import get_llm
import asyncio

async def generate_chunk_context(
    llm,
    document_text: str,
    chunk_content: str,
    semaphore: asyncio.Semaphore,
) -> str:
    """
    用 LLM 为单个 chunk 生成一句定位描述。

    失败时返回空字符串，调用方保留原始 chunk 文本（降级处理）。

    Args:
        llm:           DeepSeek LLM 实例（via get_llm）
        document_text: 整篇文档全文（截断至 8000 字）
        chunk_content: 当前 chunk 的原始文本
        semaphore:     并发限流（最多 MAX_CONTEXT_CONCURRENCY 个 LLM 请求同时进行）
    """
    async with semaphore:
        try:
            from langchain_core.messages import HumanMessage
            prompt = CONTEXTUAL_CHUNK_PROMPT.format(
                document_text=document_text,
                chunk_content=chunk_content,
            )
            resp = await llm.ainvoke([HumanMessage(content=prompt)])
            ctx = (
                resp.text
                if hasattr(resp, "text") and not callable(resp.text)
                else str(resp.content)
            ).strip()
            return ctx
        except Exception as e:
            print(f"   [warning] 上下文生成失败，保留原始 chunk：{e}")
            return ""



async def add_context(
    chunks: list[Document],
    docs: list[Document],
    concurrency: int = MAX_CONTEXT_CONCURRENCY,
) -> list[Document]:
    """
    Contextual RAG：并发为所有 chunk 生成上下文描述，拼接到 chunk 文本前方。

    拼接后格式：
        "<上下文描述一句话>\\n\\n<原始 chunk 文本>"

    拼接后再做嵌入（embed_chunks），向量同时编码"在哪里"和"说了什么"两层信息。

    Args:
        chunks:      split_documents() 输出的 list[Document]
        docs:        load_document() 输出的原始 list[Document]（用于构建全文参考）
        concurrency: 最大并发 LLM 请求数（默认 5，防止触发 API 限流）

    Returns:
        page_content 已被就地修改（拼接上下文）的 list[Document]
    """
    # 拼接全文供 LLM 参考（截断 8000 字，避免超出模型 context 长度）
    full_doc_text = "\n\n".join(d.page_content for d in docs)[:8000]
    # print(f'full_doc_text: {full_doc_text}')
    llm       = get_llm("qa", temperature=0)
    semaphore = asyncio.Semaphore(concurrency)

    # 并发调用 LLM，为每个 chunk 生成上下文描述
    contexts = await asyncio.gather(*[
        generate_chunk_context(llm, full_doc_text, c.page_content, semaphore)
        for c in chunks
    ])
    # print("*"*80)
    # print(f'contexts: {contexts}')
    # print("*"*80)
    # print(f'原始的chunks[0]-->{chunks[0]}')
    enriched = 0
    for chunk, ctx in zip(chunks, contexts):
        if ctx:
            chunk.page_content = f"{ctx}\n\n{chunk.page_content}"
            enriched += 1

    print(f"  上下文增强完成：{enriched}/{len(chunks)} 个 chunk 已添加描述")
    return chunks
# ── Step 4：写入 Milvus ────────────────────────────────────────

from backend.core.knowledge_base import KnowledgeBaseClient
def write_to_milvus(doc_chunks: list[DocumentChunk]) -> None:
    """
    将 embed_chunks() 产出的 DocumentChunk 列表写入 Milvus。

    先按 document_id 删除同文档旧版本 chunk，再批量 upsert，
    保证文档更新时不残留旧数据。
    """
    if not doc_chunks:
        print("  ⚠️  无 chunk 可写入，跳过")
        return

    kb          = KnowledgeBaseClient()
    document_id = doc_chunks[0].document_id

    print(f"  🗑️  删除旧版本 chunk（document_id={document_id[:8]}…）")
    kb.delete_document_chunks(document_id)

    written = kb.upsert_chunks(doc_chunks)
    print(f"  ✅ 写入完成：{written} 个 chunk → knowledge_domain")

# ── 主流水线 ─────────────────────────────────────────────────

async def build_pipeline(
    file_path:   str,
    discipline_id:   str,
    document_id: str,
    tenant_id:   str = "tenant_default",
    version:     str = "1.0",
    use_context: bool = True,
) -> None:
    """
    知识库建库完整流水线（五步）：

      Step 1   读取文档（PyPDFLoader / TextLoader）
      Step 2   智能分块（MarkdownHeaderTextSplitter / RecursiveCharacterTextSplitter）
      Step 2.5 Contextual RAG 上下文增强（LLM 并发，可跳过）
      Step 3   BGE-M3 嵌入（dense + sparse 双向量）
      Step 4   写入 Milvus（MilvusClient upsert）
    """
    print(f"\n{'='*55}")
    print(f" PowerAgent 知识库构建")
    print(f" 文件      ：{file_path}")
    print(f" 规范      ：{discipline_id}")
    print(f" 文档 ID   ：{document_id}")
    print(f" 租户      ：{tenant_id}")
    print(f" Contextual RAG：{'启用' if use_context else '跳过（--no-context）'}")
    print(f"{'='*55}\n")

    # Step 1：读取
    print("📖 Step 1/4  读取文档…")
    docs = load_document(file_path)

    # Step 2：分块
    print("\n✂️  Step 2/4  智能分块…")
    chunks = split_documents(docs, file_path)

    # Step 2.5：Contextual RAG（可选）
    if use_context and chunks:
        print(f"\n🧠 Step 2.5  Contextual RAG 上下文增强"
              f"（并发={MAX_CONTEXT_CONCURRENCY}）…")
        chunks = await add_context(chunks, docs)

    # Step 3：嵌入
    print("\n🔢 Step 3/4  BGE-M3 嵌入…")
    doc_chunks = embed_chunks(
        chunks,
        discipline_id=discipline_id,
        document_id=document_id,
        tenant_id=tenant_id,
        version=version,
    )

    # Step 4：写入
    print("\n💾 Step 4/4  写入 Milvus…")
    write_to_milvus(doc_chunks)

    print(f"\n🎉 完成！共处理 {len(doc_chunks)} 个 chunk")
    print(f"   document_id = {document_id}")
    print(f"   ⚠️  更新此文档时请保留此 document_id")



if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description="构建 PowerAgent 规范知识库")
    parser.add_argument("--file", default="../samples/GB／T51048-2025电化学储能电站设计标准[完整扫描版].pdf", help="待导入的 .md / .pdf")
    parser.add_argument("--no-context", action="store_true", help="跳过 Contextual RAG（无 LLM 额度时用）")
    parser.add_argument("--discipline-id", default="", help="复用已有规范 UUID；不传则新建")
    args = parser.parse_args()

    file_path = args.file
    # docs = load_document(file_path)
    # chunks = split_documents(docs, file_path)
    # print(f"len(chunks) = {len(chunks)}")
    # print(f"chunks[0] = {chunks[0]}")
    # print("*"*80)
    # all_doc_chunks = embed_chunks(chunks, discipline_id=str(uuid.uuid4()), document_id=str(uuid.uuid4()))
    # print(f'all_doc_chunks = {len(all_doc_chunks)}')
    # print(f'all_doc_chunks[0] = {all_doc_chunks[0]}')
    discipline_id = args.discipline_id or str(uuid.uuid4())
    document_id = str(uuid.uuid4())
    asyncio.run(build_pipeline(file_path, discipline_id, document_id,
                               use_context=not args.no_context))
