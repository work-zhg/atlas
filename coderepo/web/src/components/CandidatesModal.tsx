"use client";

/**
 * 确认邮箱匹配：打开时现取实例的全部账号，和用户中心的成员按邮箱比，列出没对应、没被否认过的。
 * ★ 邮箱一致只是候选：邮箱可能被复用（离职员工的邮箱分给了新人），一定要人确认。点「不是」也记下来。
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, App, Button, Modal, Table } from "antd";
import { useState } from "react";

import { api } from "@/lib/api";
import { guard } from "@/lib/session";
import type { Account, Candidate, Instance } from "@/lib/types";

import { ErrorBox, Tip, Who } from "./common";

export function CandidatesModal({
  open,
  instance,
  onClose,
  onChanged,
}: {
  open: boolean;
  instance: Instance;
  onClose: () => void;
  onChanged: () => void;
}) {
  const base = `/instances/${instance.instance_uuid}/candidates`;
  const { message } = App.useApp();
  const [picked, setPicked] = useState<string[]>([]);
  const write = guard(instance.level, "WRITE");
  const { data = [], error, isFetching, refetch } = useQuery({
    queryKey: ["candidates", instance.instance_uuid],
    queryFn: () => api.get<Candidate[]>(base),
    enabled: open,
  });
  const keyOf = (c: Candidate) => `${c.remote.id}:${c.subject.uid}`;

  const confirm = useMutation({
    mutationFn: (pairs: Candidate[]) =>
      api.post<Account[]>(`${base}/confirm`, {
        pairs: pairs.map((c) => ({ remote_user_id: c.remote.id, subject_uid: c.subject.uid })),
      }),
    onSuccess: async (accounts) => {
      message.success(`已确认 ${accounts.length} 个`);
      setPicked([]);
      onChanged();
      await refetch();
    },
  });
  const reject = useMutation({
    mutationFn: (c: Candidate) => api.post<void>(`${base}/reject`, { remote_user_id: c.remote.id, subject_uid: c.subject.uid }),
    onSuccess: async () => {
      message.success("记下了：不是同一个人");
      await refetch();
    },
  });

  return (
    <Modal
      open={open}
      title="确认邮箱匹配"
      width={760}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <>
          <Button onClick={onClose}>关闭</Button>
          <Tip title={write.disabled ? write.title : undefined}>
            <Button
              type="primary"
              disabled={write.disabled || !picked.length}
              loading={confirm.isPending}
              onClick={() => confirm.mutate(data.filter((c) => picked.includes(keyOf(c))))}
            >
              确认选中的 {picked.length || ""}
            </Button>
          </Tip>
        </>
      }
    >
      <p className="cr-sm cr-muted">
        实例上的账号和用户中心的成员邮箱一致、还没有对应关系的。邮箱可能被复用，请确认确实是同一个人。
      </p>
      <ErrorBox error={error} />
      {(confirm.error || reject.error) && (
        <Alert type="error" showIcon message={((confirm.error || reject.error) as Error).message} style={{ marginBottom: 12 }} />
      )}
      <Table<Candidate>
        rowKey={keyOf}
        size="small"
        loading={isFetching}
        dataSource={data}
        pagination={false}
        scroll={{ y: 420 }}
        rowSelection={write.disabled ? undefined : { selectedRowKeys: picked, onChange: (keys) => setPicked(keys as string[]) }}
        locale={{ emptyText: "没有待确认的" }}
        columns={[
          {
            title: `${instance.kind_title} 账号`,
            render: (_, c) => (
              <div>
                <div style={{ fontWeight: 550 }}>@{c.remote.username}</div>
                <div className="cr-xs cr-muted">{c.remote.email}</div>
              </div>
            ),
          },
          { title: "平台成员", render: (_, c) => <Who s={c.subject} size={24} /> },
          {
            width: 120,
            align: "right",
            render: (_, c) => (
              <Button size="small" type="text" disabled={write.disabled} loading={reject.isPending && reject.variables === c} onClick={() => reject.mutate(c)}>
                不是
              </Button>
            ),
          },
        ]}
      />
    </Modal>
  );
}
