"""材料取样领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class MaterialService(BaseModuleService):
    MODULE = "material"
    ENTITY = "材料取样"
    OPERATION_TERM = "取样确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["取样编号", "材料类型", "取样日期", "试验室编号", "交检结论", "负责人", "附注"]
    REQUIRED_FIELDS = ["取样编号", "材料类型", "取样日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"取样确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
