#用于隐藏apikey的库的导入
from dotenv import load_dotenv
load_dotenv()
import os

from langchain_chroma import Chroma
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser

# ========== 1. 加载已持久化的向量库（验证重启可读） ==========
embeddings = OpenAIEmbeddings(
    base_url="https://api.siliconflow.cn/v1",
    api_key=os.getenv("SILICONFLOW_API_KEY"),
    model="BAAI/bge-m3"
)

vector_store = Chroma(
    persist_directory="./chroma_db",#直接通过 persist_directory读取本地已持久化的向量数据，验证了向量库重启不丢失的特性，和Redis持久化的设计思想一致
    embedding_function=embeddings,
    collection_name="langgraph_notes"
)
# 转为检索器，k表示返回最相关的前k个文本块
#`as_retriever()` 把向量库包装成标准的检索组件，
# `search_kwargs={"k": 2}` 表示每次检索返回最相关的前 2 个文本块。后续文档多了之后，可以调整 k 值来平衡召回率和精度。
retriever = vector_store.as_retriever(search_kwargs={"k": 2})

# ========== 2. 初始化大模型（和你项目现有DeepSeek配置一致） ==========
llm = ChatOpenAI(
    base_url="https://api.deepseek.com/v1",
    api_key=os.getenv("DeepSeek_API_KEY"),
    model="deepseek-chat",
    temperature=0 #让模型输出更稳定、更保守，进一步减少编造
)

# ========== 3. 定义Prompt模板：强制基于上下文回答，防幻觉 ==========
prompt = ChatPromptTemplate.from_messages([
    ("system", """你是一个严谨的文档问答助手，请严格根据下面提供的上下文内容回答用户的问题。
规则：
1. 答案只能来自提供的上下文，绝对不能编造上下文里没有的信息
2. 如果上下文里没有相关内容，请直接回答：文档中未提及该问题
3. 回答简洁准确，不要多余内容"""),
    ("human", "上下文：\n{context}\n\n用户问题：{question}")
])

# ========== 4. 工具函数：把检索到的文档块拼接成上下文文本 ==========
#由于Document对象不能直接塞进 Prompt 的 `{context}` 占位符里。Prompt 模板只认字符串。
#把每个文档的正文内容取出来，用换行拼在一起，变成一整段纯文本，刚好能填进 `{context}`。
def format_docs(docs):
    return "\n\n".join([doc.page_content for doc in docs])

# ========== 5. 构建RAG链（LCEL管道写法，标准官方写法） ==========
rag_chain = (                                                              #RunnablePassthrough 原样透传
    {"context": retriever | format_docs, "question": RunnablePassthrough()}#把最原始的输入字符串，原封不动地传给 `question` 字段
    | prompt
    | llm
    | StrOutputParser()
)

# ========== 6. 测试验证 ==========
if __name__ == "__main__":
    print("===== 测试1：文档内有答案的问题 =====")
    q1 = "LangGraph的持久化是基于什么实现的？"
    print(f"问题：{q1}")
    print(f"回答：{rag_chain.invoke(q1)}\n")

    print("===== 测试2：文档外的问题，验证防幻觉 =====")
    q2 = "LangGraph支持Python2吗？"
    print(f"问题：{q2}")
    print(f"回答：{rag_chain.invoke(q2)}")

#当调用 `rag_chain.invoke(问题)` 时，执行顺序是：
#1. 问题传给 `retriever`，去向量库检索相关文本块
#2. `format_docs` 把多个文本块拼接成一段完整的上下文字符串
#3. 上下文 + 问题一起填充进 Prompt 模板
#4. 把完整 Prompt 传给大模型，生成回答
#5. `StrOutputParser` 把模型返回的消息对象解析成纯字符串