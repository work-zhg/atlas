"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, Icon, LOCAL_PAGING, NameCell, PageHead, RowActions } from "@atlas/ui";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { ChannelForm, KIND, SYSTEM_ALERTS } from "@/components/ChannelForm";
import { MessagesDrawer } from "@/components/MessagesDrawer";
import { monitoring, useCan } from "@/lib/api";
import { type Channel, useAct, useChannels } from "@/lib/monitoring";

const BOT: Record<NonNullable<Channel["bot_format"]>, string> = { feishu: "飞书", dingtalk: "钉钉", wecom: "企业微信" };
const BOT_DOWN: Record<string, string> = { deleted: "机器人已删除", disabled: "机器人已停用", invalid: "凭据失效" };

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
    if (c.kind === "bot") return c.bot?.channel_name ?? `${c.bot_format ? BOT[c.bot_format] : ""}${KIND.bot}`;
    return `${c.bot?.channel_name ?? ""}${KIND[c.kind]}`;
  };
  const target = (c: Channel) => (c.kind === "mail" ? c.addresses.join("、") : c.kind === "person" ? c.people.map((p) => p.name).join("、") : c.bot?.name || c.url_hint || "—");

  const test = async (c: Channel) => {
    setTesting(c.channel_uuid);
    await act(async () => {
      const { error } = await monitoring.post(`/monitoring/channels/${c.channel_uuid}/test`);
      if (error) message.error(`发送失败：${error}`);
      else message.success("测试消息已发送");
    });
    setTesting("");
  };
  const remove = (c: Channel) =>
    modal.confirm({
      title: `删除「${c.name}」？`,
      content: "正在被告警规则使用的渠道不能删除，发送记录保留。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act(() => monitoring.del(`/monitoring/channels/${c.channel_uuid}`), "已删除"),
    });

  return (
    <>
      <PageHead
        title="通知渠道"
        extra={
          <>
            <Button onClick={() => setPanel("messages")}>发送记录</Button>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!can.own} title={can.ownHint} onClick={() => setPanel("new")}>
              新建渠道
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
        empty="暂无通知渠道"
        columns={[
          { title: "渠道", minWidth: 180, render: (_, c) => <NameCell name={c.name} tags={c.fixed && <Tag title="未匹配到接收对象的告警发送到此渠道">默认</Tag>} /> },
          { title: "类型", width: 150, render: (_, c) => kindOf(c) },
          { title: "接收对象", minWidth: 200, render: (_, c) => target(c) },
          { title: "系统告警", width: 100, render: (_, c) => SYSTEM_ALERTS[c.fixed ? "all" : c.system_alerts] },
          {
            title: "状态",
            minWidth: 160,
            render: (_, c) =>
              c.bot && BOT_DOWN[c.bot.status] ? (
                <>
                  <Tag color="error">{BOT_DOWN[c.bot.status]}</Tag>
                  <div className="ops-sub">{c.bot.reason ?? "请编辑渠道，重新选择机器人"}</div>
                </>
              ) : c.failures ? (
                <>
                  <Tag color="error">异常</Tag>
                  <div className="ops-sub">{c.last_error}</div>
                </>
              ) : c.last_sent_at ? (
                <Tag color="success">正常</Tag>
              ) : (
                <Tag>未使用</Tag>
              ),
          },
          { title: "最近发送", width: 180, render: (_, c) => dateTime(c.last_sent_at) },
          {
            title: "操作",
            width: 170,
            render: (_, c) => (
              <RowActions
                items={[
                  !c.fixed && { key: "edit", label: "编辑", primary: true, disabled: !can.own, hint: can.ownHint, onClick: () => setPanel(c) },
                  { key: "test", label: "发送测试", primary: true, loading: testing === c.channel_uuid, disabled: !can.own, hint: can.ownHint, onClick: () => void test(c) },
                  !c.fixed && { key: "delete", label: "删除", danger: true, disabled: !can.own, hint: can.ownHint, onClick: () => remove(c) },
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
