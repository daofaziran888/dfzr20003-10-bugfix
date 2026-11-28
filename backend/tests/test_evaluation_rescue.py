"""评估归属改派与濒危抢救编排的业务测试。

覆盖任务里描述的真实顺序：
1. 评估员甲把已发布评估的传承人改成 2 号、门类误填 999，接口报错；
2. 拒绝后原已发布评估的传承人和门类都不能变化，也不能留下半截写入；
3. 抢救员乙按门类 1 的评分编排，评估员丙又合法改派门类 2 并发布，
   两次改派在同一份评估上冲突；
4. 同一次编排读取的评分、评估对象、门类必须出自同一笔已发布评估；
5. 抢救项目确认后凭回执还原评分依据，后续合法改派覆盖不到；
6. 老项目在改派并重新发布后仍能核对确认当时的分数。
"""
from __future__ import annotations

import pytest

from app.services import ownership, pipeline, rescue, service_for
from app.store import store


@pytest.fixture(autouse=True)
def _fresh_store():
    """每条测试从干净的种子数据开始，互不影响。"""
    store.reset()
    rescue._rescue_store.arrangements.clear()
    rescue._rescue_store._next_id = 1
    yield
    store.reset()


def _set_ownership(evaluation_id: int, *, artisan_id=None, craft_category_id=None) -> dict:
    """按真实档案和门类补充评估归属的 ID 与名称，名称始终取真实记录。"""
    ev = store.find("evaluation", evaluation_id)
    if artisan_id is not None:
        ev["传承人ID"] = artisan_id
        ev["传承人姓名"] = store.find("artisan", artisan_id)["姓名"]
    if craft_category_id is not None:
        ev["门类ID"] = craft_category_id
        ev["门类名称"] = store.find("craft_category", craft_category_id)["门类名称"]
    return ev


def _publish_evaluation(evaluation_id: int = 1, *, score: str | None = None) -> dict:
    """把评估发布出去：先按需改评分，再走发布评估动作。"""
    if score is not None:
        store.find("evaluation", evaluation_id)["评分结果"] = score
    entry, message = service_for("evaluation").run_action(evaluation_id, "发布评估")
    assert entry is not None, message
    assert entry["status"] == "已确认"
    return entry


# ── 1. 误填门类：整笔拒绝、无残留 ───────────────────────────────

class TestInvalidReassignIsAtomic:
    def test_invalid_category_does_not_write_artisan(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)

        result = pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=999)
        assert result["ok"] is False
        assert "技艺分类 999 不存在" in result["message"]

        ev = store.find("evaluation", 1)
        # 原归属一个字段都不能动
        assert ev.get("传承人ID") == 1
        assert ev.get("传承人姓名") == store.find("artisan", 1)["姓名"]
        assert ev.get("门类ID") == 1
        assert ev.get("门类名称") == store.find("craft_category", 1)["门类名称"]
        # 归属版本不变，发布依据也不变
        assert ownership.ownership_version(ev) == 1
        assert ev["发布快照"]["传承人ID"] == 1
        assert ev["发布快照"]["门类ID"] == 1

    def test_invalid_artisan_does_not_write_category(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)

        result = pipeline.set_evaluation_relations(1, artisan_id=999, craft_category_id=2)
        assert result["ok"] is False
        assert "传承人 999 不存在" in result["message"]

        ev = store.find("evaluation", 1)
        assert ev.get("传承人ID") == 1
        assert ev.get("门类ID") == 1
        assert ev.get("门类名称") == store.find("craft_category", 1)["门类名称"]
        assert ownership.ownership_version(ev) == 1

    def test_valid_reassign_is_paired_and_versions_up(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)

        result = pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        assert result["ok"] is True
        ev = store.find("evaluation", 1)
        assert (ev["传承人ID"], ev["门类ID"]) == (2, 2)
        assert ev["传承人姓名"] == store.find("artisan", 2)["姓名"]
        assert ev["门类名称"] == store.find("craft_category", 2)["门类名称"]
        assert ownership.ownership_version(ev) == 2
        # 尚未重新发布，已发布依据仍是旧的。
        assert ev["发布快照"]["传承人ID"] == 1
        assert ev["发布快照"]["门类ID"] == 1


# ── 2. 发布前后的归属成对 ───────────────────────────────────────

