from __future__ import annotations

from atlas_base import AppError
from atlas_servicekit import ErrorCatalog
from atlas_ucclient import FORWARDED_CODES

__all__ = [
    "CATALOG",
    "Conflict",
    "Forbidden",
    "Invalid",
    "NotFound",
    "TFError",
    "Unauthorized",
    "Upstream",
]


class TFError(AppError):
    pass


class Invalid(TFError):
    status_code = 422


class Unauthorized(TFError):
    status_code = 401


class Forbidden(TFError):
    status_code = 403


class NotFound(TFError):
    status_code = 404


class Conflict(TFError):
    status_code = 409


class Upstream(TFError):
    status_code = 502


CATALOG = ErrorCatalog(
    {
        **FORWARDED_CODES,
        "AGENT_BUSY": (409, "数字员工正在运行，请等它结束或先停止"),
        "AGENT_EXISTS": (409, "这个数字员工已经在团队里"),
        "AGENT_NOT_FOUND": (404, "团队里没有这个数字员工"),
        "AGENT_OWNER_REQUIRED": (422, "只有数字员工的 Owner 能把它接入团队"),
        "AGENT_UNAVAILABLE": (422, "数字员工不存在、没有启用，或现在不能用"),
        "ALREADY_IN_REVIEW": (409, "节点已经在评审中"),
        "ALREADY_TAKEN_OVER": (409, "节点已经被接管了"),
        "ALREADY_VOTED": (409, "你已经表过态了"),
        "ASSIGNEES_UNCLEAR": (422, "有的人或数字员工对不上；message 里逐个写明"),
        "ATLAS_CONFLICT": (409, "Agent 平台说现在不能这样做"),
        "ATLAS_ERROR": (502, "Agent 平台出错了"),
        "ATLAS_FORBIDDEN": (403, "Agent 平台说没有权限"),
        "ATLAS_INVALID": (422, "Agent 平台说参数不对"),
        "ATLAS_NOT_FOUND": (404, "Agent 平台上没有这个对象"),
        "ATLAS_UNAVAILABLE": (502, "Agent 平台暂不可用，请稍后重试"),
        "BINDING_NOT_FOUND": (404, "项目没有绑定这个模板"),
        "DRAFT_CONFLICT": (409, "草稿已被别人改过，请刷新后再改"),
        "DRAFT_NOT_FOUND": (404, "模板草稿不存在"),
        "EMPTY_MESSAGE": (422, "消息不能为空"),
        "FILES_MISSING": (422, "这些文件不在流程空间里"),
        "FILE_TOO_LARGE": (422, "单个文件太大"),
        "FORM_INVALID": (422, "表单没填对；details 里是每一项的问题"),
        "GRANT_NOT_FOUND": (404, "成员授权不存在"),
        "ILLEGAL_NODE_TRANSITION": (409, "节点现在的状态不能这样变"),
        "INVALID_RETURN_TARGET": (422, "只能打回到本节点的上游节点"),
        "MARKET_MAINTAIN_REQUIRED": (403, "只有运营管理员可以维护流程市场"),
        "MARKET_TEMPLATE_NOT_FOUND": (404, "市场模板不存在"),
        "MARKET_TEMPLATE_UNLISTED": (409, "这个模板已经下架，不能再拷贝"),
        "NAME_CONFLICT": (409, "名称已存在"),
        "NODE_ALREADY_STARTED": (409, "这个节点已经开始了"),
        "NODE_FROZEN": (409, "节点在评审中，不能发消息、不能接管"),
        "NODE_NOT_FOUND": (404, "节点不存在"),
        "NODE_NOT_WORKING": (409, "节点不在人机协同中"),
        "NODE_SESSION_PAUSED": (409, "这个节点现在不能改表单：在评审中、被接管或已停下"),
        "NODE_TAKEN_OVER": (409, "节点已被接管，交还后才能发消息"),
        "NOT_DIGITAL_EMPLOYEE": (422, "只能接入以数字员工为权限的智能体"),
        "NOT_EXECUTOR": (403, "只有这个节点的执行人可以做这件事"),
        "NOT_LOGGED_IN": (401, "没有登录，或账号已停用"),
        "NOT_NODE_AGENT": (403, "只有这个节点的数字员工能在它的会话里改表单"),
        "NOT_NODE_SESSION": (403, "只能在这条流程的节点会话里读、改它的表单"),
        "NOT_PUBLISHED": (409, "还没发布过，不能上下架"),
        "NOT_REVIEWER": (403, "你不在这一轮的评审名单里"),
        "NOT_ROOT_NODE": (409, "只有第一个节点要手动开始，后面的节点按准入自动开工"),
        "NOT_TAKEN_OVER": (409, "节点没有被接管"),
        "NOT_TEAM_WRITER": (422, "只能选本团队读写以上的成员"),
        "NO_ACCESS": (403, "你没有访问 AI TeamFlow 的权限，请联系管理员"),
        "NO_FILES": (422, "至少选一个文件"),
        "NO_OPEN_REVIEW": (409, "节点不在评审中"),
        "NO_TENANT": (401, "缺少租户（X-Tenant-Id）"),
        "OUTLINE_UNCLEAR": (422, "按名称改时说不清是哪一个：重名、没起名，或没写完整顺序"),
        "OUTLINE_UNKNOWN": (422, "改动里写的步骤、角色或字段不存在"),
        "PATH_INVALID": (422, "流程空间里的路径不合法"),
        "PEOPLE_ONLY": (403, "只有以人为权限的智能体能建流程、发起流程"),
        "PERMISSION_DENIED": (403, "缺少操作权限"),
        "PROCESS_NOT_FOUND": (404, "流程不存在"),
        "PROCESS_NOT_RUNNING": (409, "流程已结束"),
        "PROCESS_NO_BUSY": (409, "同时发起的流程太多，请重试"),
        "PROJECT_NOT_FOUND": (404, "项目不存在"),
        "RETURN_TARGET_REQUIRED": (422, "准入不通过要选打回到哪个上游节点"),
        "ROLE_NOT_IN_TEMPLATE": (422, "模板最新发布版里没有这个角色"),
        "SESSION_NOT_READY": (409, "数字员工还没开始，请稍等"),
        "SPACE_NOT_FOUND": (404, "流程空间不存在"),
        "SPACE_READONLY": (409, "流程已经结束，流程空间只读"),
        "SPACE_UNAVAILABLE": (409, "流程空间已释放"),
        "STALE_ROW_VERSION": (409, "团队已被他人修改，请刷新后重试"),
        "STRUCTURE_INVALID": (422, "模板的结构不对"),
        "TEAM_LEVEL_REQUIRED": (403, "在团队里的权限不够"),
        "TEAM_NOT_FOUND": (404, "团队不存在"),
        "TEMPLATE_INVALID": (422, "模板还有错误，不能发布"),
        "TEMPLATE_IN_USE": (409, "还有流程在用这个模板，跑完再解绑"),
        "TEMPLATE_NOT_FOUND": (404, "流程模板不存在"),
        "TEMPLATE_NOT_PUBLISHED": (422, "模板还没发布过，发布后才能绑定"),
        "TEMPLATE_NOT_READY": (409, "这个模板还没配齐角色，或者项目、团队已归档，不能发起"),
        "TEMPLATE_OTHER_TEAM": (422, "只能绑定本团队的模板"),
        "TEMPLATE_VERSION_NOT_FOUND": (404, "模板版本不存在"),
        "TENANT_MISMATCH": (401, "请求头里的租户和用户所属的不一致"),
        "TERMINATE_DENIED": (403, "只有发起人或团队管理员能终止流程"),
        "UC_ERROR": ((403, 404, 409, 422), "用户中心拒绝了请求"),
        "UC_UNAVAILABLE": (502, "用户中心暂时不可用"),
        "VALIDATION_FAILED": (422, "填的内容不对"),
        "VERSION_NOT_FOUND": (409, "没有这个版本"),
    }
)
