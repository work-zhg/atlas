"use client";

/**
 * 接入的系统：有哪些系统、能力随版本定（atlas_opscenter/systems.py），地址在「系统参数 › 运营中心」里改。
 * 运营中心用各自的运营密钥签名调它们的运营接口；能力决定这个系统出现在哪些页面。
 */
import { Alert, App, Button, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { ErrorBox, PageHead, SystemIcon, errorText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import { TENANT_MODULE, useAccess, useSystems } from "@/lib/session";

/** 能力 → 名称、对应的页面（没有页面的只显示名称） */
const CAPS: Record<string, { label: string; href?: string }> = {
  user_center: { label: "租户与应用目录", href: "/apps" },
  lifecycle: { label: "租户生命周期" },
  capacity: { label: "份额与容量", href: "/capacity" },
  settings: { label: "系统参数", href: "/settings/params" },
  jobs: { label: "系统任务", href: "/settings/jobs" },
  runtime_env: { label: "沙箱模板", href: "/settings/templates" },
  skill_market: { label: "技能市场", href: "/settings/skills" },
  model_market: { label: "模型市场", href: "/settings/models" },
  memory_scopes: { label: "记忆作用域", href: "/settings/scopes" },
};

export default function SystemsPage() {
  const q = useSystems();
  // 给新登记的系统补建租户：租户模块读写
  const acc = useAccess();
  const admin = acc.write(TENANT_MODULE);
  const { message, modal } = App.useApp();
  const [busy, setBusy] = useState<string | null>(null);

  /** 新登记的系统：给现有每个租户调一次它的「创建」（能重做，补多了也没事） */
  function backfill(code: string, name: string) {
    modal.confirm({
      title: `给现有的全部租户补建「${name}」？`,
      content: "对每个租户调一次这个系统的创建（份额等用默认）。已经建过的再建一次结果一样。",
      okText: "补建",
      onOk: async () => {
        setBusy(code);
        try {
          const out = await api.post<{ started: number; skipped: string[] }>(`/systems/${code}/backfill`);
          message.success(
            `已为 ${out.started} 个租户发起补建` + (out.skipped.length ? `；${out.skipped.join("、")} 还有进行中的操作，之后再补一次` : ""),
          );
        } catch (e) {
          message.error(errorText(e));
        } finally {
          setBusy(null);
        }
      },
    });
  }
  return (
    <>
      <PageHead title="接入的系统" sub="部署配置里登记的系统。运营中心用各自的运营密钥签名调它们的运营接口；能力决定这个系统出现在哪些页面" />
      <ErrorBox error={q.error} />
      <div className="ops-grid">
        {(q.data ?? []).map((s) => (
          <div key={s.code} className="ops-acard" style={{ cursor: "default" }}>
            <div className="ops-row" style={{ gap: 12 }}>
              <SystemIcon code={s.code} size={40} />
              <div className="ops-grow">
                <b>{s.name}</b>
                <div className="ops-sub ops-mono">{s.code}</div>
              </div>
              {s.key_configured ? (
                <Tag color="success" icon={<Icon name="check" size={12} style={{ marginRight: 4, verticalAlign: -2 }} />}>
                  密钥已配置
                </Tag>
              ) : (
                <Tag color="error" icon={<Icon name="alert" size={12} style={{ marginRight: 4, verticalAlign: -2 }} />}>
                  密钥没配
                </Tag>
              )}
            </div>
            <div className="ops-row" style={{ flexWrap: "wrap", gap: 6 }}>
              {s.capabilities.map((c) => {
                const cap = CAPS[c] ?? { label: c };
                return cap.href ? (
                  <Link key={c} href={cap.href} className="ops-chip">
                    {cap.label}
                  </Link>
                ) : (
                  <span key={c} className="ops-chip">
                    {cap.label}
                  </span>
                );
              })}
            </div>
            {!s.key_configured && (
              <div className="ops-sub" style={{ color: "var(--danger)" }}>
                运营中心调不了它：开通、关闭租户到这一步会一直失败
              </div>
            )}
            {s.capabilities.includes("lifecycle") && (
              <div>
                <Button size="small" disabled={!admin || !s.key_configured} loading={busy === s.code} onClick={() => backfill(s.code, s.name)}>
                  给现有租户补建
                </Button>
              </div>
            )}
          </div>
        ))}
      </div>
      <Alert
        style={{ marginTop: 16 }}
        type="info"
        showIcon
        message={
          <>
            有哪些系统、能力随版本定；各系统的地址在 <Link href="/settings/params">系统参数 › 运营中心</Link> 里改；运营密钥在部署时生成（Secret
            atlas-ops-keys）
          </>
        }
      />
    </>
  );
}
