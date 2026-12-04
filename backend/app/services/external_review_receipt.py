"""外审标本收件凭据。

凭据记录的是一次实际送外审的「收件范围」：送出时把每件标本当时的馆内编号
连同不可变的遗物档案 id（artifact_id）一起固化，作为后续核验残片身份的唯一
凭据。馆方之后可以给遗物换号，但凭据里当时列出的标本编号不可被擦去。

领域要点：
- 导出凭据即向审查方交付一份带接收范围的外审标本收件凭据；
- 外审签到后审查方用原凭据回传签署意见，接收端是否收到回执单独留痕；
- 回传/采纳一律核到凭据里固化的实际残片（artifact_id），不按编号文本匹配，
  另一件恰好同号的库藏器物不能代签；
- 一份凭据对一件残片只采纳一份有效意见；未分期与检测无结论各自留可区分记录；
- 新旧编号发生归属冲突时，资格判定返回原通道是否仍有手续资格，需要换签收件号
  时仍复用这份已签意见，不重新做鉴定。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 三类审查结论必须在记录里可区分。
PERIOD_CONCLUSION = "已分期"
UNPERIODIZED = "未分期"
INCONCLUSIVE = "检测无结论"
CONCLUSION_TYPES = (PERIOD_CONCLUSION, UNPERIODIZED, INCONCLUSIVE)

# 只有「已分期」是可被采纳为有效分期意见的结论。
ADOPTABLE = (PERIOD_CONCLUSION,)

# 凭据生命周期状态。
STATUS_CREATED = "已建立"
STATUS_SENT = "已送出"
STATUS_CHECKED_IN = "外审已签到"
STATUS_RETURNED = "意见已回传"
STATUS_ACKED = "接收端已确认"
STATUS_ADOPTED = "意见已采纳"
STATUS_ARCHIVED = "已归档"


class ExternalReviewReceiptService(BaseModuleService):
    MODULE = "external_review_receipt"
    ENTITY = "外审标本收件凭据"
    LIST_FIELDS = ["收件号", "审查方", "外审组", "送出日期", "凭据状态说明"]
    REQUIRED_FIELDS = ["收件号", "审查方"]
    STATUS_ORDER = [
        STATUS_CREATED, STATUS_SENT, STATUS_CHECKED_IN,
        STATUS_RETURNED, STATUS_ACKED, STATUS_ADOPTED, STATUS_ARCHIVED,
    ]
    ACTION_RULES = {
        "外审签到": STATUS_CHECKED_IN,
        "确认接收": STATUS_ACKED,
        "归档凭据": STATUS_ARCHIVED,
    }

    # ------------------------------------------------------------------
    # 通用登记/动作骨架：工作台可直接登记凭据并走签到、确认、归档动作。
    # ------------------------------------------------------------------
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        code = str(values["收件号"]).strip()
        if any(row.get("收件号") == code for row in rows):
            return None, [f"收件号 {code} 已存在，不能重复登记"]
        entry: dict[str, Any] = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = STATUS_CREATED
        entry["pending"] = True
        entry["abnormal"] = False
        entry["标本清单"] = []
        entry["外审意见"] = []
        entry["换号对照"] = []
        entry["新对照凭据"] = None
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "外审签到":
            return self._checkin(entry)
        if action == "确认接收":
            return self._acknowledge(entry)
        if action == "归档凭据":
            return self._archive(entry)
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    # ------------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------------
    @staticmethod
    def _find_by_code(code: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows("external_review_receipt")
             if str(row.get("收件号", "")) == str(code).strip()),
            None,
        )

    @staticmethod
    def _find_specimen(receipt: dict[str, Any], artifact_id: int) -> dict[str, Any] | None:
        return next(
            (spec for spec in receipt.get("标本清单", [])
             if int(spec.get("artifact_id")) == int(artifact_id)),
            None,
        )

    @staticmethod
    def _refresh(receipt: dict[str, Any]) -> dict[str, Any]:
        """根据意见/对照情况回填凭据状态与说明字段。"""
        opinions = receipt.get("外审意见", [])
        adopted = any(op.get("已采纳") for op in opinions)
        all_acked = bool(opinions) and all(op.get("接收回执") == "已收到" for op in opinions)
        if adopted:
            receipt["status"] = STATUS_ADOPTED
        elif all_acked:
            receipt["status"] = STATUS_ACKED
        elif opinions:
            receipt["status"] = STATUS_RETURNED
        elif receipt.get("status") == STATUS_CREATED:
            receipt["status"] = STATUS_SENT
        receipt["pending"] = receipt["status"] not in (STATUS_ADOPTED, STATUS_ARCHIVED)
        total = len(receipt.get("标本清单", []))
        signed = len(opinions)
        adopted_count = sum(1 for op in opinions if op.get("已采纳"))
        receipt["凭据状态说明"] = (
            f"标本{total}件，已回传意见{signed}份，已采纳{adopted_count}份；"
            f"原收件号{receipt.get('收件号')}"
        )
        return receipt

    def _artifact(self, artifact_id: int) -> dict[str, Any] | None:
        return store.find("artifact_register", int(artifact_id))

    # ------------------------------------------------------------------
    # 1. 新增标本导出：生成带接收范围的外审标本收件凭据。
    # ------------------------------------------------------------------
    def export_receipt(
        self, code: str, reviewer: str, group: str, sent_date: str,
        artifact_ids: list[int], remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        code = str(code or "").strip()
        reviewer = str(reviewer or "").strip()
        if not code:
            return None, "缺少收件号"
        if not reviewer:
            return None, "缺少审查方"
        if not artifact_ids:
            return None, "接收范围为空，至少选择一件外审标本"
        with store.edit(self.MODULE):
            if self._find_by_code(code):
                return None, f"收件号 {code} 已存在，不能重复导出"
            seen: set[int] = set()
            specimens: list[dict[str, Any]] = []
            for artifact_id in artifact_ids:
                artifact_id = int(artifact_id)
                if artifact_id in seen:
                    continue
                seen.add(artifact_id)
                artifact = self._artifact(artifact_id)
                if artifact is None:
                    return None, f"遗物档案 {artifact_id} 不存在，无法纳入外审接收范围"
                # 固化送出当时的编号与实际残片 id；编号以后可变，id 不可变。
                specimens.append({
                    "artifact_id": artifact["id"],
                    "原标本编号": artifact.get("遗物编号", ""),
                    "当前编号": artifact.get("遗物编号", ""),
                    "器物名称": artifact.get("器物名称", ""),
                    "遗物类型": artifact.get("遗物类型", ""),
                    "完整程度": artifact.get("完整程度", ""),
                })
            rows = store.rows(self.MODULE)
            receipt: dict[str, Any] = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "收件号": code,
                "审查方": reviewer,
                "外审组": group,
                "送出日期": sent_date,
                "备注说明": remark,
                "status": STATUS_SENT,
                "pending": True,
                "abnormal": False,
                "标本清单": specimens,
                "外审意见": [],
                "换号对照": [],
                "新对照凭据": None,
            }
            self._refresh(receipt)
            rows.append(receipt)
            return receipt, f"外审标本收件凭据 {code} 已导出，接收范围 {len(specimens)} 件"

    # 2. 外审组签到。
    def _checkin(self, receipt: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if receipt["status"] not in (STATUS_SENT, STATUS_CREATED, STATUS_CHECKED_IN):
            return None, f"凭据当前为「{receipt['status']}」，外审组不能再签到"
        receipt["status"] = STATUS_CHECKED_IN
        self._refresh(receipt)
        return receipt, f"外审组已在收件号 {receipt['收件号']} 签到"

    # ------------------------------------------------------------------
    # 3. 回传一份签署完的分期意见（核到实际残片，不按编号文本）。
    # ------------------------------------------------------------------
    def submit_opinion(
        self, receipt_id: int, artifact_id: int, submitted_code: str,
        conclusion: str, period: str, reviewer: str, opinion_date: str,
    ) -> tuple[dict[str, Any] | None, str]:
        if conclusion not in CONCLUSION_TYPES:
            return None, f"结论类型必须是 {'、'.join(CONCLUSION_TYPES)} 之一"
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
            if receipt["status"] not in (STATUS_CHECKED_IN, STATUS_RETURNED, STATUS_ACKED):
                return None, f"凭据当前为「{receipt['status']}」，尚未签到，不能回传意见"
            specimen = self._find_specimen(receipt, int(artifact_id))
            if specimen is None:
                # 关键防线：另一件同号器物不在本凭据接收范围内，直接拒绝。
                return None, (
                    f"实际残片（遗物档案 {artifact_id}）不在收件号 {receipt['收件号']} "
                    "的接收范围内，不能凭同名编号代签"
                )
            if any(int(op.get("artifact_id")) == int(artifact_id) and op.get("已签署")
                   for op in receipt.get("外审意见", [])):
                return None, "该残片已有一份签署意见，一件残片只保留一份有效意见"
            # 审查方用原号提交：提交编号必须是凭据固化的原标本编号。
            if str(submitted_code).strip() != str(specimen["原标本编号"]):
                return None, (
                    f"提交编号 {submitted_code} 与凭据固化的原标本编号 "
                    f"{specimen['原标本编号']} 不一致，不能受理"
                )
            opinion = {
                "意见编号": f"OP-{receipt['收件号']}-{artifact_id}",
                "artifact_id": int(artifact_id),
                "原标本编号": specimen["原标本编号"],
                "提交编号": str(submitted_code).strip(),
                "结论类型": conclusion,
                "分期意见": period if conclusion == PERIOD_CONCLUSION else "",
                "鉴定人": reviewer,
                "意见日期": opinion_date,
                "已签署": True,
                "接收回执": "未收到",
                "已采纳": False,
            }
            receipt.setdefault("外审意见", []).append(opinion)
            self._refresh(receipt)
            return receipt, f"签署意见已回传，核到实际残片 {specimen['原标本编号']}（档案{artifact_id}）"

    # 接收端确认回执。
    def _acknowledge(self, receipt: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        opinions = receipt.get("外审意见", [])
        if not opinions:
            return None, "凭据尚无回传意见，接收端无法确认回执"
        for op in opinions:
            op["接收回执"] = "已收到"
        self._refresh(receipt)
        return receipt, f"收件号 {receipt['收件号']} 的回传意见接收回执已确认"

    # ------------------------------------------------------------------
    # 4. 馆方补报标本换号；另一件库藏可能恰好占用原包同名编号。
    # ------------------------------------------------------------------
    def renumber_artifact(
        self, receipt_id: int, artifact_id: int, new_code: str,
    ) -> tuple[dict[str, Any] | None, str]:
        new_code = str(new_code or "").strip()
        if not new_code:
            return None, "缺少新馆内编号"
        # 先在凭据事务内完成校验并登记对照，再单独改写遗物档案，避免跨模块嵌套写。
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
            specimen = self._find_specimen(receipt, int(artifact_id))
            if specimen is None:
                return None, (
                    f"实际残片（遗物档案 {artifact_id}）不在收件号 {receipt['收件号']} "
                    "接收范围内，换号不能登记到本凭据"
                )
            old_code = specimen["原标本编号"]
            if new_code == old_code:
                return None, "新编号与原编号相同，无需换号"
            artifact = self._artifact(int(artifact_id))
            if artifact is None:
                return None, f"遗物档案 {artifact_id} 不存在"
            # 另一件库藏占用同名编号：同编号但不同 artifact_id 即归属冲突。
            collision_owner = next(
                (a for a in store.rows("artifact_register")
                 if str(a.get("遗物编号", "")) == old_code and int(a["id"]) != int(artifact_id)),
                None,
            )
            mapping = next(
                (m for m in receipt.get("换号对照", [])
                 if int(m.get("artifact_id")) == int(artifact_id)),
                None,
            )
            if mapping is None:
                mapping = {"artifact_id": int(artifact_id), "原标本编号": old_code, "编号沿革": []}
                receipt.setdefault("换号对照", []).append(mapping)
            if not any(step.get("新编号") == new_code for step in mapping["编号沿革"]):
                mapping["编号沿革"].append({
                    "新编号": new_code,
                    "原编号被占用": collision_owner is not None,
                    "占用档案id": collision_owner["id"] if collision_owner else None,
                    "回执状态": next(
                        (op.get("接收回执") for op in receipt.get("外审意见", [])
                         if int(op.get("artifact_id")) == int(artifact_id)),
                        "未收到",
                    ),
                })
            self._refresh(receipt)
        # 单独事务改写馆内编号；凭据里的原标本编号保持不变、不可擦去。
        with store.edit("artifact_register"):
            artifact = self._artifact(int(artifact_id))
            if artifact is None:
                return None, f"遗物档案 {artifact_id} 不存在"
            artifact["遗物编号"] = new_code
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            specimen = self._find_specimen(receipt, int(artifact_id))
            if specimen:
                specimen["当前编号"] = new_code
            self._refresh(receipt)
            conflict = collision_owner is not None
            return receipt, (
                f"档案{artifact_id}已由 {old_code} 换号为 {new_code}；"
                + (f"原编号现由另一件库藏（档案{collision_owner['id']}）占用，存在归属冲突"
                   if conflict else "原编号无其他器物占用")
            )

    # 需要换签收件号时，开具新对照凭据；复用已签意见，不重新鉴定。
    def issue_cross_reference(
        self, receipt_id: int, artifact_id: int, new_receipt_code: str,
    ) -> tuple[dict[str, Any] | None, str]:
        new_receipt_code = str(new_receipt_code or "").strip()
        if not new_receipt_code:
            return None, "缺少新对照收件号"
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
            specimen = self._find_specimen(receipt, int(artifact_id))
            if specimen is None:
                return None, "该残片不在原凭据接收范围内，不能开具新对照"
            if self._find_by_code(new_receipt_code):
                return None, f"收件号 {new_receipt_code} 已存在"
            cross = receipt.get("新对照凭据")
            if not isinstance(cross, dict):
                cross = {}
                receipt["新对照凭据"] = cross
            cross.update({
                "收件号": new_receipt_code,
                "artifact_id": int(artifact_id),
                "原标本编号": specimen["原标本编号"],
                "当前编号": specimen.get("当前编号", specimen["原标本编号"]),
                "审查方签收状态": "待审查方签收",
                "复用意见": True,
            })
            self._refresh(receipt)
            return receipt, (
                f"已开具新对照收件号 {new_receipt_code}，沿用原已签意见，不重新做鉴定"
            )

    def sign_cross_reference(
        self, receipt_id: int, artifact_id: int,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
            cross = receipt.get("新对照凭据")
            if not cross or int(cross.get("artifact_id")) != int(artifact_id):
                return None, "该残片没有待签收的新对照凭据"
            cross["审查方签收状态"] = "审查方已签收"
            self._refresh(receipt)
            return receipt, f"新对照收件号 {cross['收件号']} 已经审查方签收"

    # ------------------------------------------------------------------
    # 5. 资格判定：新旧编号归属冲突时，原通道是否仍有手续资格。
    # ------------------------------------------------------------------
    def channel_eligibility(self, receipt_id: int, artifact_id: int) -> dict[str, Any]:
        receipt = store.find(self.MODULE, receipt_id)
        if receipt is None:
            return {"ok": False, "message": f"{self.ENTITY} {receipt_id} 不存在或已归档"}
        specimen = self._find_specimen(receipt, int(artifact_id))
        if specimen is None:
            return {
                "ok": False,
                "message": f"实际残片（档案{artifact_id}）不在收件号 {receipt['收件号']} 接收范围内",
            }
        artifact = self._artifact(int(artifact_id))
        current_code = artifact.get("遗物编号", "") if artifact else specimen.get("当前编号", "")
        old_code = specimen["原标本编号"]
        renumbered = current_code != old_code
        # 同名编号归属冲突：原编号被另一件不同档案的器物占用。
        old_code_holders = [
            a for a in store.rows("artifact_register")
            if str(a.get("遗物编号", "")) == str(old_code)
        ]
        conflict = any(int(a["id"]) != int(artifact_id) for a in old_code_holders)
        cross = receipt.get("新对照凭据")
        cross_ready = bool(cross) and int(cross.get("artifact_id")) == int(artifact_id) \
            and cross.get("审查方签收状态") == "审查方已签收"
        pending_opinions = [
            op for op in receipt.get("外审意见", [])
            if int(op.get("artifact_id")) == int(artifact_id)
            and op.get("接收回执") != "已收到"
        ]
        # 原通道资格：没有归属冲突时旧收件号仍可办；冲突后须等新对照签收。
        original_qualified = not conflict
        mapping = next(
            (m for m in receipt.get("换号对照", [])
             if int(m.get("artifact_id")) == int(artifact_id)),
            None,
        )
        return {
            "ok": True,
            "收件号": receipt["收件号"],
            "artifact_id": int(artifact_id),
            "原标本编号": old_code,
            "当前馆内编号": current_code,
            "已换号": renumbered,
            "存在同名编号归属冲突": conflict,
            "同名占用档案": [
                {"id": a["id"], "遗物编号": a.get("遗物编号", "")}
                for a in old_code_holders if int(a["id"]) != int(artifact_id)
            ],
            "原通道有手续资格": original_qualified,
            "等待接收回执": bool(pending_opinions),
            "新对照凭据": cross,
            "新对照已签收": cross_ready,
            "可凭旧收件号办理": original_qualified,
            "须等新对照签收后入档": conflict and not cross_ready,
            "换号沿革": mapping.get("编号沿革", []) if mapping else [],
            "办理指引": (
                "可凭已签的旧收件号继续办理，无需重新鉴定"
                if original_qualified else
                "原编号已被另一件器物占用，原通道无手续资格；须由审查方签收新对照后凭新收件号入档，已签意见继续有效"
            ),
        }

    # ------------------------------------------------------------------
    # 6. 采纳一份有效分期意见（与遗物入库关联；未分期/无结论不入采纳）。
    # ------------------------------------------------------------------
    def adopt_opinion(
        self, receipt_id: int, artifact_id: int,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档", None
            specimen = self._find_specimen(receipt, int(artifact_id))
            if specimen is None:
                return None, (
                    f"实际残片（档案{artifact_id}）不在接收范围内，"
                    "不能用另一件同号器物代签采纳"
                ), None
            opinion = next(
                (op for op in receipt.get("外审意见", [])
                 if int(op.get("artifact_id")) == int(artifact_id) and op.get("已签署")),
                None,
            )
            if opinion is None:
                return None, "该残片没有已签署的外审意见，无法采纳", None
            if opinion.get("已采纳"):
                return None, "该残片的有效意见已采纳，一件残片只采纳一份意见", None
            if opinion["结论类型"] not in ADOPTABLE:
                return None, (
                    f"意见结论为「{opinion['结论类型']}」，不作为可采纳的有效分期意见，"
                    "记录保留但不入采纳、不办理入库"
                ), None
            eligibility = self.channel_eligibility(receipt_id, int(artifact_id))
            if not eligibility.get("原通道有手续资格", True) and not eligibility.get("新对照已签收"):
                return None, (
                    "新旧编号存在归属冲突且新对照尚未经审查方签收，暂不能入档；"
                    + eligibility.get("办理指引", "")
                ), eligibility
            opinion["已采纳"] = True
            opinion["接收回执"] = "已收到"
            adopted_period = opinion.get("分期意见", "")
            receipt["pending"] = False
            self._refresh(receipt)
            snapshot = {
                "receipt": dict(receipt),
                "artifact_id": int(artifact_id),
                "period": adopted_period,
                "receipt_code": receipt["收件号"],
            }
        # 单独事务写回陶器分期并把遗物置为已入库（入库与意见采纳关联）。
        current_code = specimen.get("当前编号", specimen["原标本编号"])
        original_code = specimen["原标本编号"]
        with store.edit("ceramic_typology"):
            ceramics = store.rows("ceramic_typology")
            ceramic = next(
                (c for c in ceramics if str(c.get("器物编号", "")) == str(current_code)),
                None,
            )
            # 仅在当前编号无记录、且原编号没有被多件类型记录共用时才回退原编号，
            # 避免同名编号的另一件器物被误写。
            if ceramic is None:
                original_matches = [
                    c for c in ceramics if str(c.get("器物编号", "")) == str(original_code)
                ]
                if len(original_matches) == 1:
                    ceramic = original_matches[0]
            if ceramic is not None:
                if adopted_period:
                    ceramic["分期断代"] = adopted_period
                ceramic["status"] = "已分期"
                ceramic["pending"] = False
        with store.edit("artifact_register"):
            artifact = self._artifact(int(artifact_id))
            if artifact is not None:
                artifact["status"] = "已入库"
                artifact["pending"] = False
                artifact["外审收件号"] = snapshot["receipt_code"]
                artifact["分期意见已采纳"] = True
        final = store.find(self.MODULE, receipt_id)
        return final, (
            f"已采纳档案{artifact_id}的有效分期意见（{adopted_period or '未注明'}），"
            f"关联收件号 {snapshot['receipt_code']}，遗物已办理入库"
        ), eligibility

    def _archive(self, receipt: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if not any(op.get("已采纳") for op in receipt.get("外审意见", [])):
            return None, "凭据尚无已采纳的有效意见，不能归档"
        receipt["status"] = STATUS_ARCHIVED
        receipt["pending"] = False
        return receipt, f"收件号 {receipt['收件号']} 已归档"

    # ------------------------------------------------------------------
    # 7. 原包按原收件号重开：固化编号不可擦去，历史意见/换号对照全部保留。
    # ------------------------------------------------------------------
    def reopen_receipt(self, code: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            receipt = self._find_by_code(code)
            if receipt is None:
                return None, f"收件号 {code} 不存在，无法重开"
            if receipt["status"] != STATUS_ARCHIVED:
                return receipt, f"收件号 {code} 本就处于可调阅状态（{receipt['status']}）"
            receipt["status"] = STATUS_ADOPTED
            receipt["pending"] = True
            # 重开不改写任何固化编号与历史记录。
            frozen = [s.get("原标本编号") for s in receipt.get("标本清单", [])]
            return receipt, (
                f"收件号 {code} 已按原号重开，当时列出的标本编号 {frozen} 保持不变"
            )

    def get_by_code(self, code: str) -> dict[str, Any] | None:
        return self._find_by_code(code)