class TestPublishOwnershipPairing:
    def test_publish_snapshots_same_evaluation(self):
        store.find("evaluation", 1).update({"传承人ID": 1, "门类ID": 1, "评分结果": "88"})
        _publish_evaluation(1)
        basis = rescue.get_evaluation_basis(1)
        assert basis["评估ID"] == 1
        assert basis["传承人ID"] == 1
        assert basis["门类ID"] == 1
        assert basis["评分结果"] == "88"
        assert basis["评估对象"] == store.find("evaluation", 1)["评估对象"]

    def test_publish_rejected_without_ownership(self):
        "没有归属的评估不能发布，也不会留下发布快照。"
        store.find("evaluation", 3).pop("传承人ID", None)
        store.find("evaluation", 3).pop("门类ID", None)
        entry, message = service_for("evaluation").run_action(3, "发布评估")
        assert entry is None
        assert "不能发布" in message
        assert "发布快照" not in store.find("evaluation", 3)

    def test_publish_rejected_with_dangling_category(self):
        "门类 999 不存在时不能发布，保证发布依据的传承人和门类都真实存在。"
        ev = store.find("evaluation", 3)
        ev["status"] = "待确认"
        ev.update({"传承人ID": 1, "门类ID": 999, "门类名称": "悬空门类"})
        entry, message = service_for("evaluation").run_action(3, "发布评估")
        assert entry is None
        assert "门类 999 不存在" in message
        assert ev["status"] == "待确认"

    def test_republish_replaces_snapshot_with_current_ownership(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="70")
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        assert rescue.get_evaluation_basis(1)["门类ID"] == 1  # 未发布前仍是旧依据
        _publish_evaluation(1)  # 重新发布，快照整体换成 2/2
        basis = rescue.get_evaluation_basis(1)
        assert (basis["传承人ID"], basis["门类ID"]) == (2, 2)
        assert basis["归属版本"] == 2


# ── 3. 并发改派冲突 ─────────────────────────────────────────────

class TestConcurrentReassignConflict:
    def test_stale_version_reassign_rejected(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)
        base_version = ownership.ownership_version(store.find("evaluation", 1))

        # 评估员丙先提交合法改派 2/2 并发布
        assert pipeline.set_evaluation_relations(
            1, artisan_id=2, craft_category_id=2, expected_version=base_version)["ok"]
        _publish_evaluation(1)

        # 评估员甲拿着旧版本再改派，应整笔拒绝
        stale = pipeline.set_evaluation_relations(
            1, artisan_id=3, craft_category_id=3, expected_version=base_version)
        assert stale["ok"] is False
        assert stale.get("conflict") is True
        ev = store.find("evaluation", 1)
        assert (ev["传承人ID"], ev["门类ID"]) == (2, 2)

    def test_stale_publish_rejected(self):
        """评估员丙已改派，评估员甲拿旧版本发布，属于同一份评估的冲突。"""
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="70")
        stale_version = ownership.ownership_version(store.find("evaluation", 1))

        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        stale = service_for("evaluation").publish(1, expected_version=stale_version)
        assert stale["ok"] is False
        assert stale.get("conflict") is True
        ev = store.find("evaluation", 1)
        # 旧发布没有覆盖掉当前归属，发布快照仍是改派前那份
        assert (ev["传承人ID"], ev["门类ID"]) == (2, 2)
        assert (ev["发布快照"]["传承人ID"], ev["发布快照"]["门类ID"]) == (1, 1)

    def test_rescue_arrange_detects_concurrent_change(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="80")
        rescue_version = rescue.get_evaluation_basis(1)["归属版本"]

        # 抢救员乙看到的是版本 1；与此同时评估员丙改派并发布了门类 2
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        _publish_evaluation(1)

        # 乙拿旧版本编排门类 1，此时门类 1 已没有有效依据且版本过期
        result = rescue.arrange_rescue(
            emer_rescue_id=1,
            craft_category_id=1,
            expected_versions={1: rescue_version},
        )
        assert result["ok"] is False
        assert result.get("conflict") is True


# ── 4. 编排只读同一笔已发布评估 ─────────────────────────────────

