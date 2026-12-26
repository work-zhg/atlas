import { INTERFACE_LABEL } from "@atlas/model-params-ui";
import { Alert, Tag } from "antd";

import type { MarketLimit, MarketStatus, OpsMarketModel, ProbeResult } from "@/lib/types";

export const typeText = (m: OpsMarketModel) => m.caps.interfaces.map((i) => INTERFACE_LABEL[i]).join("、");

export const limitText = (l: MarketLimit) =>
  [l.rpm && `每分钟 ${l.rpm} 次`, l.concurrency && `并发 ${l.concurrency}`].filter(Boolean).join("，") || "不限";

const STATUS: Record<MarketStatus, { label: string; color?: string }> = {
  listed: { label: "已上架", color: "success" },
  delisted: { label: "已下架" },
  disabled: { label: "已停用", color: "error" },
};

export const STATUS_OPTIONS = (Object.keys(STATUS) as MarketStatus[]).map((value) => ({ value, label: STATUS[value].label }));

export const StatusTag = ({ status }: { status: MarketStatus }) => <Tag color={STATUS[status].color}>{STATUS[status].label}</Tag>;

export function ConnectionTag({ upstream: u }: Pick<OpsMarketModel, "upstream">) {
  if (u.check_error)
    return (
      <Tag color="error" title={u.check_error}>
        异常
      </Tag>
    );
  return u.checked_at ? <Tag color="success">正常</Tag> : <Tag>未测试</Tag>;
}

export function ProbeAlert({ result }: { result: ProbeResult }) {
  return (
    <Alert
      type={result.ok ? "success" : "error"}
      showIcon
      style={{ marginBottom: 16 }}
      message={result.ok ? "连接正常" : "连接失败"}
      description={
        !result.ok &&
        result.steps
          .filter((s) => !s.ok)
          .map((s) => (
            <div key={s.name}>
              {s.name}
              {s.message && `：${s.message}`}
            </div>
          ))
      }
    />
  );
}
