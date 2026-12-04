class PowerAgentBaseError(Exception):
    """所有 PowerAgent 自定义异常的基类（继承 Python 内置的 Exception）。
        比普通异常多带两样上下文：是哪个 Agent 出的错、以及任意细节字典。"""
    def __init__(self,message:str,agent_type:str="",details:dict=None):
        # message：错误描述文字；agent_type：哪个 Agent（qa/calc/...）；details：额外细节
        super().__init__(message)
        # message：错误描述文字；agent_type：哪个 Agent（qa/calc/...）；details：额外细节
        super().__init__(message)          # 调用父类 Exception 的初始化，把错误消息存好
        self.agent_type = agent_type       # 记录出错的 Agent 类型，方便日志与排查
        self.details = details or {}       # 记录细节字典；传 None 时用空字典 {} 兜底，避免后续访问报错
class LLMAPIError(PowerAgentBaseError):
    """大模型API调用失败（超时、限流、网络错误）。属于可重试异常。"""
    pass                        # 无需额外逻辑，直接继承基类的能力即可
class AgentExecutionError(PowerAgentBaseError):
    """Agent 业务逻辑执行失败。"""
    pass
class PipelineError(PowerAgentBaseError):
    """多 Agent Pipeline（流水线编排）失败。"""
    pass
class IntentRouteError(PowerAgentBaseError):
    """意图识别路由失败（没判断出该交给哪个 Agent）。"""
    pass
class MilvusConnectionError(PowerAgentBaseError):
    """Milvus 向量库连接失败。属于【可重试】异常。"""
    pass
class FilePaserError(PowerAgentBaseError):
    """文件解析失败（Word / PDF）。"""
    pass
class InvalidInputError(PowerAgentBaseError):
    """用户输入不合法。属于【不可重试】异常（重试也不会变合法）。"""
    pass
class AuthenticationError(PowerAgentBaseError):
    """认证失败。属于【不可重试】异常。"""
    pass

if __name__ == '__main__':
    # test_exceptions.py（项目根目录）
    # from backend.core.exceptions import PowerAgentBaseError, LLMAPIError
    #
    # # 抛出一个带上下文的异常，并用基类捕获
    # try:
    #     raise LLMAPIError("DeepSeek 超时", agent_type="qa", details={"timeout": 30})
    # except PowerAgentBaseError as e:
    #     print("捕获:", type(e).__name__, "| msg:", e, "| agent:", e.agent_type, "| details:", e.details)
    #
    # print("LLMAPIError 是 PowerAgentBaseError 子类:", issubclass(LLMAPIError, PowerAgentBaseError))
    import asyncio
    from sqlalchemy import text
    from backend.dependencies import get_db
    async def main():
        # 模拟 FastAPI 调用依赖：迭代一次拿到 session，跑一条查询
        async for db in get_db():
            r = await db.execute(text(
                "SELECT current_database(), "
                "count(*) FROM information_schema.tables WHERE table_schema = :s"
            ), {"s": "public"})
            row = r.fetchone()
            print("get_db 连到库:", row[0])
            print("public 下表数量:", row[1])


    asyncio.run(main())
    print("get_db 测试通过 ✅")

