"""濒危抢救编排：只读「已发布评估」的评分依据，并把依据原样落成回执。

关键约束：
- 一次编排里每个优先项目只取自一笔已发布评估的发布快照，
  评分、评估对象、传承人、门类都来自同一行，不会跨评估拼接；
- 改派中的草稿归属和未发布的变更不会进入编排；
- 编排会冻结当次的评分依据，抢救项目确认后凭回执原样还原，
  之后评估再合法改派、重新发布，也覆盖不到这张回执。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.services import ownership
from app.store import store


class _Store:
    def __init__(self) -> None:
        self.arrangements: dict[int, dict[str, Any]] = {}
        self._next_id = 1

    def next_id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value


_rescue_store = _Store()


def _score_value(raw: Any) -> float:
    """把评分结果转成可排序数值；非数值评分排在最后。"""
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return float("-inf")


def list_published_bases(craft_category_id: int) -> list[dict[str, Any]]:
    """列出门类下所有「已发布且当前有效」的评分依据。"""
    bases: list[dict[str, Any]] = []
    for ev in store.rows("evaluation"):
        basis = ownership.effective_ownership_basis(ev)
        if basis is None:
            continue
        if str(basis.get("门类ID")) != str(craft_category_id):
            continue
        bases.append(basis)
    return bases


def get_evaluation_basis(evaluation_id: int) -> dict[str, Any] | None:
    """读取一笔评估当前有效的评分依据（只认发布快照）。"""
    ev = store.find("evaluation", evaluation_id)
    return ownership.effective_ownership_basis(ev)


def arrange_rescue(
    *,
    emer_rescue_id: int,
    craft_category_id: int,
    expected_versions: dict[int, int] | None = None,
) -> dict[str, Any]:
    """按门类编排抢救项目的优先顺序。

    优先项目按评分从高到低排列；每条依据的传承人和门类都必须与评分
    出自同一笔已发布评估。expected_versions 用于乐观并发控制。
    """
    rescue = store.find("emer_rescue", emer_rescue_id)
    if rescue is None:
        return {"ok": False, "message": f"抢救项目 {emer_rescue_id} 不存在"}
    category = store.find("craft_category", craft_category_id)
    if category is None:
        return {"ok": False, "message": f"技艺分类 {craft_category_id} 不存在"}

    bases = list_published_bases(craft_category_id)
    basis_ids = {int(basis["评估ID"]) for basis in bases}

    # 先做并发校验：调用方看到的归属版本必须仍然成立。
    # 这一步放在「门类下没有依据」之前，因为并发改派本身就可能把
    # 唯一一笔依据挪到别的门类，此时应报冲突，而不是笼统报没有依据。
    if expected_versions:
        for evaluation_id, expected in expected_versions.items():
            ev = store.find("evaluation", int(evaluation_id))
            if ev is None:
                return {
                    "ok": False,
                    "conflict": True,
                    "message": f"评估 {evaluation_id} 不存在，本次编排未写入",
                }
            if int(expected) != ownership.ownership_version(ev):
                return {
                    "ok": False,
                    "conflict": True,
                    "message": (
                        f"评估 {evaluation_id} 归属已变更（当前版本 "
                        f"{ownership.ownership_version(ev)}，提交版本 {expected}），"
                        "本次编排未写入"
                    ),
                }
            if int(evaluation_id) not in basis_ids:
                return {
                    "ok": False,
                    "conflict": True,
                    "message": (
                        f"评估 {evaluation_id} 已不在门类 {craft_category_id} 的"
                        "有效依据中，本次编排未写入"
                    ),
                }

    if not bases:
        return {
            "ok": False,
            "message": f"门类 {craft_category_id} 下没有已发布的评估，无法编排优先项目",
        }

    ordered = sorted(
        bases,
        key=lambda item: (-_score_value(item.get("评分结果")), int(item["评估ID"])),
    )

    arrangement_id = _rescue_store.next_id()
    items = []
    for priority, basis in enumerate(ordered, start=1):
        frozen = deepcopy(basis)
        items.append({
            "优先级": priority,
            "评估ID": frozen["评估ID"],
            "评分结果": frozen.get("评分结果"),
            "评估对象": frozen.get("评估对象"),
            "传承人ID": frozen.get("传承人ID"),
            "传承人姓名": frozen.get("传承人姓名"),
            "门类ID": frozen.get("门类ID"),
            "门类名称": frozen.get("门类名称"),
            "归属版本": frozen.get("归属版本"),
            "评分依据": frozen,
        })

    arrangement = {
        "编排ID": arrangement_id,
        "抢救项目ID": emer_rescue_id,
        "门类ID": craft_category_id,
        "门类名称": category.get("门类名称", ""),
        "items": items,
    }
    _rescue_store.arrangements[arrangement_id] = arrangement
    return {
        "ok": True,
        "message": f"已按门类 {category.get('门类名称')} 编排 {len(items)} 个优先项目",
        "arrangement": deepcopy(arrangement),
    }


def get_arrangement(arrangement_id: int) -> dict[str, Any] | None:
    arrangement = _rescue_store.arrangements.get(arrangement_id)
    return deepcopy(arrangement) if arrangement else None


def confirm_rescue(
    *, emer_rescue_id: int, arrangement_id: int, priority: int | None = None,
) -> dict[str, Any]:
    """确认抢救：以编排冻结的依据生成回执，之后不再回读评估行。

    第一次确认的回执是该抢救项目的原始凭证，永久保留为主回执；
    之后即使对别的编排再次确认，也只追加到回执历史里，
    不会覆盖原来的评分依据。同一编排重复确认幂等。
    """
    rescue = store.find("emer_rescue", emer_rescue_id)
    if rescue is None:
        return {"ok": False, "message": f"抢救项目 {emer_rescue_id} 不存在"}
    arrangement = _rescue_store.arrangements.get(arrangement_id)
    if arrangement is None:
        return {"ok": False, "message": f"编排 {arrangement_id} 不存在"}
    if int(arrangement["抢救项目ID"]) != int(emer_rescue_id):
        return {"ok": False, "message": f"编排 {arrangement_id} 不属于抢救项目 {emer_rescue_id}"}
    items = arrangement.get("items") or []
    if not items:
        return {"ok": False, "message": f"编排 {arrangement_id} 没有可确认的评分依据"}
    if priority is None:
        chosen = items[0]
    else:
        chosen = next((item for item in items if int(item.get("优先级")) == int(priority)), None)
        if chosen is None:
            return {"ok": False, "message": f"编排 {arrangement_id} 没有优先级 {priority} 的项目"}

    history = rescue.get("抢救回执历史")
    if not isinstance(history, list):
        history = []
        rescue["抢救回执历史"] = history
    existing = rescue.get("抢救回执")
    if isinstance(existing, dict) and existing.get("编排ID") == arrangement_id \
            and existing.get("评估ID") == chosen["评估ID"]:
        return {"ok": True, "message": "抢救项目已确认，回执未变", "receipt": deepcopy(existing)}
    for old in history:
        if old.get("编排ID") == arrangement_id and old.get("评估ID") == chosen["评估ID"]:
            return {"ok": True, "message": "抢救项目已确认，回执未变", "receipt": deepcopy(old)}

    receipt = ownership.build_rescue_receipt(
        rescue_id=emer_rescue_id,
        evaluation_id=int(chosen["评估ID"]),
        artisan_id=int(chosen["传承人ID"]),
        craft_category_id=int(chosen["门类ID"]),
        basis=chosen["评分依据"],
        arrangement_id=arrangement_id,
    )
    history.append(deepcopy(receipt))
    if isinstance(existing, dict):
        # 已有主回执：新确认只进历史，原始依据保持可还原。
        pass
    else:
        # 第一次确认：回执和评分依据都冻结在抢救项目上，成为原始凭证。
        rescue["抢救回执"] = receipt
        rescue["评分依据"] = deepcopy(receipt["评分依据"])
        rescue["评分依据指纹"] = receipt["评分依据指纹"]
    if rescue.get("status") != "已确认":
        rescue["status"] = "已确认"
        rescue["pending"] = False
    return {
        "ok": True,
        "message": f"抢救项目 {emer_rescue_id} 已确认，评分依据凭回执 {receipt['回执号']} 可还原",
        "receipt": deepcopy(receipt),
    }


def get_receipt(emer_rescue_id: int) -> dict[str, Any] | None:
    rescue = store.find("emer_rescue", emer_rescue_id)
    if rescue is None:
        return None
    receipt = rescue.get("抢救回执")
    return deepcopy(receipt) if isinstance(receipt, dict) else None


def restore_basis_from_receipt(emer_rescue_id: int) -> dict[str, Any] | None:
    """凭回执还原确认时的评分依据，并核对指纹。"""
    receipt = get_receipt(emer_rescue_id)
    if receipt is None:
        return None
    basis = receipt.get("评分依据")
    if not isinstance(basis, dict):
        return None
    digest = ownership.basis_digest(basis)
    return {
        "评分依据": basis,
        "评分依据指纹": digest,
        "指纹一致": digest == receipt.get("评分依据指纹"),
        "传承人ID": receipt.get("传承人ID"),
        "门类ID": receipt.get("门类ID"),
        "评估ID": receipt.get("评估ID"),
        "回执号": receipt.get("回执号"),
    }
