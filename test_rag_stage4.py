#用于隐藏apikey的库的导入
from dotenv import load_dotenv
load_dotenv()
import os

import pickle
import redis
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
from langchain_chroma import Chroma
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple
from typing import Optional

# ========== 1. Redis持久化存档器 ==========
class SimpleRedisSaver(BaseCheckpointSaver):
    def __init__(self, redis_conn: redis.Redis, prefix: str = "lg_checkpoint"):
        super().__init__()
        self.redis = redis_conn
        self.prefix = prefix
    # 用thread_id来生成redis_key来区分不同
    def _get_checkpoint_key(self, thread_id: str) -> str:
        return f"{self.prefix}:{thread_id}"

    def _get_writes_key(self, thread_id: str, task_id: str) -> str:
        return f"{self.prefix}:writes:{thread_id}:{task_id}"

    def put(self, config, checkpoint, metadata, new_versions):
        thread_id = config["configurable"]["thread_id"]
        key = self._get_checkpoint_key(thread_id)
        data = pickle.dumps({"checkpoint": checkpoint, "metadata": metadata})
        self.redis.set(key, data)

    def get_tuple(self, config) -> Optional[CheckpointTuple]:
        thread_id = config["configurable"]["thread_id"]
        key = self._get_checkpoint_key(thread_id)
        data = self.redis.get(key)
        if not data:
            return None
        loaded = pickle.loads(data)
        return CheckpointTuple(config=config, checkpoint=loaded["checkpoint"], metadata=loaded["metadata"])

    def put_writes(self, config, writes, task_id):
        thread_id = config["configurable"]["thread_id"]
        key = self._get_writes_key(thread_id, task_id)
        data = pickle.dumps(writes)
        self.redis.set(key, data)

    async def aput(self, config, checkpoint, metadata, new_versions):
        self.put(config, checkpoint, metadata, new_versions)
    async def aget_tuple(self, config) -> Optional[CheckpointTuple]:
        return self.get_tuple(config)
    async def aput_writes(self, config, writes, task_id):
        self.put_writes(config, writes, task_id)


# ========== 2. 向量检索能力 ==========
embeddings = OpenAIEmbeddings(
    base_url="https://api.siliconflow.cn/v1",
    api_key=os.getenv("SILICONFLOW_API_KEY"),
    model="BAAI/bge-m3"
)

vector_store = Chroma(
    persist_directory="./chroma_db",
    embedding_function=embeddings,
    collection_name="langgraph_notes"
)
# 转为检索器，k表示返回最相关的前k个文本块
retriever = vector_store.as_retriever(search_kwargs={"k": 2})


# ========== 3. 工具定义 ==========
@tool
def add(a: int, b: int) -> int:
    """计算两个整数的和，返回相加结果。当用户需要做加法运算时使用这个工具。"""
    return a + b

@tool
def search_docs(query: str) -> str:
    """查询本地LangGraph学习笔记文档，返回相关的知识片段。
    当用户询问LangGraph相关概念、原理、组件等文档内包含的问题时调用此工具。
    通用常识、闲聊、计算类问题不要调用。"""
    docs = retriever.invoke(query)
    return "\n\n".join([doc.page_content for doc in docs])

# 把所有工具放进列表，后面统一绑定给模型
tools = [add, search_docs]


# ========== 4. 大模型 + 系统提示词约束 ==========
model = ChatOpenAI(
    base_url="https://api.deepseek.com/v1",
    api_key=os.getenv("DeepSeek_API_KEY"),
    model="deepseek-chat",
    temperature=0
)
# 把工具绑定给模型，模型就知道自己有哪些工具可用了
model_with_tools = model.bind_tools(tools)

# 系统提示词：明确回答规则，收紧防幻觉约束
SYSTEM_PROMPT = """你是一个严谨的助手。
规则：
1. 如果调用了检索工具，请严格根据工具返回的文档内容回答，不要编造文档外的信息
2. 如果文档中没有相关内容，请明确说明：文档中未提及该内容
3. 计算类问题必须使用工具计算，不得口算
4. 回答简洁准确"""


# ========== 5. 工作流节点 ==========
def chat_node(state: MessagesState):
    # 把系统提示词拼在消息最前面，再传给模型
    messages = [SystemMessage(content=SYSTEM_PROMPT)] + state["messages"]
    response = model_with_tools.invoke(messages)
    return {"messages": [response]}

# 工具执行节点：LangGraph 内置好了，直接用
tool_node = ToolNode(tools)

def should_continue(state: MessagesState):
    last_message = state["messages"][-1]
    if last_message.tool_calls:
        return "tools"
    return END

builder = StateGraph(MessagesState)
builder.add_node("chat", chat_node)
builder.add_node("tools", tool_node)
builder.add_edge(START, "chat")
builder.add_conditional_edges("chat", should_continue)
builder.add_edge("tools", "chat")

# 挂载Redis持久化
redis_conn = redis.Redis(host="127.0.0.1", port=6379, db=0)
memory = SimpleRedisSaver(redis_conn)
# 把点连线，在图上组织起来
graph = builder.compile(checkpointer=memory)


# ========== 6. 验证 ==========
if __name__ == "__main__":
    config = {"configurable": {"thread_id": "test_rag_agent_002"}}

    print("=== 测试1：文档问题 ===")
    r1 = graph.invoke(
        {"messages": [("human", "LangGraph的持久化是基于什么实现的？")]},
        config=config
    )
    print(r1["messages"][-1].content)
    print()

    print("=== 测试2：计算问题 ===")
    r2 = graph.invoke(
        {"messages": [("human", "135加246等于多少？")]},
        config=config
    )
    print(r2["messages"][-1].content)

    print("=== 测试3：文档外问题 ===")
    r3 = graph.invoke(
        {"messages": [("human", "LangGraph 支持 Java 吗？")]},
        config=config
    )
    print(r3["messages"][-1].content)

    print("=== 测试4：闲聊记忆 ===")
    r4 = graph.invoke(
        {"messages": [("human", "我叫小明，今年24岁")]},#我叫什么？今年多大了？
        config=config
    )
    print(r4["messages"][-1].content)
