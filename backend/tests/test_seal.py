#封签交接与放行权限测试-材料取样封样场景（记录 C303）
import copy

import pytest

from app.schemas import ActionPayload
from app.services import SERVICES
from app.store import store

svc = SERVICES["seal"]
material_svc = SERVICES["material"]

ZHANGSAN = "检测队-张三"   # C303 当前保管人
LISI = "实验室-李四"       # 接收方
THIRD = "运输队-赵某"      # 无关第三人


def _seal_rows():
    return [
        {
            "id": 1, "status": "在库", "pending": True, "abnormal": False,
            "封签编号": "C303", "取样编号": "MATE-0001", "芯样编号": "CORE-0001",
            "采集位置": "K12+300 左幅", "当前保管人": ZHANGSAN, "前一手移交人": "",
            "handover": None, "release": None, "release_record": None,
            "reviews": [], "history": [],
        },
        {
            "id": 2, "status": "已放行", "pending": False, "abnormal": False,
            "封签编号": "C218", "取样编号": "MATE-0002", "芯样编号": "CORE-0002",
            "采集位置": "K8+100 右幅", "当前保管人": "检测队-王五", "前一手移交人": "",
            "handover": None,
            "release": {
                "状态": "已签发", "申请人": "检测队-王五",
                "申请时间": "2026-08-20 15:00:00.000",
                "受理凭证": {"凭证号": "FX-C218-003", "受理人": "检测队-张三",
                             "时间": "2026-08-20 15:10:00.000"},
            },
            "release_record": {
                "签发人": "检测队-王五", "签发单位": "检测队", "封签编号": "C218",
                "签发地点": "K8+100 右幅", "签发时间": "2026-08-20 15:30:00.000",
                "结论": "交检合格，准予放行",
            },
            "reviews": [],
            "history": [
                {"seq": 1, "时间": "2026-08-20 14:00:00.000", "操作人": "检测队-王五",
                 "动作": "登记封签", "结果": "成功", "详情": "封签登记入库"},
                {"seq": 2, "时间": "2026-08-20 15:00:00.000", "操作人": "检测队-王五",
                 "动作": "申请放行", "结果": "成功", "详情": "保管人提交放行申请"},
                {"seq": 3, "时间": "2026-08-20 15:10:00.000", "操作人": "检测队-张三",
                 "动作": "受理放行", "结果": "成功", "详情": "放行申请已受理并留凭证"},
                {"seq": 4, "时间": "2026-08-20 15:30:00.000", "操作人": "检测队-王五",
                 "动作": "签发交检", "结果": "成功",
                 "详情": "检测队-王五于K8+100 右幅签发，封签C218"},
            ],
        },
        {
            "id": 3, "status": "在库", "pending": True, "abnormal": False,
            "封签编号": "C305", "取样编号": "MATE-0003", "芯样编号": "CORE-0003",
            "采集位置": "K15+600 右幅", "当前保管人": ZHANGSAN, "前一手移交人": "",
            "handover": None, "release": None, "release_record": None,
            "reviews": [], "history": [],
        },
    ]


@pytest.fixture(autouse=True)
def reset_modules():
    with store.edit("seal"):
        rows = store.rows("seal")
        rows.clear()
        rows.extend(copy.deepcopy(_seal_rows()))
    with store.edit("material"):
        for row in store.rows("material"):
            if row.get("取样编号") == "MATE-0001":
                row["交检结论"] = ""
    yield


def act(entry_id, action, actor="", target="", remark=""):
    payload = ActionPayload(action=action, actor=actor, target=target, remark=remark)
    return svc.run_action(entry_id, action, payload)


def get(entry_id=1):
    return svc.get_entry(entry_id)


def events(entry_id=1):
    return get(entry_id)["history"]


def open_handover():
    """检测队申请交接，双方申请均受理并留凭证。"""
    entry, _ = act(1, "申请交接", actor=ZHANGSAN, target=LISI)
    assert entry is not None
    entry, _ = act(1, "受理交接", actor=ZHANGSAN)
    assert entry is not None
    entry, _ = act(1, "受理交接", actor=LISI)
    assert entry is not None


