"use client";

import type { BizChannelOut } from "@atlas/api-types/monitoring";
import { DataTable, dateTime, errorText, Icon, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Tag } from "antd";
import { useState } from "react";

import styles from "@/components/biz.module.css";
import { ChannelForm, KIND } from "@/components/ChannelForm";
import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useCatalog, useChannels, useMe } from "@/lib/hooks";

function stateOf({ bot, error }: BizChannelOut): { label: string; color: string; why: string | null } {
  if (bot && bot.status !== "ready") return { label: t("channel.botUnavailable"), color: "error", why: bot.reason };
  if (error) return { label: t("channel.failing"), color: "error", why: error };
  return { label: t("common.normal"), color: "success", why: null };
}

const recipients = (c: BizChannelOut) => (c.kind === "person" ? c.people.map((p) => p.name).join(t("common.listSeparator")) : t("channel.botGroup"));

function Channels() {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const act = useAct();
  const [editing, setEditing] = useState<BizChannelOut | "new" | null>(null);
  const { data: catalog } = useCatalog();
  const { data, error, isLoading, refetch } = useChannels();
  const most = catalog?.limits.max_channels;
  const full = most && data && data.total >= most ? t("channel.full", { count: most }) : undefined;

  const test = useMutation({
    mutationFn: (id: string) => api.post(`/channels/${id}/test`),
    onSuccess: ({ error: why }) => (why ? message.error(t("channel.testFailed", { why })) : message.success(t("channel.tested"))),
    onError: (e) => message.error(errorText(e)),
    onSettled: () => qc.invalidateQueries({ queryKey: ["channels"] }),
  });

  const remove = (c: BizChannelOut) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: c.name }),
      content: c.rules ? t("channel.inUse", { count: c.rules }) : t("channel.unused"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => api.del(`/channels/${c.channel_uuid}`), t("common.deleted")),
    });

  return (
    <>
      <PageHead
        title={t("channel.list")}
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!!full} title={full} onClick={() => setEditing("new")}>
            {t("channel.new")}
          </Button>
        }
      />
      <DataTable<BizChannelOut>
        rowKey="channel_uuid"
        dataSource={data?.data}
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={t("channel.none")}
        onOpen={setEditing}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("channel.one"), minWidth: 160, render: (_, c) => <NameCell name={c.name} /> },
          { title: t("common.type"), width: 110, render: (_, c) => KIND[c.kind] },
          { title: t("notice.to"), minWidth: 150, render: (_, c) => recipients(c) },
          { title: t("common.bot"), minWidth: 150, render: (_, c) => c.bot?.name ?? "—" },
          {
            title: t("common.status"),
            minWidth: 130,
            render: (_, c) => {
              const { label, color, why } = stateOf(c);
              return (
                <>
                  <Tag color={color}>{label}</Tag>
                  {why && <div className={styles.sub}>{why}</div>}
                </>
              );
            },
          },
          { title: t("channel.lastSent"), width: 180, render: (_, c) => dateTime(c.last_sent_at) },
          {
            title: t("common.actions"),
            width: 170,
            render: (_, c) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEditing(c) },
                  { key: "test", label: t("channel.test"), primary: true, loading: test.isPending && test.variables === c.channel_uuid, onClick: () => test.mutate(c.channel_uuid) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => void remove(c) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && <ChannelForm channel={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

export default function ChannelsPage() {
  const { data: me } = useMe();
  if (!me) return null;
  return me.channels ? <Channels /> : <Result status="403" title={t("common.noAccess")} subTitle={t("gate.askAdmin")} />;
}
