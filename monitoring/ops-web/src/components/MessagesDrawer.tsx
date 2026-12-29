"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ListToolbar, NameCell, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Drawer, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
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
    <Drawer open width={860} title={t("channel.records")} onClose={onClose}>
      <ListToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder={t("message.search")} />
        <Select allowClear value={status} onChange={setStatus} options={MESSAGE_STATUS} placeholder={t("common.allStatuses")} style={{ width: 130 }} aria-label={t("common.status")} />
      </ListToolbar>
      <DataTable<Message>
        inset
        rowKey="message_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={text || status ? t("message.noMatch") : t("message.none")}
        expandable={{ expandedRowRender: (m) => <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div> }}
        columns={[
          { title: t("common.title"), minWidth: 240, render: (_, m) => <NameCell name={m.title} sub={m.channel} /> },
          { title: t("common.status"), minWidth: 170, render: (_, m) => <MessageState status={m.status} error={m.error} attempts={m.attempts} /> },
          { title: t("common.time"), width: 180, render: (_, m) => dateTime(m.sent_at ?? m.created_at) },
          {
            title: t("common.actions"),
            width: 100,
            render: (_, m) =>
              m.status === "failed" && (
                <RowActions
                  items={[
                    {
                      key: "retry",
                      label: t("alert.resend"),
                      primary: true,
                      disabled: !can.write,
                      hint: can.hint,
                      onClick: () => void act(() => monitoring.post(`/monitoring/messages/${m.message_uuid}/retry`), t("alert.resent")),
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