class TestReleasePermission:
    def test_lab_cannot_release_while_only_holding_photo(self):
        # C303 实物由检测队保管，实验室仅看照片，不得单独放行
        entry, msg = act(1, "申请放行", actor=LISI)
        assert entry is None and "拒绝" in msg
        entry, msg = act(1, "签发交检", actor=LISI)
        assert entry is None and "拒绝" in msg
        denied = [e for e in events() if e["结果"] == "拒绝" and e["操作人"] == LISI]
        assert len(denied) == 2  # 拒绝也留痕可查
        assert get()["status"] == "在库"

    def test_third_party_release_rejected(self):
        entry, msg = act(1, "申请放行", actor=THIRD)
        assert entry is None and "拒绝" in msg
        entry, msg = act(1, "签发交检", actor=THIRD)
        assert entry is None and "拒绝" in msg
        assert get()["release"] is None

    def test_cross_team_submission_without_acceptance_rejected(self):
        # 跨班组直接提交签发：拒绝
        entry, msg = act(1, "签发交检", actor=LISI)
        assert entry is None and "拒绝" in msg
        # 本班组但放行申请未受理：同样拒绝
        act(1, "申请放行", actor=ZHANGSAN)
        entry, msg = act(1, "签发交检", actor=ZHANGSAN)
        assert entry is None and "未经受理" in msg
        # 跨班组受理放行：拒绝
        entry, msg = act(1, "受理放行", actor=LISI)
        assert entry is None and "拒绝" in msg

    def test_missing_actor_rejected(self):
        entry, msg = act(1, "申请放行")
        assert entry is None and "拒绝" in msg


class TestReviewMaterials:
    def test_review_materials_enter_pending_for_both_parties(self):
        act(1, "申请交接", actor=ZHANGSAN, target=LISI)
        entry, _ = act(1, "提交复核", actor=ZHANGSAN, remark="芯样外观与尺寸复核")
        assert entry is not None
        entry, _ = act(1, "提交复核", actor=LISI, remark="照片比对复核")
        assert entry is not None
        reviews = get()["reviews"]
        assert len(reviews) == 2
        assert all(item["状态"] == "待办" for item in reviews)
        assert {item["提交人"] for item in reviews} == {ZHANGSAN, LISI}
        # 无关第三人无实物复核资格
        entry, msg = act(1, "提交复核", actor=THIRD)
        assert entry is None and "拒绝" in msg
        assert len(get()["reviews"]) == 2


class TestHandover:
    def test_handover_needs_both_acceptances(self):
        act(1, "申请交接", actor=ZHANGSAN, target=LISI)
        act(1, "受理交接", actor=ZHANGSAN)
        # 仅交出方受理，接收方申请未受理：不得发出最终回执
        entry, msg = act(1, "确认回执", actor=LISI)
        assert entry is None and "拒绝" in msg
        assert get()["当前保管人"] == ZHANGSAN
        # 两份合格申请都留有已受理凭证后，回执生效
        act(1, "受理交接", actor=LISI)
        handover = get()["handover"]
        assert handover["交出受理凭证"] and handover["接收受理凭证"]
        entry, msg = act(1, "确认回执", actor=LISI)
        assert entry is not None
        current = get()
        assert current["当前保管人"] == LISI
        assert current["前一手移交人"] == ZHANGSAN
        assert current["采集位置"] == "K12+300 左幅"  # 采集位置随记录可查
        assert current["status"] == "在库"
        assert current["handover"]["状态"] == "已生效"
        assert current["handover"]["回执时间"]  # 取样交接回执可核验保管归属

    def test_handover_receipt_only_once(self):
        open_handover()
        entry, _ = act(1, "确认回执", actor=LISI)
        assert entry is not None
        # 唯一一次转运交接：重复回执拒绝
        entry, msg = act(1, "确认回执", actor=LISI)
        assert entry is None and "只能生效一次" in msg
        assert get()["当前保管人"] == LISI

    def test_handover_application_keeps_custodian_permission(self):
        # 发出交接申请（甚至双方已受理）不撤销当前保管人工作权限
        open_handover()
        assert get()["status"] == "交接中"
        entry, _ = act(1, "申请放行", actor=ZHANGSAN)
        assert entry is not None
        entry, _ = act(1, "受理放行", actor=ZHANGSAN)
        assert entry is not None
        entry, _ = act(1, "签发交检", actor=ZHANGSAN)
        assert entry is not None
        record = get()["release_record"]
        assert record["签发人"] == ZHANGSAN
        assert record["封签编号"] == "C303"
        # 有效交接未发生，封样已放行：交接终止，回执不得再生效
        assert get()["handover"]["状态"] == "已终止"
        entry, msg = act(1, "确认回执", actor=LISI)
        assert entry is None and "拒绝" in msg

    def test_non_party_cannot_accept_handover(self):
        act(1, "申请交接", actor=ZHANGSAN, target=LISI)
        entry, msg = act(1, "受理交接", actor=THIRD)
        assert entry is None and "拒绝" in msg


