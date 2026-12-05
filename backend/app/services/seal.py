"""封签放行领域服务：材料取样封样的交接与放行权限、双方受理凭证与全程留痕。

业务规则：
- 一张封签同一时刻只有一位合法保管人，仅保管人可行使放行（申请/签发）。
- 交接申请不撤销当前保管人权限；最终回执生效时保管权才移交。
- 转运交接须交出、接收两方申请都留有已受理凭证，且只能生效一次。
- 生效前已签发的放行保留原签发人与签发时的封签；未签发的原申请失效留痕。
- 交检签发结论回写收样清单（material.交检结论）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def _unit(actor: str) -> str:
    """操作人标识形如「单位-姓名」，单位用于判定班组归属。"""
    return actor.split("-", 1)[0].strip() if actor else ""


class SealService(BaseModuleService):
    MODULE = "seal"
    ENTITY = "封签"
    OPERATION_TERM = "签发交检"
    ACTION_HOLD = None
    LIST_FIELDS = ["封签编号", "取样编号", "芯样编号", "采集位置", "当前保管人", "前一手移交人"]
    REQUIRED_FIELDS = ["封签编号", "取样编号", "采集位置", "当前保管人"]
    STATUS_ORDER = ["在库", "交接中", "已放行", "已作废"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS = ["作废封签"]

    HANDOVER_ACTIONS = ("申请交接", "受理交接", "确认回执")
    RELEASE_ACTIONS = ("申请放行", "受理放行", "签发交检")

    # ---- 动作入口：先在封签事务内流转，再按需回写收样清单 ----
    def run_action(
        self, entry_id: int, action: str, payload: Any = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry, message, writeback = self._dispatch(entry_id, action, payload)
        if writeback:
            self._writeback_material(writeback)
        return entry, message

    def _dispatch(
        self, entry_id: int, action: str, payload: Any
    ) -> tuple[dict[str, Any] | None, str, dict[str, str] | None]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        actor = str(getattr(payload, "actor", None) or "").strip()
        target = str(getattr(payload, "target", None) or "").strip()
        remark = str(getattr(payload, "remark", None) or "").strip()
        handlers = {
            "申请交接": self._apply_handover,
            "受理交接": self._accept_handover,
            "确认回执": self._confirm_receipt,
            "申请放行": self._apply_release,
            "受理放行": self._accept_release,
            "签发交检": self._sign_release,
            "提交复核": self._submit_review,
            "作废封签": self._void_seal,
        }
        handler = handlers.get(action)
        if handler is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围", None
        if entry.get("status") == "已作废":
            return self._deny(entry, actor, action, "封签已作废，禁止再流转")
        if not actor:
            return self._deny(entry, actor, action, "缺少操作人，无法核验身份权限")
        return handler(entry, actor, target, remark)

    # ---- 交接：申请 → 双方受理 → 最终回执（唯一一次生效） ----
    def _apply_handover(self, entry, actor, target, remark):
        if entry.get("status") == "已放行":
            return self._deny(entry, actor, "申请交接", "封样已放行，交接通道关闭")
        if actor != entry.get("当前保管人"):
            return self._deny(entry, actor, "申请交接", "仅当前合法保管人可发起交接申请")
        if not target or "-" not in target:
            return self._deny(entry, actor, "申请交接", "缺少接收方（格式：单位-姓名）")
        if _unit(target) == _unit(actor):
            return self._deny(entry, actor, "申请交接", "接收方与保管人同班组，不构成转运交接")
        handover = entry.get("handover")
        if handover and handover.get("状态") in ("已申请", "已受理"):
            return self._deny(entry, actor, "申请交接", "存在进行中的交接，不得重复申请")
        entry["handover"] = {
            "状态": "已申请",
            "申请人": actor,
            "接收方": target,
            "申请时间": self._now(),
            "交出受理凭证": None,
            "接收受理凭证": None,
            "回执时间": None,
        }
        entry["status"] = "交接中"
        self._log(entry, actor, "申请交接", "成功", f"保管人向{target}发起转运交接申请")
        return entry, f"封签{entry['封签编号']}交接申请已登记，保管权仍属{actor}", None

    def _accept_handover(self, entry, actor, target, remark):
        handover = entry.get("handover")
        if not handover or handover.get("状态") not in ("已申请", "已受理"):
            return self._deny(entry, actor, "受理交接", "无待受理的交接申请")
        unit = _unit(actor)
        if unit == _unit(handover["申请人"]):
            key, label = "交出受理凭证", "交出方放行申请"
        elif unit == _unit(handover["接收方"]):
            key, label = "接收受理凭证", "接收方接收申请"
        else:
            return self._deny(entry, actor, "受理交接", "非交接双方人员，无受理权限")
        if handover.get(key):
            return self._deny(entry, actor, "受理交接", f"{label}已受理，不得重复受理")
        handover[key] = {
            "凭证号": f"SL-{entry['封签编号']}-{len(entry.get('history', [])) + 1:03d}",
            "受理人": actor,
            "时间": self._now(),
        }
        if handover.get("交出受理凭证") and handover.get("接收受理凭证"):
            handover["状态"] = "已受理"
            detail = "双方申请均已受理并留凭证，本次转运交接期间两方均具备实物复核资格"
        else:
            detail = f"{label}已受理，待另一方受理"
        self._log(entry, actor, "受理交接", "成功", detail)
        return entry, f"封签{entry['封签编号']}：{detail}", None

    def _confirm_receipt(self, entry, actor, target, remark):
        handover = entry.get("handover")
        if not handover:
            return self._deny(entry, actor, "确认回执", "无交接申请，回执无从发出")
        if handover.get("状态") == "已生效":
            return self._deny(entry, actor, "确认回执", "本次转运交接已办结，同一交接只能生效一次")
        if handover.get("状态") != "已受理":
            return self._deny(entry, actor, "确认回执", "双方申请未全部受理，不得发出最终回执")
        if _unit(actor) != _unit(handover["接收方"]):
            return self._deny(entry, actor, "确认回执", "最终回执须由接收方确认")
        previous = entry["当前保管人"]
        handover["状态"] = "已生效"
        handover["回执时间"] = self._now()
        entry["前一手移交人"] = previous
        entry["当前保管人"] = handover["接收方"]
        entry["status"] = "在库"
        release = entry.get("release")
        if release and release.get("状态") in ("已申请", "已受理"):
            release["状态"] = "已失效"
            release["失效原因"] = f"保管权已移交{handover['接收方']}，原放行申请未实际办理"
            self._log(entry, actor, "放行申请失效", "成功", release["失效原因"])
        self._log(
            entry, actor, "确认回执", "成功",
            f"接收方确认实物交接，保管权由{previous}移交{handover['接收方']}",
        )
        return entry, f"封签{entry['封签编号']}保管权已移交{handover['接收方']}", None

    # ---- 放行：申请 → 受理 → 签发（仅当前保管人） ----
    def _apply_release(self, entry, actor, target, remark):
        if entry.get("status") == "已放行":
            return self._deny(entry, actor, "申请放行", "封样已放行，不得重复申请")
        if actor != entry.get("当前保管人"):
            return self._deny(
                entry, actor, "申请放行",
                "仅当前合法保管人可行使放行权，实物不在手的单位不得单独放行",
            )
        release = entry.get("release")
        if release and release.get("状态") in ("已申请", "已受理"):
            return self._deny(entry, actor, "申请放行", "存在进行中的放行申请，不得重复申请")
        entry["release"] = {
            "状态": "已申请",
            "申请人": actor,
            "申请时间": self._now(),
            "受理凭证": None,
        }
        self._log(entry, actor, "申请放行", "成功", "保管人提交放行申请")
        return entry, f"封签{entry['封签编号']}放行申请已登记", None

    def _accept_release(self, entry, actor, target, remark):
        release = entry.get("release")
        if not release or release.get("状态") != "已申请":
            return self._deny(entry, actor, "受理放行", "无待受理的放行申请")
        if _unit(actor) != _unit(entry.get("当前保管人", "")):
            return self._deny(entry, actor, "受理放行", "跨班组提交未经受理通道，予以拒绝")
        release["受理凭证"] = {
            "凭证号": f"FX-{entry['封签编号']}-{len(entry.get('history', [])) + 1:03d}",
            "受理人": actor,
            "时间": self._now(),
        }
        release["状态"] = "已受理"
        self._log(entry, actor, "受理放行", "成功", "放行申请已受理并留凭证")
        return entry, f"封签{entry['封签编号']}放行申请已受理", None

    def _sign_release(self, entry, actor, target, remark):
        if entry.get("status") == "已放行":
            return self._deny(entry, actor, "签发交检", "封样已完成签发，不得重复签发")
        if actor != entry.get("当前保管人"):
            return self._deny(entry, actor, "签发交检", "仅当前合法保管人可签发交检")
        release = entry.get("release")
        if not release or release.get("状态") != "已受理":
            return self._deny(entry, actor, "签发交检", "放行申请未经受理，不得签发")
        now = self._now()
        entry["release_record"] = {
            "签发人": actor,
            "签发单位": _unit(actor),
            "封签编号": entry["封签编号"],
            "签发地点": entry["采集位置"],
            "签发时间": now,
            "结论": remark or "交检合格，准予放行",
        }
        release["状态"] = "已签发"
        entry["status"] = "已放行"
        entry["pending"] = False
        handover = entry.get("handover")
        if handover and handover.get("状态") in ("已申请", "已受理"):
            handover["状态"] = "已终止"
            handover["终止原因"] = "封样已在交接生效前签发放行"
            self._log(entry, actor, "交接终止", "成功", handover["终止原因"])
        self._log(
            entry, actor, "签发交检", "成功",
            f"{actor}于{entry['采集位置']}签发，封签{entry['封签编号']}",
        )
        writeback = {
            "取样编号": entry["取样编号"],
            "结论": (
                f"芯样{entry.get('芯样编号', '')}交检已签发："
                f"{actor}于{now}签发，封签{entry['封签编号']}"
            ),
        }
        return entry, f"封签{entry['封签编号']}交检已签发，结论回写收样清单", writeback

    # ---- 复核材料与作废 ----
    def _submit_review(self, entry, actor, target, remark):
        unit = _unit(actor)
        parties = {_unit(entry.get("当前保管人", ""))}
        handover = entry.get("handover")
        if handover and handover.get("状态") in ("已申请", "已受理"):
            parties.add(_unit(handover["申请人"]))
            parties.add(_unit(handover["接收方"]))
        if unit not in parties:
            return self._deny(entry, actor, "提交复核", "非交接当事方，无实物复核资格")
        reviews = entry.setdefault("reviews", [])
        reviews.append({
            "提交人": actor,
            "材料": remark or "实物复核材料",
            "时间": self._now(),
            "状态": "待办",
        })
        self._log(entry, actor, "提交复核", "成功", "复核材料已送入待办")
        return entry, f"封签{entry['封签编号']}复核材料已送入待办", None

    def _void_seal(self, entry, actor, target, remark):
        if entry.get("status") == "已放行":
            return self._deny(entry, actor, "作废封签", "封样已放行，历史记录不得作废")
        entry["status"] = "已作废"
        entry["pending"] = False
        entry["abnormal"] = True
        self._log(entry, actor, "作废封签", "成功", remark or "封签作废")
        return entry, f"封签{entry['封签编号']}已作废", None

    # ---- 回写收样清单与登记初始化 ----
    def _writeback_material(self, writeback: dict[str, str]) -> None:
        with store.edit("material"):
            for row in store.rows("material"):
                if row.get("取样编号") == writeback["取样编号"]:
                    row["交检结论"] = writeback["结论"]

    def after_create(self, entry):
        if not entry.get("前一手移交人"):
            entry["前一手移交人"] = ""
        entry["handover"] = None
        entry["release"] = None
        entry["release_record"] = None
        entry["reviews"] = []
        entry["history"] = []
        self._log(entry, str(entry.get("当前保管人") or ""), "登记封签", "成功", "封签登记入库")

    # ---- 留痕工具 ----
    def _now(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")

    def _log(self, entry, actor: str, action: str, result: str, detail: str) -> None:
        history = entry.setdefault("history", [])
        history.append({
            "seq": len(history) + 1,
            "时间": self._now(),
            "操作人": actor or "未署名",
            "动作": action,
            "结果": result,
            "详情": detail,
        })

    def _deny(self, entry, actor: str, action: str, reason: str):
        self._log(entry, actor, action, "拒绝", reason)
        return None, f"{action}被拒绝：{reason}", None
