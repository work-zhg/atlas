from __future__ import annotations

from typing import Protocol

from ..i18n import t

__all__ = ["about", "title_of", "topic_title"]


class Named(Protocol):
    @property
    def code(self) -> str: ...

    @property
    def title(self) -> str: ...

    @property
    def description(self) -> str: ...


_TOPICS = {"model_usage": t("topic.modelUsage")}

_TITLES = {
    "ods_tenant": t("table.tenant"),
    "ods_user": t("table.user"),
    "ods_dept": t("table.dept"),
    "ods_model_call": t("table.modelCall"),
    "ods_api_key": t("table.apiKey"),
    "ods_thread": t("table.thread"),
    "ods_agent": t("table.agent"),
    "dim_tenant": t("table.tenantDaily"),
    "dim_user": t("table.userDaily"),
    "dim_agent": t("table.agentDaily"),
    "dim_thread": t("table.threadSeen"),
    "dwd_model_call": t("table.callDetail"),
    "dws_model_usage_day": t("table.usageDaily"),
    "dws_tenant_usage_day": t("table.tenantUsageDaily"),
}

_ABOUT = {
    "ods_tenant": t("table.tenantAbout"),
    "ods_user": t("table.userAbout"),
    "ods_dept": t("table.deptAbout"),
    "ods_model_call": t("table.modelCallAbout"),
    "ods_api_key": t("table.apiKeyAbout"),
    "ods_thread": t("table.threadAbout"),
    "ods_agent": t("table.agentAbout"),
    "dim_tenant": t("table.tenantDailyAbout"),
    "dim_user": t("table.userDailyAbout"),
    "dim_agent": t("table.agentDailyAbout"),
    "dim_thread": t("table.threadSeenAbout"),
    "dwd_model_call": t("table.callDetailAbout"),
    "dws_model_usage_day": t("table.usageDailyAbout"),
    "dws_tenant_usage_day": t("table.tenantUsageDailyAbout"),
}


def topic_title(code: str, title: str) -> str:
    return _TOPICS.get(code, title)


def title_of(table: Named) -> str:
    return _TITLES.get(table.code, table.title)


def about(table: Named) -> str:
    return _ABOUT.get(table.code, table.description)
