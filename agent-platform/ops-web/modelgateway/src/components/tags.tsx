import { INTERFACE_LABEL } from "@atlas/model-params-ui";
import { Alert, Tag } from "antd";

import { t } from "@/i18n";
import type { MarketLimit, MarketStatus, OpsMarketModel, ProbeResult } from "@/lib/types";

export const typeText = (m: OpsMarketModel) => m.caps.interfaces.map((i) => INTERFACE_LABEL[i]).join(t("common.listSeparator"));

export const limitText = (l: MarketLimit) =>
  [l.rpm && t("limit.rpm", { rpm: l.rpm }), l.concurrency && t("limit.concurrency", { concurrency: l.concurrency })].filter(Boolean).join(t("limit.separator")) || t("common.unlimited");

const STATUS: Record<MarketStatus, { label: string; color?: string }> = {
  listed: { label: t("market.listed"), color: "success" },
  delisted: { label: t("market.delisted") },
  disabled: { label: t("common.disabled"), color: "error" },
};

export const STATUS_OPTIONS = (Object.keys(STATUS) as MarketStatus[]).map((value) => ({ value, label: STATUS[value].label }));

export const StatusTag = ({ status }: { status: MarketStatus }) => <Tag color={STATUS[status].color}>{STATUS[status].label}</Tag>;

export function ConnectionTag({ upstream: u }: Pick<OpsMarketModel, "upstream">) {
  if (u.check_error)
    return (
      <Tag color="error" title={u.check_error}>
        {t("common.abnormal")}
      </Tag>
    );
  return u.checked_at ? <Tag color="success">{t("common.normal")}</Tag> : <Tag>{t("market.untested")}</Tag>;
}

export function ProbeAlert({ result }: { result: ProbeResult }) {
  return (
    <Alert
      type={result.ok ? "success" : "error"}
      showIcon
      style={{ marginBottom: 16 }}
      message={result.ok ? t("probe.ok") : t("probe.failed")}
      description={
        !result.ok &&
        result.steps
          .filter((s) => !s.ok)
          .map((s) => (
            <div key={s.name}>
              {s.name}
              {s.message && t("probe.message", { message: s.message })}
            </div>
          ))
      }
    />
  );
}
