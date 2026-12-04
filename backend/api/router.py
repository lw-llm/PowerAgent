# backend/api/router.py
# API 路由总入口

from fastapi import APIRouter
from backend.api.v1 import auth, qa, calc, review, defense, unified_chat  # 六个子模块

api_router = APIRouter()                              # 总路由

# 把每个子 router 带前缀 + 标签聚合进来
api_router.include_router(auth.router,          prefix="/auth",      tags=["认证"])
api_router.include_router(unified_chat.router,  prefix="/chat",      tags=["AI 校审助手"])   # 统一入口
api_router.include_router(qa.router,            prefix="/qa",        tags=["规范智能问答"])  # 规范问答
api_router.include_router(calc.router,          prefix="/calc",      tags=["计算书校验"])  # 计算书校验
api_router.include_router(review.router,        prefix="/review",    tags=["设计文件校审"])  # 设计文件校审
api_router.include_router(defense.router,       prefix="/defense",   tags=["技术答辩陪练"])  # 技术答辩陪练
