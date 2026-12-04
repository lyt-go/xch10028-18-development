"""外审标本收件凭据专用路由。

通用资源路由（/api/external_review_receipt/...）仍提供列表、导出、详情、登记和
签到/确认/归档动作；本路由承载凭据导出、意见回传、换号、资格判定和意见采纳等
带领域规则的操作。路径与通用 /api/{module} 不冲突（多一段子路径）。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import (
    ActionResult,
    ArtifactIdPayload,
    CrossReferencePayload,
    OpinionPayload,
    ReceiptExportPayload,
    RenumberPayload,
    ReopenPayload,
)
from app.services.external_review_receipt import ExternalReviewReceiptService

router = APIRouter(prefix="/api/external-review", tags=["外审标本收件凭据"])
service = ExternalReviewReceiptService()


def _result(entry, message: str) -> ActionResult:
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/receipts/export", response_model=ActionResult)
def export_receipt(payload: ReceiptExportPayload) -> ActionResult:
    """新增标本导出：生成带接收范围的外审标本收件凭据。"""
    entry, message = service.export_receipt(
        payload.code, payload.reviewer, payload.group or "",
        payload.sent_date or "", payload.artifact_ids, payload.remark or "",
    )
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/checkin", response_model=ActionResult)
def checkin(receipt_id: int) -> ActionResult:
    """外审组签到。"""
    entry, message = service.run_action(receipt_id, "外审签到")
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/opinions", response_model=ActionResult)
def submit_opinion(receipt_id: int, payload: OpinionPayload) -> ActionResult:
    """审查方用原号回传一份签署完的分期意见，核到当时送出的实际残片。"""
    entry, message = service.submit_opinion(
        receipt_id, payload.artifact_id, payload.submitted_code,
        payload.conclusion, payload.period or "",
        payload.reviewer or "", payload.opinion_date or "",
    )
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/acknowledge", response_model=ActionResult)
def acknowledge(receipt_id: int) -> ActionResult:
    """接收端确认回传意见的接收回执。"""
    entry, message = service.run_action(receipt_id, "确认接收")
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/renumber", response_model=ActionResult)
def renumber(receipt_id: int, payload: RenumberPayload) -> ActionResult:
    """馆方补报标本换号，登记新旧编号对照并识别同名编号归属冲突。"""
    entry, message = service.renumber_artifact(
        receipt_id, payload.artifact_id, payload.new_code)
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/cross-reference", response_model=ActionResult)
def issue_cross_reference(receipt_id: int, payload: CrossReferencePayload) -> ActionResult:
    """需要换签收件号时开具新对照凭据，复用已签意见、不重新鉴定。"""
    entry, message = service.issue_cross_reference(
        receipt_id, payload.artifact_id, payload.new_receipt_code)
    return _result(entry, message)


@router.post("/receipts/{receipt_id}/cross-reference/sign", response_model=ActionResult)
def sign_cross_reference(receipt_id: int, payload: ArtifactIdPayload) -> ActionResult:
    """审查方签收新对照。"""
    entry, message = service.sign_cross_reference(receipt_id, payload.artifact_id)
    return _result(entry, message)


@router.get("/receipts/{receipt_id}/eligibility/{artifact_id}")
def eligibility(receipt_id: int, artifact_id: int) -> dict:
    """新旧编号归属冲突时，返回原通道目前是否仍有手续资格。"""
    return service.channel_eligibility(receipt_id, artifact_id)


@router.post("/receipts/{receipt_id}/adopt", response_model=ActionResult)
def adopt(receipt_id: int, payload: ArtifactIdPayload) -> ActionResult:
    """采纳一份有效分期意见，并与遗物入库关联；冲突未消解时返回资格信息。"""
    entry, message, eligibility_info = service.adopt_opinion(
        receipt_id, payload.artifact_id)
    result = _result(entry, message)
    if eligibility_info is not None and entry is None:
        result.entry = {"资格判定": eligibility_info}
    return result


@router.post("/receipts/reopen", response_model=ActionResult)
def reopen(payload: ReopenPayload) -> ActionResult:
    """已签的原包按原收件号重开，当时列出的标本编号不可擦去。"""
    entry, message = service.reopen_receipt(payload.code)
    return _result(entry, message)


@router.get("/receipts/by-code/{code}")
def by_code(code: str) -> dict:
    """按原收件号调阅凭据（含固化标本、意见与换号对照）。"""
    receipt = service.get_by_code(code)
    return {"ok": receipt is not None, "receipt": receipt}
