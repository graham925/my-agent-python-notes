# 学习笔记与面试备忘

## Redis Saver 简化点
- 只存最新 checkpoint，没做多版本回放 → 完整版按 checkpoint_id 存历史
- put_writes 存了但 get_tuple 没读回 pending_writes → 中断恢复需要读回
- 异步方法是同步包了一层 → 接 FastAPI 时用 asyncio.to_thread 或 redis.asyncio
- 用 pickle 且没 TTL → 生产换受控序列化 + 加过期清理
