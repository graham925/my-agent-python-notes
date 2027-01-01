"""RAG(Retrieval-Augmented Generation)检索增强生成"""
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

# ========== 1. 加载本地文档 ==========
# TextLoader 读取纯文本/Markdown 文件，封装成 LangChain 标准 Document 对象
loader = TextLoader("test_doc.md", encoding="utf-8")
documents = loader.load()

print(f"原始文档总数量：{len(documents)} 份")
print(f"原始文档总字符数：{len(documents[0].page_content)} 个字符\n")

# ========== 2. 初始化文本切分器 ==========
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,       # 每个文本块的最大字符数
    chunk_overlap=50,     # 相邻块的重叠字符数，避免语义断裂（如果切分的时候完全不重叠，硬邦邦按长度砍断，很容易出现**一句话刚好被切成两半**的情况
                          # 单独看前半句或者后半句，语义都不完整，向量匹配度会很低，可能搜不到这段关键内容。）
    separators=[          # 切分优先级：先按大段切，再按句子切，最后硬切
        "\n\n",   # 段落分隔
        "\n",     # 行分隔
        "。",     # 中文句号
        "！",
        "？",
        " ",      # 空格
        ""        # 最后兜底：按单个字符硬切
    ]
)

# ========== 3. 执行切分 ==========
split_docs = text_splitter.split_documents(documents)

# ========== 4. 输出验证结果 ==========
print(f"切分后总块数：{len(split_docs)} 块\n")
print("===== 第 1 块内容 =====")
print(split_docs[0].page_content)
print("\n===== 第 2 块内容 =====")
print(split_docs[1].page_content)
