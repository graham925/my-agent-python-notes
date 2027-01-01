from fastapi import FastAPI,HTTPException,Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse,JSONResponse
import time

from contextlib import asynccontextmanager
from common.redis_client import init_redis, close_redis


# 导入拆分好的路由模块
from routers.tasks import router as tasks_router
from routers.chat import router as chat_router
from routers.search import router as search_router

"""
所有企业级 FastAPI 项目，主文件从上到下都遵循这个统一结构：

1. 导入各种依赖
2. 创建 `app = FastAPI()` 应用实例
3. **全局配置层**：中间件、全局异常处理器、生命周期、全局依赖
4. **业务路由层**：`app.include_router(...)` 逐个挂载各个业务模块
5. （可选）启动入口
"""

@asynccontextmanager
async def lifespan(app: FastAPI):
    # yield 之前：服务启动前执行，连接 Redis
    await init_redis()
    yield
    # yield 之后：服务关闭前执行，释放连接
    await close_redis()

app = FastAPI(title="Agent后端服务", lifespan=lifespan)


# ========== 全局中间件 ==========
# 添加CORS跨域中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],      # 允许所有来源，开发用；生产环境改成具体域名
    allow_credentials=True,   # 允许携带cookie
    allow_methods=["*"],      # 允许所有请求方法（GET/POST等）
    allow_headers=["*"],      # 允许所有请求头
)

#统计每个接口的执行耗时，同时直观理解洋葱模型的执行顺序
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    # 1. 请求进来时：记录开始时间（前置逻辑）
    start_time = time.time()

    # 2. 交给下一层中间件，最终走到接口业务
    response = await call_next(request)

    # 3. 响应返回时：计算耗时，加到响应头里（后置逻辑）
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)

    return response

# ========== 全局异常处理 ==========
# #拦截所有手动抛出的 HTTP 异常（404、401 等）
@app.exception_handler(HTTPException)
async def http_exception_handler(request:Request,exc:HTTPException):
    """统一处理我们手动抛出的HTTP错误，比如任务不存在404、未授权401"""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code":exc.status_code,
            "message":exc.detail,
            "data":None
        }
    )

#拦截参数校验异常（422 错误，Pydantic 校验失败）
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request:Request,exc:RequestValidationError):
    """统一处理参数传错的情况，把默认的冗长格式简化成友好提示
    取第一个错误，因为可能不止一个错误
    """
    first_error=exc.errors()[0]
    error_msg=f"参数错误：{first_error.get('msg')}"
    return JSONResponse(
        status_code=422,
        content={
            "code":422,
            "message":error_msg,
            "data":None
        }
    )

#兜底拦截所有未处理的异常（500 服务器内部错误）
@app.exception_handler(Exception)
async def all_exception_handler(request:Request,exc:Exception):
    """兜底：所有没捕获的代码错误都走这里，避免返回难看的HTML错误页"""
    return JSONResponse(
        status_code=500,
        content={
            "code":500,
            "message":"服务器内部错误",
            "data":None
        }
    )

#根路径之间跳转调试文档链接
@app.get("/")
async def root():
    return RedirectResponse(url="/docs")

# ========== 注册业务路由 ==========
app.include_router(tasks_router, prefix="/tasks")
app.include_router(chat_router, prefix="/chat")
app.include_router(search_router, prefix="/search")

# ========== 启动入口 ==========
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)