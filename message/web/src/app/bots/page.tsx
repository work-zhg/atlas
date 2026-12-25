"use client";

import type { BotOut } from "@atlas/api-types/message";
import { DataTable, errorText, PAGE_SIZE, PageHead, RowActions, usePaging } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Result, Tag } from "antd";

import { api } from "@/lib/api";
import { useBots, useMe } from "@/lib/hooks";

function Status({ bot }: { bot: BotOut }) {
  if (bot.status === "disabled") return <Tag>已停用</Tag>;
  if (bot.status === "invalid") return <Tag color="error">凭据失效</Tag>;
  return bot.connected ? <Tag color="success">已连接</Tag> : <Tag color="warning">未连接</Tag>;
}

export default function BotsPage() {
  const { data: me } = useMe();
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const paging = usePaging();
  const bots = useBots(paging.page, PAGE_SIZE, !!me?.manager);

  if (!me?.manager) return <Result status="403" title="仅消息管理员可访问" />;

  const change = async (bot: BotOut, to: "disable" | "enable") => {
    try {
      await (to === "disable" ? api.post(`/bots/${bot.id}/disable`) : api.post(`/bots/${bot.id}/enable`));
      message.success(to === "disable" ? "已停用" : "已启用");
    } catch (e) {
      message.error(errorText(e));
    }
    await qc.invalidateQueries({ queryKey: ["bots"] });
  };
  const disable = (bot: BotOut) =>
    modal.confirm({
      title: `停用「${bot.name}」？`,
      content: "停用后不再收发消息，可以随时重新启用。",
      okText: "停用",
      okButtonProps: { danger: true },
      onOk: () => change(bot, "disable"),
    });

  return (
    <div className="ms-page">
      <PageHead title="机器人" sub="各系统创建的机器人。添加、更换凭据、删除在所属系统里操作" />
      <DataTable
        rowKey="id"
        dataSource={bots.data?.items}
        loading={bots.isLoading}
        error={bots.error}
        onRetry={() => void bots.refetch()}
        pagination={paging.pagination(bots.data?.total)}
        empty="还没有机器人。在智能体的编辑页里可以添加"
        columns={[
          { title: "名称", dataIndex: "name" },
          { title: "渠道", dataIndex: "channel_name", width: 100 },
          { title: "所属系统", dataIndex: "system_name", width: 140 },
          {
            title: "状态",
            width: 220,
            render: (_, b: BotOut) => (
              <>
                <Status bot={b} />
                {b.reason && <div className="ms-muted ms-xs">{b.reason}</div>}
              </>
            ),
          },
          {
            title: "最近收到消息",
            dataIndex: "last_in_at",
            width: 180,
            render: (v: string | null) => (v ? new Date(v).toLocaleString("zh-CN") : "—"),
          },
          {
            title: "操作",
            width: 90,
            render: (_, b: BotOut) => (
              <RowActions
                items={[
                  b.status === "ready"
                    ? { key: "disable", label: "停用", danger: true, onClick: () => disable(b) }
                    : { key: "enable", label: "启用", onClick: () => void change(b, "enable") },
                ]}
              />
            ),
          },
        ]}
      />
    </div>
  );
}
