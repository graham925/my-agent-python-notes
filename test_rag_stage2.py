#用于隐藏apikey的库的导入
from dotenv import load_dotenv
load_dotenv()
import os

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_openai import OpenAIEmbeddings
from langchain_chroma import Chroma

# ========== 1. 手动加载文档（替代TextLoader，消除community依赖） ==========
with open("test_doc.md", "r", encoding="utf-8") as f:
    content = f.read()
# 封装成 LangChain 标准 Document 对象
documents = [Document(page_content=content, metadata={"source": "test_doc.md"})]

print(f"原始文档总字符数：{len(documents[0].page_content)} 个字符\n")

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=50,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)
split_docs = text_splitter.split_documents(documents)
print(f"切分完成，共 {len(split_docs)} 个文本块\n")

# ========== 2. 初始化 Embedding 模型 ==========
# 用硅基流动的兼容OpenAI接口，调用中文BGE嵌入模型
embeddings = OpenAIEmbeddings(
    base_url="https://api.siliconflow.cn/v1",
    api_key=os.getenv("SILICONFLOW_API_KEY"),  # 替换成你的API Key
    model="BAAI/bge-m3"  # 硅基流动稳定支持的中文嵌入模型
)

# ========== 3. 创建向量库并入库 ==========
# persist_directory：向量库持久化到本地的目录
# collection_name：集合名称，相当于数据库里的表
vector_store = Chroma.from_documents(
    documents=split_docs,
    embedding=embeddings,
    persist_directory="./chroma_db",
    collection_name="langgraph_notes"
)

# ========== 4. 验证入库结果 ==========
print(f"向量库已创建，集合名称：langgraph_notes")
print(f"向量总数：{vector_store._collection.count()} 条\n")

# 简单测试检索：搜一个问题，返回最相关的1块
query = "LangGraph的持久化是怎么实现的？"
results = vector_store.similarity_search(query, k=1)
print("===== 检索测试结果 =====")
print(results[0].page_content)
