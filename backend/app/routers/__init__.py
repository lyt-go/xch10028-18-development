"""业务路由汇总：外审专用固定路径优先注册，通用资源路由兜底 /api/{module}。"""
from __future__ import annotations

from app.routers import external_review, resource

ROUTERS = [external_review, resource]
