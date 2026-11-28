"""评估归属快照：把「已发布」的评估归属冻结成一份不可变依据。

评估报告在发布时会同时带出四件事：评分结果、评估对象、传承人和门类。
濒危抢救只能读取这份发布快照，不能读取评估行上尚未发布的新改派，
否则一次编排里可能混入不同版本甚至不同评估的字段。

快照一旦写入就只读；后续合法改派只改评估行上的草稿归属，
必须重新发布才会生成新的发布快照。
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

PUBLISHED_STATUS = "已确认"
WITHDRAWN_STATUS = "已撤回"


def ownership_version(evaluation: dict[str, Any]) -> int:
    """评估归属的修订号：每次成功改派加一，用来标识发布快照的版本。"""
    try:
        return int(evaluation.get("归属版本") or 1)
    except (TypeError, ValueError):
        return 1


def build_ownership_snapshot(evaluation: dict[str, Any]) -> dict[str, Any]:
    """从评估行当前归属生成一份完整、自洽的归属快照。

    所有字段一次取齐，调用方不需要（也不应该）再去别的评估行补字段。
    """
    return {
        "评估ID": int(evaluation["id"]),
        "评分结果": evaluation.get("评分结果"),
        "评估对象": evaluation.get("评估对象"),
        "传承人ID": evaluation.get("传承人ID"),
        "传承人姓名": evaluation.get("传承人姓名"),
        "门类ID": evaluation.get("门类ID"),
        "门类名称": evaluation.get("门类名称"),
        "归属版本": ownership_version(evaluation),
    }


def freeze_published_snapshot(evaluation: dict[str, Any]) -> dict[str, Any] | None:
    """为「已发布但还没有快照」的历史数据补一份发布快照。

    只在评估当前状态仍是已发布、且传承人和门类都齐全时补写。
    补写发生在改派之前，因此冻结下来的是改派前的旧归属；
    已有快照则原样返回，不读取评估行上尚未发布的新归属。
    """
    snapshot = evaluation.get("发布快照")
    if isinstance(snapshot, dict) and snapshot:
        return snapshot
    if evaluation.get("status") != PUBLISHED_STATUS:
        return None
    if not evaluation.get("传承人ID") or not evaluation.get("门类ID"):
        return None
    snapshot = build_ownership_snapshot(evaluation)
    evaluation["发布快照"] = snapshot
    return snapshot


def effective_ownership_basis(evaluation: dict[str, Any] | None) -> dict[str, Any] | None:
    """返回一笔评估当前有效的评分依据。

    - 只有发布过的评估才有有效依据；
    - 已撤回的评估，旧依据不再对外有效；
    - 已发布后又被改派、尚未重新发布的，仍返回上一次发布快照；
    - 每次返回副本，调用方无法改到快照本身。
    """
    if evaluation is None:
        return None
    if evaluation.get("status") == WITHDRAWN_STATUS:
        return None
    snapshot = freeze_published_snapshot(evaluation)
    if not snapshot:
        return None
    return deepcopy(snapshot)


# ── 抢救回执：把已确认的评分依据原样落账，后续改派覆盖不到 ────────

def basis_digest(basis: dict[str, Any]) -> str:
    """评分依据的稳定指纹，用于回执核对与幂等重放。"""
    canonical = json.dumps(basis, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_rescue_receipt(
    *, rescue_id: int, evaluation_id: int, artisan_id: int, craft_category_id: int,
    basis: dict[str, Any], arrangement_id: int | None = None,
) -> dict[str, Any]:
    """生成一张只读回执：抢救项目确认时凭它还原当时的评分依据。"""
    frozen = deepcopy(basis)
    return {
        "回执号": f"RESCUE-{rescue_id}-EV{evaluation_id}-V{frozen.get('归属版本')}",
        "抢救项目ID": rescue_id,
        "编排ID": arrangement_id,
        "评估ID": evaluation_id,
        "传承人ID": artisan_id,
        "门类ID": craft_category_id,
        "评分依据": frozen,
        "评分依据指纹": basis_digest(frozen),
    }
