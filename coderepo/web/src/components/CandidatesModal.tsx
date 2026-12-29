"use client";

import { DataTable, ErrorBox, errorText } from "@atlas/ui";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, App, Button, Modal } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { guard } from "@/lib/session";
import type { Candidate, Instance } from "@/lib/types";

import { Tip, Who } from "./common";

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
  const base = `/instances/${instance.instance_uuid}/candidates` as const;
  const { message } = App.useApp();
  const [picked, setPicked] = useState<string[]>([]);
  const write = guard(instance.level, "WRITE");
  const { data = [], error, isFetching, refetch } = useQuery({
    queryKey: ["candidates", instance.instance_uuid],
    queryFn: () => api.get(base),
    enabled: open,
  });
  const keyOf = (c: Candidate) => `${c.remote.id}:${c.subject.uid}`;

  const confirm = useMutation({
    mutationFn: (pairs: Candidate[]) =>
      api.post(`${base}/confirm`, {
        pairs: pairs.map((c) => ({ remote_user_id: c.remote.id, subject_uid: c.subject.uid })),
      }),
    onSuccess: async (accounts) => {
      message.success(t("match.confirmed", { count: accounts.length }));
      setPicked([]);
      onChanged();
      await refetch();
    },
  });
  const reject = useMutation({
    mutationFn: (c: Candidate) => api.post(`${base}/reject`, { remote_user_id: c.remote.id, subject_uid: c.subject.uid }),
    onSuccess: async () => {
      message.success(t("match.rejected"));
      await refetch();
    },
  });

  return (
    <Modal
      open={open}
      title={t("match.confirm")}
      width={760}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <>
          <Button onClick={onClose}>{t("common.close")}</Button>
          <Tip title={write.disabled ? write.title : undefined}>
            <Button
              type="primary"
              disabled={write.disabled || !picked.length}
              loading={confirm.isPending}
              onClick={() => confirm.mutate(data.filter((c) => picked.includes(keyOf(c))))}
            >
              {t("match.confirmSelected", { count: picked.length || "" })}
            </Button>
          </Tip>
        </>
      }
    >
      <p className="cr-sm cr-muted">
        {t("match.about")}
      </p>
      <ErrorBox error={error} />
      {(confirm.error || reject.error) && (
        <Alert type="error" showIcon message={errorText(confirm.error || reject.error)} style={{ marginBottom: 12 }} />
      )}
      <DataTable<Candidate>
        rowKey={keyOf}
        inset
        loading={isFetching}
        dataSource={data}
        scroll={{ y: 420 }}
        rowSelection={write.disabled ? undefined : { selectedRowKeys: picked, onChange: (keys) => setPicked(keys as string[]) }}
        empty={t("match.none")}
        columns={[
          {
            title: t("account.kindAccount", { kind: instance.kind_title }),
            render: (_, c) => (
              <div>
                <div style={{ fontWeight: 550 }}>@{c.remote.username}</div>
                <div className="cr-xs cr-muted">{c.remote.email}</div>
              </div>
            ),
          },
          { title: t("match.member"), render: (_, c) => <Who s={c.subject} size={24} /> },
          {
            width: 120,
            align: "right",
            render: (_, c) => (
              <Button size="small" type="text" disabled={write.disabled} loading={reject.isPending && reject.variables === c} onClick={() => reject.mutate(c)}>
                {t("match.no")}
              </Button>
            ),
          },
        ]}
      />
    </Modal>
  );
}
