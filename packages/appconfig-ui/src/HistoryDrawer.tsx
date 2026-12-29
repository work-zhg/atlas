"use client";

import { DataTable, errorText, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Descriptions, Drawer, type Modal, Tag, Typography, theme } from "antd";
import type { ReactNode } from "react";

import { t } from "./i18n";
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
      <ValueView type={type} value={value} /> {rev.value === null && <Tag>{t("history.default")}</Tag>}
    </span>
  );
  return (
    <div>
      <Descriptions
        column={1}
        size="small"
        items={[
          { key: "key", label: t("common.parameters"), children: <span style={mono}>{entry.key}</span> },
          { key: "current", label: t("history.currentVersion", { version: current.version }), children: show(current, before) },
          { key: "target", label: t("history.afterRollback"), children: show(target, after) },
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
    onSuccess: (_, { to }) => notify(t("history.rolledBack", { version: to })),
    onError: (e) =>
      notifyError(isConflict(e) ? t("history.conflict") : errorText(e)),
    onSettled: () => qc.invalidateQueries({ queryKey: qk.all(api.endpoint) }),
  });

  function confirmRollback(target: RevisionOut) {
    const current = revisions[0];
    if (!current) return;
    modal.confirm({
      title: t("history.rollbackTitle", { version: target.version }),
      icon: null,
      width: 520,
      content: <RollbackPreview entry={entry} type={type} current={current} target={target} />,
      okText: t("history.rollback"),
      cancelText: t("common.cancel"),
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
          <div>{t("param.history")}</div>
          <div style={{ ...mono, marginTop: 4, fontWeight: "normal", fontSize: 12 }}>{entry.key}</div>
        </div>
      }
      footer={<Button onClick={onClose}>{t("common.close")}</Button>}
    >
      {q.error ? (
        <Alert type="error" showIcon message={errorText(q.error, t("history.loadFailed"))} />
      ) : (
        <DataTable<RevisionOut>
          rowKey="version"
          inset
          loading={q.isLoading}
          dataSource={revisions}
          columns={[
            {
              title: t("common.version"),
              width: 80,
              render: (_, r, i) => (
                <div>
                  {r.version}
                  {i === 0 && (
                    <div>
                      <Tag color="success">{t("history.current")}</Tag>
                    </div>
                  )}
                </div>
              ),
            },
            {
              title: t("value.value"),
              render: (_, r) =>
                entry.secret ? (
                  <SecretTag overridden={r.overridden} />
                ) : r.value === null ? (
                  <Tag>{t("history.default")}</Tag>
                ) : (
                  <ValueView type={type} value={r.value} short />
                ),
            },
            {
              title: t("edit.note"),
              render: (_, r) => (r.note ? r.note : <Typography.Text type="secondary">—</Typography.Text>),
            },
            {
              title: t("history.changedBy"),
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
              title: t("common.actions"),
              width: 80,
              render: (_, r, i) => (
                <RowActions
                  items={[i > 0 && !readOnly && !entry.secret && { key: "rollback", label: t("history.rollback"), primary: true, onClick: () => confirmRollback(r) }]}
                />
              ),
            },
          ]}
        />
      )}
    </Drawer>
  );
}
