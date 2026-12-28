"use client";

import { DataTable, errorText, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Descriptions, Drawer, type Modal, Tag, Typography, theme } from "antd";
import type { ReactNode } from "react";

import { type AppConfigApi, type ConfigOut, type RevisionOut, isConflict, qk, useRevisions } from "./api";
import { ChangePreview, SecretTag, ValueView, useMono } from "./ValueView";
import { type ValueType, formatTime } from "./value";

type ModalApi = ReturnType<typeof Modal.useModal>[0];

export interface HistoryDrawerProps {
  api: AppConfigApi;
  entry: ConfigOut;
  type: ValueType | null;
  open: boolean;
  readOnly: boolean;
  renderUser: (by: string) => ReactNode;
  modal: ModalApi;
  notify: (text: string) => void;
  notifyError: (text: ReactNode) => void;
  onClose: () => void;
}

function RollbackPreview({ entry, type, current, target }: { entry: ConfigOut; type: ValueType | null; current: RevisionOut; target: RevisionOut }) {
  const { token } = theme.useToken();
  const mono = useMono();
  const before = current.value ?? entry.default;
  const after = target.value ?? entry.default;
  const show = (rev: RevisionOut, value: typeof before) => (
    <span>
      <ValueView type={type} value={value} /> {rev.value === null && <Tag>默认</Tag>}
    </span>
  );
  return (
    <div>
      <Descriptions
        column={1}
        size="small"
        items={[
          { key: "key", label: "参数", children: <span style={mono}>{entry.key}</span> },
          { key: "current", label: `当前（版本 ${current.version}）`, children: show(current, before) },
          { key: "target", label: "回滚后", children: show(target, after) },
        ]}
      />
      {type && (
        <div
          style={{
            marginTop: 8,
            padding: "8px 12px",
            borderRadius: token.borderRadius,
            background: token.colorFillQuaternary,
          }}
        >
          <ChangePreview type={type} before={before} after={after} />
        </div>
      )}
    </div>
  );
}

export function HistoryDrawer({ api, entry, type, open, readOnly, renderUser, modal, notify, notifyError, onClose }: HistoryDrawerProps) {
  const qc = useQueryClient();
  const mono = useMono();
  const q = useRevisions(api, entry.key, open);
  const revisions = q.data ?? [];

  const rollback = useMutation({
    mutationFn: ({ to, expected }: { to: number; expected: number }) =>
      api.rollback(entry.key, { to_version: to, expected_version: expected }),
    onSuccess: (_, { to }) => notify(`已回滚到版本 ${to}`),
    onError: (e) =>
      notifyError(isConflict(e) ? "该参数已被他人修改，请重新确认" : errorText(e)),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.all(api.endpoint) }),
  });

  function confirmRollback(target: RevisionOut) {
    const current = revisions[0];
    if (!current) return;
    modal.confirm({
      title: `回滚到版本 ${target.version}`,
      icon: null,
      width: 520,
      content: <RollbackPreview entry={entry} type={type} current={current} target={target} />,
      okText: "回滚",
      cancelText: "取消",
      onOk: () => rollback.mutateAsync({ to: target.version, expected: current.version }).catch(() => undefined),
    });
  }

  return (
    <Drawer
      open={open}
      width={760}
      onClose={onClose}
      title={
        <div>
          <div>修改记录</div>
          <div style={{ ...mono, marginTop: 4, fontWeight: "normal", fontSize: 12 }}>{entry.key}</div>
        </div>
      }
      footer={<Button onClick={onClose}>关闭</Button>}
    >
      {q.error ? (
        <Alert type="error" showIcon message={errorText(q.error, "加载失败：")} />
      ) : (
        <DataTable<RevisionOut>
          rowKey="version"
          inset
          loading={q.isLoading}
          dataSource={revisions}
          columns={[
            {
              title: "版本",
              width: 80,
              render: (_, r, i) => (
                <div>
                  {r.version}
                  {i === 0 && (
                    <div>
                      <Tag color="success">当前</Tag>
                    </div>
                  )}
                </div>
              ),
            },
            {
              title: "值",
              render: (_, r) =>
                entry.secret ? (
                  <SecretTag overridden={r.overridden} />
                ) : r.value === null ? (
                  <Tag>默认</Tag>
                ) : (
                  <ValueView type={type} value={r.value} short />
                ),
            },
            {
              title: "修改说明",
              render: (_, r) => (r.note ? r.note : <Typography.Text type="secondary">—</Typography.Text>),
            },
            {
              title: "修改人",
              width: 150,
              render: (_, r) => (
                <div>
                  <Typography.Text ellipsis={{ tooltip: r.changed_by }} style={{ maxWidth: 140 }}>
                    {renderUser(r.changed_by)}
                  </Typography.Text>
                  <div>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {formatTime(r.created_at)}
                    </Typography.Text>
                  </div>
                </div>
              ),
            },
            {
              title: "操作",
              width: 80,
              render: (_, r, i) => (
                <RowActions
                  items={[i > 0 && !readOnly && !entry.secret && { key: "rollback", label: "回滚", primary: true, onClick: () => confirmRollback(r) }]}
                />
              ),
            },
          ]}
        />
      )}
    </Drawer>
  );
}