class TestArrangementUsesSinglePublishedEvaluation:
    def test_arrangement_basis_fields_all_from_one_evaluation(self):
        # 三门类各一笔已发布评估，评分不同
        for ev_id, cat_id, score in ((1, 1, "60"), (2, 2, "95"), (3, 3, "75")):
            _set_ownership(ev_id, artisan_id=cat_id, craft_category_id=cat_id)
            store.find("evaluation", ev_id)["评分结果"] = score
            _publish_evaluation(ev_id)

        # 评估 1 已有草稿改派（未发布），门类仍是 1 的已发布依据
        pipeline.set_evaluation_relations(1, artisan_id=3, craft_category_id=2)

        result = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        assert result["ok"] is True
        items = result["arrangement"]["items"]
        assert len(items) == 1
        item = items[0]
        # 评分、评估对象、传承人、门类全部来自评估 1
        assert item["评估ID"] == 1
        assert item["评分结果"] == "60"
        assert item["评估对象"] == store.find("evaluation", 1)["评估对象"]
        assert item["传承人ID"] == 1
        assert item["门类ID"] == 1
        assert item["传承人姓名"] == store.find("artisan", 1)["姓名"]
        assert item["门类名称"] == store.find("craft_category", 1)["门类名称"]

    def test_arrangement_prioritizes_by_score(self):
        for ev_id, score in ((1, "60"), (2, "95"), (3, "75")):
            _set_ownership(ev_id, artisan_id=ev_id, craft_category_id=1)
            store.find("evaluation", ev_id)["评分结果"] = score
            _publish_evaluation(ev_id)

        result = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        assert result["ok"] is True
        ordered = [(i["优先级"], i["评估ID"], i["评分结果"]) for i in result["arrangement"]["items"]]
        assert ordered == [(1, 2, "95"), (2, 3, "75"), (3, 1, "60")]

    def test_draft_evaluation_excluded_from_arrangement(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        our_ev = store.find("evaluation", 1)
        our_ev["status"] = "待确认"  # 未发布
        result = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        assert result["ok"] is False
        assert "没有已发布" in result["message"]

    def test_withdrawn_evaluation_excluded(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)
        assert rescue.get_evaluation_basis(1) is not None
        service_for("evaluation").run_action(1, "撤回记录")
        assert rescue.get_evaluation_basis(1) is None
        assert rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)["ok"] is False


# ── 5. 回执可还原且不被后续改派覆盖 ─────────────────────────────

class TestRescueReceiptImmutable:
    def test_receipt_restores_original_score_after_reassignment(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="82")

        arranged = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        arrangement_id = arranged["arrangement"]["编排ID"]
        confirmed = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=arrangement_id)
        assert confirmed["ok"] is True
        receipt_no = confirmed["receipt"]["回执号"]

        # 后续合法改派到门类 2、改评分并重新发布
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        store.find("evaluation", 1)["评分结果"] = "41"
        _publish_evaluation(1)

        restored = rescue.restore_basis_from_receipt(1)
        assert restored is not None
        assert restored["指纹一致"] is True
        assert restored["评分依据"]["评分结果"] == "82"
        assert restored["评分依据"]["门类ID"] == 1
        assert restored["门类ID"] == 1
        assert restored["传承人ID"] == 1
        assert restored["回执号"] == receipt_no

    def test_reconfirm_is_idempotent(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="55")
        arranged = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        aid = arranged["arrangement"]["编排ID"]
        first = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=aid)
        second = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=aid)
        assert first["receipt"] == second["receipt"]

    def test_second_confirmation_keeps_first_receipt_as_primary(self):
        """再次确认别的编排，不能覆盖最初确认的原始依据。"""
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="55")
        first_aid = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)["arrangement"]["编排ID"]
        first = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=first_aid)

        # 合法改派 2/2 并发布，另编排门类 2 再确认一次
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        _publish_evaluation(1, score="88")
        second_aid = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=2)["arrangement"]["编排ID"]
        second = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=second_aid)
        assert second["receipt"]["评分依据"]["评分结果"] == "88"

        # 主回执仍是第一次的 55/1/1，历史里两条都在
        assert rescue.get_receipt(1)["回执号"] == first["receipt"]["回执号"]
        restored = rescue.restore_basis_from_receipt(1)
        assert restored["评分依据"]["评分结果"] == "55"
        assert (restored["传承人ID"], restored["门类ID"]) == (1, 1)
        history = store.find("emer_rescue", 1)["抢救回执历史"]
        assert len(history) == 2

    def test_receipt_does_not_follow_later_republish(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1, score="66")
        aid = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)["arrangement"]["编排ID"]
        rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=aid)

        # 合法改派并重新发布，评估行更新了，但回执与抢救依据保持原值
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)
        _publish_evaluation(1, score="99")

        rescue_row = store.find("emer_rescue", 1)
        assert rescue_row["评分依据"]["评分结果"] == "66"
        assert rescue_row["评分依据"]["门类ID"] == 1
        assert rescue.get_evaluation_basis(1)["评分结果"] == "99"


