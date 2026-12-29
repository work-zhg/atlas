"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, LOCAL_PAGING, NameCell, PageHead, RowActions } from "@atlas/ui";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { ChannelForm, KIND, SYSTEM_ALERTS } from "@/components/ChannelForm";
import { MessagesDrawer } from "@/components/MessagesDrawer";
import { monitoring, useCan } from "@/lib/api";
import { type Channel, useAct, useChannels } from "@/lib/monitoring";

const BOT: Record<NonNullable<Channel["bot_format"]>, string> = { feishu: t("channel.feishu"), dingtalk: t("channel.dingtalk"), wecom: t("channel.wecom") };
const BOT_DOWN: Record<string, string> = { deleted: t("channel.botDeleted"), disabled: t("channel.botDisabled"), invalid: t("channel.badCredential") };

type Panel = "messages" | "new" | Channel;

export default function ChannelsPage() {
  const q = useChannels();
  const can = useCan();
  const { modal, message } = App.useApp();
  const act = useAct();
  const [panel, setPanel] = useState<Panel | null>(null);
  const [testing, setTesting] = useState("");
  const close = () => setPanel(null);

  const kindOf = (c: Channel) => {
    if (c.kind === "bot" && c.bot?.channel_name) return c.bot.channel_name;
    const app = c.kind === "bot" ? c.bot_format && BOT[c.bot_format] : c.bot?.channel_name;
    return app ? t("channel.appKind", { app, kind: KIND[c.kind] }) : KIND[c.kind];
  };
  const target = (c: Channel) => (c.kind === "mail" ? c.addresses.join(t("common.listSeparator")) : c.kind === "person" ? c.people.map((p) => p.name).join(t("common.listSeparator")) : c.bot?.name || c.url_hint || "—");

  const test = async (c: Channel) => {
    setTesting(c.channel_uuid);
    await act(async () => {
      const { error } = await monitoring.post(`/monitoring/channels/${c.channel_uuid}/test`);
      if (error) message.error(t("channel.sendFailed", { error }));
      else message.success(t("channel.testSent"));
    });
    setTesting("");
  };
  const remove = (c: Channel) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: c.name }),
      content: t("channel.deleteNote"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.del(`/monitoring/channels/${c.channel_uuid}`), t("common.deleted")),
    });

  return (
    <>
      <PageHead
        title={t("channel.title")}
        extra={
          <>
            <Button onClick={() => setPanel("messages")}>{t("channel.records")}</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.own} title={can.ownHint} onClick={() => setPanel("new")}>
              {t("channel.new")}
            </Button>
          </>
        }
      />
      <DataTable<Channel>
        rowKey="channel_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={LOCAL_PAGING}
        empty={t("channel.none")}
        columns={[
          { title: t("channel.channel"), minWidth: 180, render: (_, c) => <NameCell name={c.name} tags={c.fixed && <Tag title={t("channel.defaultNote")}>{t("channel.default")}</Tag>} /> },
          { title: t("common.type"), width: 150, render: (_, c) => kindOf(c) },
          { title: t("channel.recipients"), minWidth: 170, render: (_, c) => target(c) },
          { title: t("channel.systemAlerts"), width: 100, render: (_, c) => SYSTEM_ALERTS[c.fixed ? "all" : c.system_alerts] },
          {
            title: t("common.status"),
            minWidth: 160,
            render: (_, c) =>
              c.bot && BOT_DOWN[c.bot.status] ? (
                <>
                  <Tag color="error">{BOT_DOWN[c.bot.status]}</Tag>
                  <div className="ops-sub">{c.bot.reason ?? t("channel.chooseBotAgain")}</div>
                </>
              ) : c.failures ? (
                <>
                  <Tag color="error">{t("common.abnormal")}</Tag>
                  <div className="ops-sub">{c.last_error}</div>
                </>
              ) : c.last_sent_at ? (
                <Tag color="success">{t("common.normal")}</Tag>
              ) : (
                <Tag>{t("channel.unused")}</Tag>
              ),
          },
          { title: t("channel.lastSent"), width: 165, render: (_, c) => dateTime(c.last_sent_at) },
          {
            title: t("common.actions"),
            width: 170,
            render: (_, c) => (
              <RowActions
                items={[
                  !c.fixed && { key: "edit", label: t("common.edit"), primary: true, disabled: !can.own, hint: can.ownHint, onClick: () => setPanel(c) },
                  { key: "test", label: t("channel.sendTest"), primary: true, loading: testing === c.channel_uuid, disabled: !can.own, hint: can.ownHint, onClick: () => void test(c) },
                  !c.fixed && { key: "delete", label: t("common.delete"), danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => remove(c) },
                ]}
              />
            ),
          },
        ]}
      />
      {panel === "messages" && <MessagesDrawer onClose={close} />}
      {(panel === "new" || typeof panel === "object") && panel && <ChannelForm channel={panel === "new" ? null : panel} onClose={close} />}
    </>
  );
}
