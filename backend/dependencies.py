# backend/dependencies.py
# FastAPI 依赖注入：数据库连接（鉴权部分见 3.6）
import asyncio
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from fastapi import Depends,HTTPException,status
from fastapi.security import HTTPBearer,HTTPAuthorizationCredentials
from jose import JWTError,jwt
from backend.config import get_settings

settings = get_settings()

# ── PostgreSQL 异步连接池 ──────────────────────────────────────
engine = create_async_engine(
    settings.database_url,        # 来自 config.py（3.3），最终来自 .env.local（3.1）
    pool_size=10,                 # 连接池基础大小
    max_overflow=20,              # 高峰时最多再额外开 20 个连接
    echo=False,                   # 改 True 会打印所有 SQL，调试时可临时打开
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：获取异步数据库会话，自动提交 / 回滚 / 关闭"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
#---JWT鉴权————————————
bearer_scheme=HTTPBearer()      # FastAPI 安全方案：自动从请求头解析 "Authorization: Bearer <token>"
async def get_current_user(
        # Depends(bearer_scheme)：FastAPI 自动取出 Bearer Token；没带或格式错会直接 401
        credentials:HTTPAuthorizationCredentials=Depends(bearer_scheme),
)->dict:
    """
    FastAPI 依赖：验证 JWT Token，返回当前用户信息。
    返回 {"user_id": str, "role": str, "tenant_id": str}；Token 无效则抛 401。
    """
    # 预先准备好「401 凭证无效」异常，多处复用
    # print(f'credentials-->{credentials}')
    # print(f'credentials.credentials-->{credentials.credentials}')
    print('*'*80)
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的认证凭证",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        # 用密钥和算法解码 Token；若签名不对/过期，会抛 JWTError
        payload = jwt.decode(
            credentials.credentials,            # 实际的 token 字符串
            settings.jwt_secret_key,            # 验签密钥（和签发时同一个）
            algorithms=[settings.jwt_algorithm],
        )
        # print(f'payload-->{payload}')
        user_id: str = payload.get("sub")                                  # 标准字段 sub = 用户ID
        role: str = payload.get("role", "designer")                         # 角色
        tenant_id: str = payload.get("tenant_id", settings.default_tenant_id)  # 租户

        if not user_id:                         # Token 里没有用户ID，视为无效
            raise credentials_exception

    except JWTError:                            # 解码失败（签名错/过期等）
        raise credentials_exception

    return {"user_id": user_id, "role": role, "tenant_id": tenant_id}


def require_roles(*allowed: str):
    """角色守卫：只允许指定角色访问（如校审人签审、校审人待办）。"""
    async def _dep(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user.get("role") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="当前角色无权执行该操作",
            )
        return current_user
    return _dep