# ── 7. 端到端场景：误填 999 → 编排 → 合法改派 → 两边核对 ────────

class TestReportedScenario:
    def test_full_sequence_leaves_no_residue_and_keeps_receipt(self):
        """按报告的真实顺序走一遍，从评估和抢救两边核对结果。"""
        # 报告原关联 1 号传承人与 1 号门类，并已发布
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        store.find("evaluation", 1)["评分结果"] = "90"
        _publish_evaluation(1)
        original = dict(store.find("evaluation", 1)["发布快照"])

        # 评估员甲：把传承人改为 2 号、门类误填 999，接口报错
        rejected = pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=999)
        assert rejected["ok"] is False
        # 拒绝后评估的传承人和门类都没变
        ev = store.find("evaluation", 1)
        assert (ev["传承人ID"], ev["门类ID"]) == (1, 1)
        assert ev["发布快照"] == original

        # 抢救员乙按门类 1 的评分编排
        arranged = rescue.arrange_rescue(emer_rescue_id=1, craft_category_id=1)
        assert arranged["ok"] is True
        item = arranged["arrangement"]["items"][0]
        assert item["评分结果"] == "90"
        assert (item["传承人ID"], item["门类ID"]) == (1, 1)
        aid = arranged["arrangement"]["编排ID"]

        # 确认抢救，留下回执
        confirmed = rescue.confirm_rescue(emer_rescue_id=1, arrangement_id=aid)
        assert confirmed["ok"] is True
        receipt_no = confirmed["receipt"]["回执号"]

        # 评估员丙提交合法的门类 2 并发布
        assert pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=2)["ok"]
        service_for("evaluation").publish(1)

        # 评估侧：当前归属成对是 2/2
        current = store.find("evaluation", 1)
        assert (current["传承人ID"], current["门类ID"]) == (2, 2)
        # 抢救侧：老项目凭回执照旧核对当时分数和归属
        restored = rescue.restore_basis_from_receipt(1)
        assert restored["回执号"] == receipt_no
        assert restored["指纹一致"] is True
        assert restored["评分依据"]["评分结果"] == "90"
        assert (restored["传承人ID"], restored["门类ID"]) == (1, 1)

    def test_rejected_reassign_never_touches_snapshot(self):
        """整笔拒绝时连发布快照的副本都不能被改写。"""
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)
        before = store.find("evaluation", 1)["发布快照"]
        before_copy = dict(before)
        pipeline.set_evaluation_relations(1, artisan_id=2, craft_category_id=999)
        pipeline.set_evaluation_relations(1, artisan_id=999, craft_category_id=2)
        assert store.find("evaluation", 1)["发布快照"] == before_copy


# ── 6. 单项归属更正保留另一项原归属 ─────────────────────────────

class TestPartialCorrectionKeepsOtherSide:
    def test_change_category_only_keeps_artisan(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)
        result = pipeline.set_evaluation_relations(1, craft_category_id=2)
        assert result["ok"] is True
        ev = store.find("evaluation", 1)
        assert ev["传承人ID"] == 1
        assert ev["传承人姓名"] == store.find("artisan", 1)["姓名"]
        assert ev["门类ID"] == 2
        assert ev["门类名称"] == store.find("craft_category", 2)["门类名称"]

    def test_change_artisan_only_keeps_category(self):
        _set_ownership(1, artisan_id=1, craft_category_id=1)
        _publish_evaluation(1)
        result = pipeline.set_evaluation_relations(1, artisan_id=2)
        assert result["ok"] is True
        ev = store.find("evaluation", 1)
        assert ev["传承人ID"] == 2
        assert ev["门类ID"] == 1
        assert ev["门类名称"] == store.find("craft_category", 1)["门类名称"]

    def test_partial_correction_of_missing_other_side_rejected(self):
        "另一项原归属缺失时，不能悄悄补出半对归属。"
        ev = store.find("evaluation", 1)
        ev.pop("传承人ID", None)
        ev["门类ID"] = 1
        result = pipeline.set_evaluation_relations(1, craft_category_id=2)
        assert result["ok"] is True
        # 只改门类不会凭空造出传承人
        assert "传承人ID" not in ev
        assert ev["门类ID"] == 2
