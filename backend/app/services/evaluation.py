"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services import ownership
from app.services.base import BaseModuleService
from app.store import store


class EvaluationService(BaseModuleService):
    MODULE = "evaluation"
    ENTITY = "评估报告"
    OPERATION_TERM = "发布评估"
    LIST_FIELDS = ["评估对象", "评估周期", "评分结果", "评估机构", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["评估对象", "评估周期", "评分结果"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"发布评估": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if self.ACTION_RULES.get(action) is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == self.OPERATION_TERM:
            problem = self._ownership_problem(entry)
            if problem:
                # 归属不完整时拒绝发布，保持原状态，不留下半截依据。
                return None, problem

        entry["status"] = self.ACTION_RULES[action]
        entry["pending"] = entry["status"] != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS

        if action == self.OPERATION_TERM:
            # 每次发布都以当前归属重新生成一份完整快照：
            # 评分、评估对象、传承人、门类全部取自同一笔评估。
            entry["发布快照"] = ownership.build_ownership_snapshot(entry)
            entry["发布版本"] = int(entry.get("发布版本") or 0) + 1
            entry["已发布归属版本"] = ownership.ownership_version(entry)
        return entry, f"{self.ENTITY}已{action}"

    def publish(self, entry_id: int, expected_version: int | None = None) -> dict[str, Any]:
        """发布评估；可带归属版本做乐观并发控制。

        评估员拿到的归属版本若已被别人改派，则整笔拒绝、不覆盖任何依据。
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": f"{self.ENTITY} {entry_id} 不存在或已归档"}
        current = ownership.ownership_version(entry)
        if expected_version is not None and int(expected_version) != current:
            return {
                "ok": False,
                "conflict": True,
                "message": (
                    f"{self.ENTITY} {entry_id} 归属已变更（当前版本 {current}，"
                    f"提交版本 {expected_version}），本次发布未生效"
                ),
                "version": current,
            }
        result, message = self.run_action(entry_id, self.OPERATION_TERM)
        if result is None:
            return {"ok": False, "message": message}
        return {"ok": True, "message": message, "entry": result, "version": current}

    def _ownership_problem(self, entry: dict[str, Any]) -> str | None:
        """发布前确认传承人和门类都存在且成对，避免发布出悬空归属。"""
        artisan_id = entry.get("传承人ID")
        category_id = entry.get("门类ID")
        if not artisan_id or not category_id:
            return f"{self.ENTITY} {entry.get('id')} 缺少传承人或门类归属，不能发布"
        if store.find("artisan", int(artisan_id)) is None:
            return f"{self.ENTITY} {entry.get('id')} 的传承人 {artisan_id} 不存在，不能发布"
        if store.find("craft_category", int(category_id)) is None:
            return f"{self.ENTITY} {entry.get('id')} 的门类 {category_id} 不存在，不能发布"
        return None

    def ownership(self, entry_id: int) -> dict[str, Any] | None:
        """当前归属、归属版本与已发布依据。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        published = entry.get("发布快照")
        return {
            "归属版本": ownership.ownership_version(entry),
            "当前归属": {
                "传承人ID": entry.get("传承人ID"),
                "传承人姓名": entry.get("传承人姓名"),
                "门类ID": entry.get("门类ID"),
                "门类名称": entry.get("门类名称"),
            },
            "已发布依据": published if isinstance(published, dict) else None,
            "发布版本": entry.get("发布版本", 0),
        }

    def effective_basis(self, entry_id: int) -> dict[str, Any] | None:
        """该评估当前有效的评分依据（只认已发布快照）。"""
        return ownership.effective_ownership_basis(store.find(self.MODULE, entry_id))
