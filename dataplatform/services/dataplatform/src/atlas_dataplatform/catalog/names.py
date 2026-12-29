from __future__ import annotations

from ..i18n import t
from .model import TableInfo

__all__ = ["about", "title_of", "topic_title"]

_TOPICS = {"model_usage": t("topic.modelUsage")}

_TITLES = {
    "ods_user": t("table.user"),
    "ods_dept": t("table.dept"),
    "ods_model_call": t("table.modelCall"),
    "ods_api_key": t("table.apiKey"),
    "ods_thread": t("table.thread"),
    "ods_agent": t("table.agent"),
    "dim_user": t("table.userDaily"),
    "dim_agent": t("table.agentDaily"),
    "dim_thread": t("table.threadSeen"),
    "dwd_model_call": t("table.callDetail"),
    "dws_model_usage_day": t("table.usageDaily"),
}

_ABOUT = {
    "ods_user": t("table.userAbout"),
    "ods_dept": t("table.deptAbout"),
    "ods_model_call": t("table.modelCallAbout"),
    "ods_api_key": t("table.apiKeyAbout"),
    "ods_thread": t("table.threadAbout"),
    "ods_agent": t("table.agentAbout"),
    "dim_user": t("table.userDailyAbout"),
    "dim_agent": t("table.agentDailyAbout"),
    "dim_thread": t("table.threadSeenAbout"),
    "dwd_model_call": t("table.callDetailAbout"),
    "dws_model_usage_day": t("table.usageDailyAbout"),
}


def topic_title(code: str, title: str) -> str:
    return _TOPICS.get(code, title)


def title_of(table: TableInfo) -> str:
    return _TITLES.get(table.code, table.title)


def about(table: TableInfo) -> str:
    return _ABOUT.get(table.code, table.description)
