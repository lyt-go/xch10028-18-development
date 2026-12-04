"""外审标本收件凭据端到端核验脚本（独立临时库，不污染运行数据）。

运行：cd backend && WORKBENCH_DB=runtime/verify.sqlite3 .venv/bin/python scripts/verify_external_review.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("WORKBENCH_DB", "runtime/verify.sqlite3")
if os.path.exists(os.environ["WORKBENCH_DB"]):
    os.remove(os.environ["WORKBENCH_DB"])

from app.services.external_review_receipt import (  # noqa: E402
    INCONCLUSIVE,
    UNPERIODIZED,
    ExternalReviewReceiptService,
)
from app.services.artifact_register import ArtifactRegisterService  # noqa: E402
from app.store import store  # noqa: E402

svc = ExternalReviewReceiptService()
art_svc = ArtifactRegisterService()
PASS, FAIL = 0, 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {detail}")


def section(title: str) -> None:
    print(f"\n=== {title} ===")


# 1. 新增标本导出：带接收范围的收件凭据，固化实际残片 id 与当时编号。
section("1. 标本导出生成收件凭据")
receipt, msg = svc.export_receipt(
    "CERA-900", "省考古外审中心", "外审三组", "2026-12-01", [19, 20], "外审导出凭据")
check("导出成功", receipt is not None, msg)
receipt_id = receipt["id"]
check("接收范围固化2件", len(receipt["标本清单"]) == 2)
frozen = {s["artifact_id"]: s["原标本编号"] for s in receipt["标本清单"]}
check("固化档案19原号", frozen.get(19) == "ARTI-0019", str(frozen))
check("状态为已送出", receipt["status"] == "已送出", receipt["status"])

# 重复收件号拒绝。
dup, dmsg = svc.export_receipt("CERA-900", "X", "G", "2026-12-01", [19])
check("重复收件号被拒", dup is None, dmsg)

# 2. 外审组签到。
section("2. 外审组签到 CERA-900")
checked_in, cmsg = svc.run_action(receipt_id, "外审签到")
check("签到成功", checked_in is not None and checked_in["status"] == "外审已签到", cmsg)

# 3. 回传签署意见，核到实际残片；同号另一件不能代签。
section("3. 意见回传与同号代签拦截")
op, omsg = svc.submit_opinion(
    receipt_id, 19, "ARTI-0019", "已分期", "龙山早期", "外审专家Q", "2026-12-02")
check("档案19签署意见回传", op is not None, omsg)
# 档案21 与档案19 同名编号，但不在接收范围 → 必须拒绝。
proxy, pmsg = svc.submit_opinion(
    receipt_id, 21, "ARTI-0019", "已分期", "X", "外审专家Q", "2026-12-02")
check("同号另一件代签被拒", proxy is None, pmsg)
# 提交编号与固化原号不一致 → 拒绝。
badcode, bmsg = svc.submit_opinion(
    receipt_id, 19, "ARTI-9999", "已分期", "X", "外审专家Q", "2026-12-02")
check("非原号提交被拒", badcode is None, bmsg)
# 一件残片只保留一份有效意见。
again, amsg = svc.submit_opinion(
    receipt_id, 19, "ARTI-0019", "已分期", "X", "外审专家Q", "2026-12-02")
check("重复签署被拒", again is None, amsg)
# 未分期、检测无结论各留可区分记录。
op_un, _ = svc.submit_opinion(
    receipt_id, 20, "ARTI-0020", UNPERIODIZED, "", "外审专家Q", "2026-12-02")
check("未分期意见回传", op_un is not None)
receipt = store.find("external_review_receipt", receipt_id)
kinds = {o["结论类型"] for o in receipt["外审意见"]}
check("已分期与未分期可区分", kinds == {"已分期", "未分期"}, str(kinds))

# 4. 接收回执未确认时，馆方换号；另一件库藏占用同名编号 → 归属冲突。
section("4. 换号与同名编号归属冲突")
ren, rmsg = svc.renumber_artifact(receipt_id, 19, "ARTI-1901")
check("档案19换号", ren is not None, rmsg)
art19 = store.find("artifact_register", 19)
check("馆内编号已更新", art19["遗物编号"] == "ARTI-1901", art19["遗物编号"])
art21 = store.find("artifact_register", 21)
check("另一件仍占原号", art21["遗物编号"] == "ARTI-0019")
receipt = store.find("external_review_receipt", receipt_id)
spec19 = next(s for s in receipt["标本清单"] if s["artifact_id"] == 19)
check("凭据原标本编号未擦去", spec19["原标本编号"] == "ARTI-0019")
check("凭据记录当前新号", spec19["当前编号"] == "ARTI-1901")

# 5. 资格判定：冲突后原通道无资格，须等新对照签收。
section("5. 归属冲突下的资格判定")
elig = svc.channel_eligibility(receipt_id, 19)
check("识别归属冲突", elig["存在同名编号归属冲突"] is True, str(elig))
check("同名占用档案为21", [h["id"] for h in elig["同名占用档案"]] == [21], str(elig["同名占用档案"]))
check("原通道无手续资格", elig["原通道有手续资格"] is False)
check("须等新对照签收", elig["须等新对照签收后入档"] is True)
check("回执仍未收到", elig["等待接收回执"] is True, str(elig))

# 6. 冲突未消解时采纳被拦截，并回传资格信息。
section("6. 冲突未消解禁止采纳入档")
blocked, bmsg, binfo = svc.adopt_opinion(receipt_id, 19)
check("采纳被拦截", blocked is None, bmsg)
check("拦截附带资格判定", binfo is not None and binfo.get("存在同名编号归属冲突"))

# 入库闸门：送外审但未采纳，入库归档被拦。
gate_art, gate_msg = art_svc.run_action(19, "入库归档")
check("未采纳意见禁止入库", gate_art is None, gate_msg)

# 7. 开具新对照凭据并经审查方签收，复用已签意见不重新鉴定。
section("7. 新对照签收后恢复手续资格")
cross, cmmsg = svc.issue_cross_reference(receipt_id, 19, "CERA-900-X1")
check("开具新对照", cross is not None, cmmsg)
elig2 = svc.channel_eligibility(receipt_id, 19)
check("签收前仍须等待", elig2["新对照已签收"] is False)
signed, smsg = svc.sign_cross_reference(receipt_id, 19)
check("审查方签收新对照", signed is not None, smsg)
elig3 = svc.channel_eligibility(receipt_id, 19)
check("签收后可入档", elig3["须等新对照签收后入档"] is False and elig3["新对照已签收"] is True)

# 8. 采纳一份有效意见；未分期/无结论不可采纳；采纳关联入库。
section("8. 意见采纳与入库关联")
# 先为外审残片建立陶器类型记录（用换号后的当前编号），验证采纳后分期回写。
with store.edit("ceramic_typology"):
    crows = store.rows("ceramic_typology")
    crows.append({
        "id": max(int(r["id"]) for r in crows) + 1,
        "器物编号": "ARTI-1901", "器型类型": "罐", "纹饰描述": "绳纹",
        "胎质描述": "夹砂红陶", "制作工艺": "手制", "分期断代": "",
        "鉴定人": "待外审", "备注说明": "等待外审分期",
        "status": "待鉴定", "pending": True, "abnormal": False,
    })
adopted, amsg2, _ = svc.adopt_opinion(receipt_id, 19)
check("档案19有效意见采纳成功", adopted is not None, amsg2)
art19 = store.find("artifact_register", 19)
check("采纳后遗物已入库", art19["status"] == "已入库", art19["status"])
check("遗物记录外审收件号", art19.get("外审收件号") == "CERA-900")
ceramic = next(c for c in store.rows("ceramic_typology") if c.get("器物编号") == "ARTI-1901")
check("陶器分期已回写", ceramic["分期断代"] == "龙山早期" and ceramic["status"] == "已分期",
      str(ceramic))
receipt = store.find("external_review_receipt", receipt_id)
check("一份意见被采纳", sum(1 for o in receipt["外审意见"] if o["已采纳"]) == 1)
# 未分期不可采纳。
un_block, ubmsg, _ = svc.adopt_opinion(receipt_id, 20)
check("未分期意见不可采纳", un_block is None, ubmsg)
# 检测无结论：在 CERA-804 凭据（档案11）上验证不可采纳但记录可区分。
r804 = svc.get_by_code("CERA-804")
op804 = next(o for o in r804["外审意见"] if o["artifact_id"] == 11)
check("检测无结论记录存在且可区分", op804["结论类型"] == INCONCLUSIVE)
inc_block, ibmsg, _ = svc.adopt_opinion(r804["id"], 11)
check("检测无结论不可采纳", inc_block is None, ibmsg)

# 9. 无冲突场景：可凭旧收件号直接办理。
section("9. 无冲突时旧收件号继续有效")
receipt_b, _ = svc.export_receipt("CERA-901", "省考古外审中心", "外审三组", "2026-12-03", [5])
svc.run_action(receipt_b["id"], "外审签到")
svc.submit_opinion(receipt_b["id"], 5, "ARTI-0005", "已分期", "仰韶中期", "外审专家Q", "2026-12-04")
elig_b = svc.channel_eligibility(receipt_b["id"], 5)
check("无冲突原通道有资格", elig_b["原通道有手续资格"] is True and elig_b["可凭旧收件号办理"] is True)
adopt_b, abmsg, _ = svc.adopt_opinion(receipt_b["id"], 5)
check("凭旧收件号采纳入库", adopt_b is not None, abmsg)

# 10. 原包按原收件号重开，固化编号不被擦去。
section("10. 原收件号重开与编号固化")
arch, am = svc.run_action(receipt_id, "归档凭据")
check("凭据可归档", arch is not None and arch["status"] == "已归档", am)
reopened, rmsg2 = svc.reopen_receipt("CERA-900")
check("按原收件号重开", reopened is not None and reopened["status"] != "已归档", rmsg2)
reopened = svc.get_by_code("CERA-900")
frozen_after = {s["artifact_id"]: s["原标本编号"] for s in reopened["标本清单"]}
check("重开后原编号仍固化", frozen_after.get(19) == "ARTI-0019", str(frozen_after))
check("换号沿革保留", len(reopened["换号对照"]) == 1 and reopened["换号对照"][0]["编号沿革"])

# 11. 两次接收不会冒认另一件同号残片：档案21 始终无法进入 CERA-900。
section("11. 防冒认复核")
elig21 = svc.channel_eligibility(receipt_id, 21)
check("同号档案21不在凭据范围内", elig21.get("ok") is False, str(elig21))
art21_after = store.find("artifact_register", 21)
check("档案21未被误入库", art21_after["status"] != "已入库", art21_after["status"])

print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
sys.exit(1 if FAIL else 0)
