"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class ReceiptExportPayload(BaseModel):
    code: str
    reviewer: str
    group: str | None = None
    sent_date: str | None = None
    artifact_ids: list[int] = Field(default_factory=list)
    remark: str | None = None


class OpinionPayload(BaseModel):
    artifact_id: int
    submitted_code: str
    conclusion: str
    period: str | None = None
    reviewer: str | None = None
    opinion_date: str | None = None


class RenumberPayload(BaseModel):
    artifact_id: int
    new_code: str


class CrossReferencePayload(BaseModel):
    artifact_id: int
    new_receipt_code: str


class ArtifactIdPayload(BaseModel):
    artifact_id: int


class ReopenPayload(BaseModel):
    code: str
