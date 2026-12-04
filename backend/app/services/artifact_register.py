"""遗物登记 -- 出土遗物的登记与管理。上游依赖地层记录，下游供文物修复和陶器类型学引用。"""
from __future__ import annotations
from typing import Any
from app.services.base import BaseModuleService
from app.store import store


class ArtifactRegisterService(BaseModuleService):
    MODULE = "artifact_register"
    ENTITY = "遗物档案"
    LIST_FIELDS = ["遗物编号", "出土地点", "出土层位", "遗物类型", "器物名称", "完整程度", "登记人", "备注说明"]
    REQUIRED_FIELDS = ["遗物编号", "出土地点", "出土层位"]
    STATUS_ORDER = ["待登记", "已登记", "已清洗", "已入库"]
    ACTION_RULES = {"确认遗物": "已登记", "清洗登记": "已清洗", "入库归档": "已入库"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "出土层位"
    LINK_TARGET = "stratum_record"
    LINK_TARGET_FIELD = "层位编号"
    CROSS_CHECK = [
        {"actions": ["确认遗物"], "module": "stratum_record",
         "link_field": "出土层位", "target_field": "层位编号",
         "require_statuses": ["已记录", "已复核"], "require_exists": True},
    ]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 入库与外审标本收件凭据的意见采纳关联：送外审的陶器须先采纳有效分期意见。
        if action == "入库归档":
            gate = self._external_review_gate(entry_id)
            if gate is not None:
                return None, gate
        return super()._run_action(entry_id, action)

    def _external_review_gate(self, entry_id: int) -> str | None:
        """返回阻止入库的原因；可入库时返回 None。按固化的档案 id 核验，不认同名编号。"""
        artifact = store.find(self.MODULE, entry_id)
        if artifact is None:
            return None
        receipts = store.rows("external_review_receipt")
        linked = [
            receipt for receipt in receipts
            if any(int(spec.get("artifact_id")) == entry_id
                   for spec in receipt.get("标本清单", []))
        ]
        if not linked:
            return None  # 未送外审的遗物按常规流程入库
        for receipt in linked:
            adopted = any(
                int(op.get("artifact_id")) == entry_id and op.get("已采纳")
                for op in receipt.get("外审意见", [])
            )
            if not adopted:
                return (
                    f"该遗物已列入外审收件号 {receipt.get('收件号')}，"
                    "须先采纳一份有效的外审分期意见后才能入库归档"
                )
        return None

    def artifact_lifecycle(self, artifact_id: int) -> dict[str, Any]:
        """遗物全生命周期：出土层位→修复状态→类型鉴定→环境监测。"""
        entry = store.find(self.MODULE, artifact_id)
        if entry is None:
            return {"ok": False, "message": f"遗物 {artifact_id} 不存在"}
        art_code = entry.get("遗物编号", "")
        restorations = [r for r in store.rows("restoration_record")
                        if str(r.get("修复对象", "")) == art_code]
        ceramics = [r for r in store.rows("ceramic_typology")
                    if str(r.get("器物编号", "")) == art_code]
        env_records = []
        for rest in restorations:
            env_records.extend([r for r in store.rows("conservation_env")
                                if str(r.get("保存空间", "")) == rest.get("修复对象", "")])
        photos = [r for r in store.rows("photography_log")
                  if str(r.get("拍摄对象", "")) == art_code]
        return {
            "ok": True, "artifact": entry,
            "restorations": [{"id": r["id"], "method": r.get("修复方法"), "status": r.get("status")} for r in restorations],
            "ceramic_analyses": [{"id": c["id"], "type": c.get("器型类型"), "period": c.get("分期断代")} for c in ceramics],
            "environment_records": len(env_records),
            "photos": len(photos),
        }