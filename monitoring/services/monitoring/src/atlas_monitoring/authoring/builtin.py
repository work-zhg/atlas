from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from ..i18n import t
from ..release import BuiltinWords
from ..rules import Column, ColumnKind, Condition, Level, RuleDef, Window
from ..rules.promql import VALUE
from ..rules.text import wording

__all__ = ["BUILTIN", "BUILTIN_WORDS", "Builtin", "default_of", "shown_name"]


@dataclass(frozen=True)
class Builtin:
    code: str
    name: str
    title: str
    unit: str
    query: str
    conditions: tuple[tuple[str, Level, int], ...]
    cause: str = ""


_REPLICAS = """min by (service) (label_replace(label_replace(
  kube_deployment_status_replicas_available{namespace="atlas-system"}
    and kube_deployment_spec_replicas{namespace="atlas-system"} > 0,
  "service", "$1", "deployment", "atlas-(.+)"),
  "service", "agent", "deployment", "atlas-server"))"""

_DEPENDENCIES = """min by (service) (label_replace(
  kube_statefulset_status_replicas_ready{namespace="atlas-infra"}
    and kube_statefulset_replicas{namespace="atlas-infra"} > 0,
  "service", "$1", "statefulset", "(.+)"))"""

_RESTARTS = """round(sum by (namespace, service) (label_replace(
  increase(kube_pod_container_status_restarts_total{
    namespace=~"atlas-.+", namespace!~"atlas-(sbx|cli)"}[15m]),
  "service", "$1", "container", "(.+)")))"""

_FAILED = 'sum by (service) (increase(http_requests_total{job="services", status=~"5.."}[5m]))'
_ERRORS = f"""100 * {_FAILED}
  / sum by (service) (increase(http_requests_total{{job="services"}}[5m]))
  and {_FAILED} >= 10"""

_SLOW = """histogram_quantile(0.95,
  sum by (service, le) (rate(http_request_duration_seconds_bucket{job="services"}[10m])))
  and sum by (service) (increase(http_request_duration_seconds_count{job="services"}[10m])) >= 50"""

_DISK = """100 * max by (node) (1 -
  node_filesystem_avail_bytes{job="node", mountpoint="/"}
    / node_filesystem_size_bytes{job="node", mountpoint="/"})"""

_MEMORY = """100 * max by (namespace, service) (label_replace(
  container_memory_rss{namespace=~"atlas-.+"}
    / on (namespace, pod, container) kube_pod_container_resource_limits{resource="memory"},
  "service", "$1", "container", "(.+)"))"""

_POOL = """100 * max by (service) (
  db_pool_connections_in_use{job="services"}
    / (db_pool_connections_limit{job="services"} > 0))"""

_JOBS = """max by (service, job_name) (label_replace(
  job_consecutive_failures{job="services"}, "job_name", "$1", "exported_job", "(.+)"))"""

_CALLS = (
    'increase(http_client_requests_total{job="services", service="%s", '
    'outcome=~"server_error|unreachable"}[5m])'
)
_BLAMED = (
    f"{{{{- $q := printf `topk(1, sum by (target) ({_CALLS}))"
    f" / ignoring(target) group_left sum({_CALLS}) > 0.5` .Labels.service .Labels.service -}}}}"
    '{{- with query $q -}}{{- . | first | label "target" -}}'
    "{{- else -}}{{- .Labels.service -}}{{- end -}}"
)

BUILTIN: Mapping[str, Builtin] = {
    b.code: b
    for b in (
        Builtin(
            "service_down",
            t("builtin.serviceDown"),
            t("builtin.replicas"),
            t("unit.count"),
            _REPLICAS,
            (("value == 0", Level.CRITICAL, 2),),
            cause="{{ .Labels.service }}",
        ),
        Builtin(
            "dependency_down",
            t("builtin.dependencyDown"),
            t("builtin.replicas"),
            t("unit.count"),
            _DEPENDENCIES,
            (("value == 0", Level.CRITICAL, 1),),
        ),
        Builtin(
            "container_restarts",
            t("builtin.containerRestarts"),
            t("builtin.restarts"),
            t("unit.times"),
            _RESTARTS,
            (("value >= 3", Level.CRITICAL, 0),),
        ),
        Builtin(
            "metrics_missing",
            t("builtin.metricsMissing"),
            t("builtin.reachable"),
            "",
            "max by (job, service) (up)",
            (("value == 0", Level.WARNING, 5),),
        ),
        Builtin(
            "requests_failing",
            t("builtin.requestsFailing"),
            t("builtin.errorRate"),
            "%",
            _ERRORS,
            (("value > 5", Level.CRITICAL, 3),),
            cause=_BLAMED,
        ),
        Builtin(
            "requests_slow",
            t("builtin.requestsSlow"),
            t("builtin.p95"),
            t("unit.seconds"),
            _SLOW,
            (("value > 2", Level.WARNING, 10),),
        ),
        Builtin(
            "disk_usage",
            t("builtin.diskUsage"),
            t("builtin.usage"),
            "%",
            _DISK,
            (("value >= 75", Level.WARNING, 0), ("value >= 80", Level.CRITICAL, 0)),
        ),
        Builtin(
            "memory_usage",
            t("builtin.memoryUsage"),
            t("builtin.usage"),
            "%",
            _MEMORY,
            (("value >= 90", Level.WARNING, 10),),
        ),
        Builtin(
            "db_connections",
            t("builtin.dbConnections"),
            t("builtin.usage"),
            "%",
            _POOL,
            (("value >= 90", Level.WARNING, 5),),
        ),
        Builtin(
            "jobs_failing",
            t("builtin.jobsFailing"),
            t("builtin.failuresInARow"),
            t("unit.times"),
            _JOBS,
            (("value >= 3", Level.WARNING, 0),),
        ),
        Builtin(
            "channels_failing",
            t("builtin.channelsFailing"),
            t("builtin.failuresInARow"),
            t("unit.times"),
            "max by (channel) (notify_consecutive_failures)",
            (("value >= 3", Level.WARNING, 0),),
        ),
        Builtin(
            "alerting_broken",
            t("builtin.alertingBroken"),
            t("builtin.companies"),
            t("unit.companies"),
            "max by (service) (business_alert_failing_companies)",
            (("value > 0", Level.WARNING, 0),),
        ),
        Builtin(
            "isolation_check_failed",
            t("builtin.isolationCheckFailed"),
            t("builtin.refusedQueries"),
            t("unit.times"),
            "round(sum by (service) (increase(data_view_checks_failed_total[10m])))",
            (("value > 0", Level.CRITICAL, 0),),
        ),
    )
}

BUILTIN_WORDS = BuiltinWords(
    names={b.code: b.name for b in BUILTIN.values()},
    causes={b.code: b.cause for b in BUILTIN.values() if b.cause},
)


def default_of(one: Builtin, ops_channel: UUID) -> RuleDef:
    return RuleDef(
        name=str(one.name),
        query=one.query,
        columns=[
            Column(
                name=VALUE,
                kind=ColumnKind.NUMBER,
                titles=wording(one.title),
                units=wording(one.unit),
            )
        ],
        conditions=[
            Condition(when=when, level=level, hold_minutes=hold, channels=[ops_channel])
            for when, level, hold in one.conditions
        ],
        window=Window.ANYTIME,
    )


def shown_name(code: str | None, name: str) -> str:
    one = BUILTIN.get(code or "")
    return one.name if one is not None and str(one.name) == name else name
