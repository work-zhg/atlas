"use client";

/** 团队 · 流程模板：归团队；从流程市场拷贝或空白新建，项目绑定后才能发起。只有团队管理员能看 */
import { CardGrid, errorText, ItemCard, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useTemplates } from "@/lib/queries";
import { useCan, useCurrentTeam } from "@/lib/team";

export default function TemplatesPage() {
  const { team, loading, error, retry } = useCurrentTeam();
  const can = useCan();
  const router = useRouter();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const list = useTemplates(team?.id);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");

  if (loading) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title="你还不在任何团队里" /></div></Page>;
  if (!can.configFlow)
    return (
      <Page>
        <div className="card">
          <Empty icon="lock" title="流程模板只有团队管理员能看" />
        </div>
      </Page>
    );

  const create = async () => {
    try {
      const t = await api.post(`/teams/${team.id}/templates`, { name: name.trim() });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "templates"] });
      router.push(`/team/templates/${t.id}`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const rows = (list.data ?? []).filter((t) => t.status === "active");
  return (
    <Page>
      <PageHead
        title="流程模板"
        sub="归团队所有。发布后在项目配置里绑定，才能用它发起流程"
        extra={
          <>
            <Button icon={<Icon name="grid" size={14} />} onClick={() => router.push("/market")}>
              去流程市场拷贝
            </Button>
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
              空白新建
            </Button>
          </>
        }
      />
      {list.isPending ? (
        <Loading />
      ) : list.isLoadingError ? (
        <LoadError error={list.error} onRetry={() => void list.refetch()} />
      ) : !rows.length ? (
        <div className="card">
          <Empty icon="list" title="还没有流程模板">从流程市场拷贝一个改改，或者空白新建</Empty>
        </div>
      ) : (
        <CardGrid>
          {rows.map((t) => (
            <ItemCard
              key={t.id}
              href={`/team/templates/${t.id}`}
              icon={
                <span className="ic2" style={{ background: "var(--primary)" }}>
                  <Icon name="share" size={16} />
                </span>
              }
              title={t.name}
              // 自建是默认情况，只标从流程市场拷来的
              tags={t.origin && <Tag icon={<Icon name="grid" size={11} />}>拷贝自流程市场 v{t.origin.version}</Tag>}
              sub={t.latest_version_no ? `v${t.latest_version_no} · 更新于 ${ago(t.updated_at)}` : "还没发布"}
              desc={t.description ?? undefined}
              foot={t.summary && (t.summary.projects.length ? `用在 ${t.summary.projects.join("、")}` : "还没有项目用")}
              actions={t.summary?.has_form && <span className="rtag">带表单</span>}
            >
              {!!t.summary?.steps.length && <div className="sm">{t.summary.steps.join(" → ")}</div>}
            </ItemCard>
          ))}
        </CardGrid>
      )}
      <Modal open={creating} title="空白新建流程模板" onCancel={() => setCreating(false)} onOk={() => void create()} okText="新建" okButtonProps={{ disabled: !name.trim() }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder="模板名称，团队内唯一" />
        <div className="xs faint" style={{ marginTop: 6 }}>从一步开始编排；发布后才能在项目里用</div>
      </Modal>
    </Page>
  );
}
