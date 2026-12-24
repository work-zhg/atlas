"use client";

/**
 * 接入的系统：每个系统一个运营应用，从这里进去；代码和页面归这个系统的团队。
 * 有哪些系统、能力随版本定（atlas_opscenter/systems.py），后端地址在运营中心自己的「系统参数」里改。
 * 运营中心用各自的运营密钥签名调它们的运营接口。
 */
import { CardGrid, errorText, ItemCard, PageHead } from "@atlas/ui";
import { App, Button, Tag, Tooltip } from "antd";
import Link from "next/link";
import { useState } from "react";

import { api, ErrorBox, OPSCENTER, opsUrl, SystemIcon, TENANT_MODULE, useAccess, useSystems } from "@atlas/ops-ui";

/** 能力 → 名称：这个系统的运营应用里能管什么 */
const CAPS: Record<string, string> = {
  user_center: "租户与应用目录",
  lifecycle: "租户生命周期",
  capacity: "份额与容量",
  settings: "系统参数",
  jobs: "系统任务",
  runtime_env: "沙箱模板",
  skill_market: "技能市场",
  model_market: "模型市场",
  memory_scopes: "记忆作用域",
  data_pipeline: "同步与加工",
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
      <PageHead
        title="接入的系统"
        sub={
          <>
            每个系统有自己的运营应用，点「进入」。有哪些系统随版本定，后端地址在 <Link href="/params">系统参数</Link> 里改
          </>
        }
      />
      <ErrorBox error={q.error} />
      <CardGrid>
        {(q.data ?? []).map((s) => (
          <ItemCard
            key={s.code}
            icon={<SystemIcon code={s.code} size={40} />}
            title={s.name}
            tags={s.key_configured ? <Tag color="success">密钥已配置</Tag> : <Tag color="error">密钥没配</Tag>}
            sub={<span className="ops-mono">{s.code}</span>}
            actions={
              <>
                {s.capabilities.includes("lifecycle") && (
                  <Button size="small" disabled={!admin || !s.key_configured} loading={busy === s.code} onClick={() => backfill(s.code, s.name)}>
                    给现有租户补建
                  </Button>
                )}
                {s.code !== OPSCENTER && (
                  <Tooltip title={acc.read(s.module) ? undefined : "你没有这个系统的运营模块，请找系统租户的管理员在用户中心里授"}>
                    <Button size="small" type="primary" href={opsUrl(s.code)} disabled={!acc.read(s.module)}>
                      进入
                    </Button>
                  </Tooltip>
                )}
              </>
            }
          >
            <div className="ops-row" style={{ flexWrap: "wrap", gap: 6 }}>
              {s.capabilities.map((c) => (
                <span key={c} className="ops-chip">
                  {CAPS[c] ?? c}
                </span>
              ))}
            </div>
            {!s.key_configured && (
              <div className="ops-sub" style={{ color: "var(--danger)" }}>
                运营中心调不了它：开通、关闭租户到这一步会一直失败
              </div>
            )}
          </ItemCard>
        ))}
      </CardGrid>
    </>
  );
}
