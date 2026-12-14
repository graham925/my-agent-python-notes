from dotenv import load_dotenv
load_dotenv()
import os
from langchain.chat_models import init_chat_model
from langchain.tools import tool
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import InMemorySaver


# 1、初始化大模型，统一接口，兼容所有OpenAI格式的模型  替换成你自己的 api_key 和 base_url
model = init_chat_model(
    model="deepseek-chat",  # 模型名称，按你用的服务填
    model_provider="openai",
    base_url="https://api.deepseek.com",  # 接口地址
    api_key=os.getenv("api_key"),
    temperature=0.7
)
# ========== 2. 定义工具 ==========
@tool
def add(a: int, b: int) -> int:
    """计算两个数字的和，返回相加结果。当用户需要做加法运算时使用这个工具。"""
    return a + b

# 把所有工具放进列表，后面统一绑定给模型
tools = [add]
# 把工具绑定给模型，模型就知道自己有哪些工具可用了
model_with_tools = model.bind_tools(tools)

# ========== 2.5 全局初始化 Prompt 和链（只执行一次） ==========
# 系统提示词，用来给 Agent 定人设、定规则、定输出格式
prompt = ChatPromptTemplate.from_messages([
        ("system", "你是一个专业的AI助手，回答简洁准确。遇到计算类问题请使用工具，不要自己心算。"),
        ("placeholder", "{messages}")
    ])
chain = prompt | model_with_tools

# ========== 3. 对话节点：只做执行，不做初始化 ==========
"""
之前我们自己定义了 `State` 类，写了 `messages: Annotated[list, add_messages]`。
`MessagesState` 是 LangGraph 内置的、已经定义好的标准消息状态，里面已经帮你写好了 messages 字段和追加规则，不用我们自己重复写了，
做工具调用、对话场景直接用它就行，省事又规范"""
def chat_node(state: MessagesState):
    response = chain.invoke(state)
    return {"messages": [response]}


# 工具执行节点：LangGraph 内置好了，直接用
tool_node = ToolNode(tools)

# ========== 4. 定义分支判断函数 ==========
def should_continue(state: MessagesState):
    """判断下一步该干嘛：要调用工具就走工具节点，不用就直接结束"""
    last_message = state["messages"][-1]
    # 如果模型回复里带了工具调用指令，就继续走工具节点
    if last_message.tool_calls:
        return "tools"
    # 否则直接结束
    return END

# ========== 5. 构建工作流图 ==========
builder = StateGraph(MessagesState)
builder.add_node("chat", chat_node)
builder.add_node("tools", tool_node)

# 起点 → 聊天节点
builder.add_edge(START, "chat")
# 聊天节点后走条件分支：要么调用工具，要么结束
builder.add_conditional_edges("chat", should_continue)
# 工具执行完，回到聊天节点，让模型根据结果组织语言回答
builder.add_edge("tools", "chat")

# ========== 6. 挂载记忆，编译运行 ==========
memory = InMemorySaver()
#把点连线，在图上组织起来
graph = builder.compile(checkpointer=memory)

if __name__ == "__main__":
    # ===== 新增：单独验证工具本身 =====
    print("=== 任务1：单独验证工具 ===")
    print(add.invoke({"a": 1, "b": 2}))  # 应该输出 3

    config = {"configurable": {"thread_id": "test_user_001"}}

    # 测试1：普通聊天，不用工具
    print("=== 测试1：普通对话 ===")
    r1 = graph.invoke(
        {"messages": [("human", "你好，我叫小明")]},
        config=config
    )
    print(r1["messages"][-1].content)

    # 测试2：需要计算的问题，自动调用工具
    print("\n=== 测试2：加法计算 ===")
    r2 = graph.invoke(
        {"messages": [("human", "12345 加上 67890 等于多少？")]},
        config=config
    )
    print(r2["messages"][-1].content)

    # ===== 新增：打印完整消息链路 =====
    print("\n--- 完整消息链路 ---")
    for m in r2["messages"]:
        print(type(m).__name__, getattr(m, "tool_calls", None), getattr(m, "content", "")[:50])