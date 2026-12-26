"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ListToolbar, NameCell, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Drawer, Select } from "antd";
import { useState } from "react";

import { monitoring, useCan } from "@/lib/api";
import { type Message, type MessageStatus, useAct, useMessages } from "@/lib/monitoring";

import { MESSAGE_STATUS, MessageState } from "./tags";

export function MessagesDrawer({ onClose }: { onClose: () => void }) {
  const can = useCan();
  const act = useAct();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<MessageStatus>();
  const text = useDebounced(search.trim(), 300);
  const paging = usePaging(`${text}|${status ?? ""}`);
  const q = useMessages(text, status ? [status] : [], paging.page);
  return (
    <Drawer open width={860} title="发送记录" onClose={onClose}>
      <ListToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="搜索标题" />
        <Select allowClear value={status} onChange={setStatus} options={MESSAGE_STATUS} placeholder="全部状态" style={{ width: 130 }} aria-label="状态" />
      </ListToolbar>
      <DataTable<Message>
        inset
        rowKey="message_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={text || status ? "没有符合条件的记录" : "暂无发送记录"}
        expandable={{ expandedRowRender: (m) => <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div> }}
        columns={[
          { title: "标题", minWidth: 240, render: (_, m) => <NameCell name={m.title} sub={m.channel} /> },
          { title: "状态", minWidth: 170, render: (_, m) => <MessageState status={m.status} error={m.error} attempts={m.attempts} /> },
          { title: "时间", width: 180, render: (_, m) => dateTime(m.sent_at ?? m.created_at) },
          {
            title: "操作",
            width: 100,
            render: (_, m) =>
              m.status === "failed" && (
                <RowActions
                  items={[
                    {
                      key: "retry",
                      label: "重新发送",
                      primary: true,
                      disabled: !can.write,
                      hint: can.hint,
                      onClick: () => void act(() => monitoring.post(`/monitoring/messages/${m.message_uuid}/retry`), "已提交发送"),
                    },
                  ]}
                />
              ),
          },
        ]}
      />
    </Drawer>
  );
}