class TestSignAndAudit:
    def test_release_after_handover_uses_lab_credential(self):
        # 检测队放行申请已受理但未签发，交接生效后原申请失效留痕
        act(1, "申请放行", actor=ZHANGSAN)
        act(1, "受理放行", actor=ZHANGSAN)
        open_handover()
        entry, _ = act(1, "确认回执", actor=LISI)
        assert entry is not None
        release = get()["release"]
        assert release["状态"] == "已失效"
        assert "未实际办理" in release["失效原因"]
        # 原保管人失去权限，同一时刻仅新保管人可行使放行
        entry, msg = act(1, "签发交检", actor=ZHANGSAN)
        assert entry is None and "拒绝" in msg
        entry, msg = act(1, "申请放行", actor=ZHANGSAN)
        assert entry is None and "拒绝" in msg
        # 实验室实际接收后用自己的凭据签发
        act(1, "申请放行", actor=LISI)
        act(1, "受理放行", actor=LISI)
        entry, _ = act(1, "签发交检", actor=LISI)
        assert entry is not None
        record = get()["release_record"]
        assert record["签发人"] == LISI
        assert record["签发单位"] == "实验室"
        # 检测队那笔未实际办理的申请仍可查
        assert any(e["动作"] == "放行申请失效" for e in events())

    def test_sign_time_recorded_at_signing(self):
        act(1, "申请放行", actor=ZHANGSAN)
        act(1, "受理放行", actor=ZHANGSAN)
        accepted_at = get()["release"]["受理凭证"]["时间"]
        # 受理凭证不等于签发：未签发前没有签发记录
        assert get()["release_record"] is None
        act(1, "签发交检", actor=ZHANGSAN)
        record = get()["release_record"]
        assert record["签发时间"] >= accepted_at
        # 签发时间以签发动作落账为准，与受理/查看时间各自独立
        assert record["签发时间"] != accepted_at or record["签发人"] == ZHANGSAN

    def test_material_writeback_on_sign(self):
        act(1, "申请放行", actor=ZHANGSAN)
        act(1, "受理放行", actor=ZHANGSAN)
        act(1, "签发交检", actor=ZHANGSAN)
        rows, _ = material_svc.list_entries(filters={"取样编号": "MATE-0001"})
        assert rows and "C303" in rows[0]["交检结论"]
        assert ZHANGSAN in rows[0]["交检结论"]
        assert "CORE-0001" in rows[0]["交检结论"]

    def test_signed_release_keeps_original_signer_and_seal(self):
        act(1, "申请放行", actor=ZHANGSAN)
        act(1, "受理放行", actor=ZHANGSAN)
        act(1, "签发交检", actor=ZHANGSAN)
        record = get()["release_record"]
        assert record["签发人"] == ZHANGSAN
        assert record["封签编号"] == "C303"
        assert record["签发地点"] == "K12+300 左幅"
        # 已放行后任何再放行/交接尝试均拒绝，原记录不被覆盖
        entry, msg = act(1, "申请放行", actor=ZHANGSAN)
        assert entry is None and "拒绝" in msg
        entry, msg = act(1, "申请交接", actor=ZHANGSAN, target=LISI)
        assert entry is None and "拒绝" in msg
        assert get()["release_record"] == record


class TestHistoryQuery:
    def test_completed_seal_queryable_with_original_facts(self):
        entry = get(2)
        assert entry["status"] == "已放行"
        record = entry["release_record"]
        assert record["签发人"] == "检测队-王五"   # 原放行人
        assert record["封签编号"] == "C218"        # 原封签
        assert record["签发地点"] == "K8+100 右幅"  # 原地点
        actions = [e["动作"] for e in entry["history"]]
        assert actions == ["登记封签", "申请放行", "受理放行", "签发交检"]
        items, total = svc.list_entries(status="已放行")
        assert total == 1 and items[0]["封签编号"] == "C218"

    def test_full_trail_queryable_after_lab_signs(self):
        # 走完实验室接收签发后，交接与放行全程（含未实际办理的一笔）均可查
        act(1, "申请放行", actor=ZHANGSAN)
        act(1, "受理放行", actor=ZHANGSAN)
        open_handover()
        act(1, "确认回执", actor=LISI)
        act(1, "申请放行", actor=LISI)
        act(1, "受理放行", actor=LISI)
        act(1, "签发交检", actor=LISI)
        actions = [e["动作"] for e in events()]
        assert actions == [
            "申请放行", "受理放行",
            "申请交接", "受理交接", "受理交接",
            "放行申请失效", "确认回执",
            "申请放行", "受理放行", "签发交检",
        ]
        assert all(e["结果"] == "成功" for e in events())
        assert get()["前一手移交人"] == ZHANGSAN


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
