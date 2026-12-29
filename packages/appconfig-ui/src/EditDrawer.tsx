"use client";

import { errorText, Rich } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Descriptions, Drawer, Flex, Input, Typography, theme } from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { t } from "./i18n";
import { type AppConfigApi, type ConfigOut, type PlainConfig, isConflict, qk } from "./api";
import { ValueEditor, draftOf, readDraft } from "./ValueEditor";
import { ChangePreview, StateTag, ValueView, useMono } from "./ValueView";
import { type ConfigValue, KIND_LABEL, type ValueType, compactText, formatTime, sameValue } from "./value";

function hint(type: ValueType, def: ConfigValue): string {
  switch (type.kind) {
    case "list":
      return t("edit.list", { element: type.element, value: compactText(type, def) });
    case "map":
      return t("edit.map", { element: type.element, value: compactText(type, def) });
    default:
      return t("edit.kind", { kind: KIND_LABEL[type.kind], value: compactText(type, def) });
  }
}

export interface EditDrawerProps {
  api: AppConfigApi;
  entry: PlainConfig;
  type: ValueType;
  open: boolean;
  readOnly: boolean;
  renderUser: (by: string) => ReactNode;
  notify: (text: string) => void;
  onClose: () => void;
  onClosed: () => void;
  onHistory: () => void;
}

export function EditDrawer({ api, entry, type, open, readOnly, renderUser, notify, onClose, onClosed, onHistory }: EditDrawerProps) {
  const qc = useQueryClient();
  const { token } = theme.useToken();
  const mono = useMono();
  const [base, setBase] = useState(entry);
  const [draft, setDraft] = useState(() => draftOf(type, entry.effective));
  const [note, setNote] = useState("");
  const [latest, setLatest] = useState<PlainConfig | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const result = useMemo(() => readDraft(type, draft), [type, draft]);
  const changed = result.ok && !sameValue(result.value, base.effective);

  const write = useMutation({
    mutationFn: (value: ConfigValue | null) =>
      api.set(base.key, { value, expected_version: base.version, note: note.trim() }),
    onSuccess: (out, value) => {
      qc.setQueryData<ConfigOut[]>(qk.list(api.endpoint), (list) => list?.map((c) => (c.key === out.key ? out : c)));
      void qc.invalidateQueries({ queryKey: qk.all(api.endpoint) });
      notify(value === null ? t("edit.restored") : t("common.saved"));
      onClose();
    },
    onError: async (e) => {
      if (!isConflict(e)) {
        setError(errorText(e));
        return;
      }
      try {
        setLatest(await api.get(base.key));
        setError(null);
      } catch (again) {
        setError(errorText(again));
      }
    },
  });

  function reloadLatest(fresh: PlainConfig) {
    setBase(fresh);
    setDraft(draftOf(type, fresh.effective));
    setLatest(null);
  }

  const label = (text: ReactNode, sub?: string) => (
    <div style={{ marginBottom: 6, fontWeight: 500 }}>
      {text}
      {sub && <Typography.Text type="secondary" style={{ fontWeight: "normal" }}> · {sub}</Typography.Text>}
    </div>
  );

  return (
    <Drawer
      open={open}
      width={560}
      onClose={onClose}
      afterOpenChange={(visible) => !visible && onClosed()}
      title={
        <div>
          <div>{base.description}</div>
          <Typography.Text type="secondary" style={{ ...mono, fontWeight: "normal", fontSize: 12 }}>
            {base.key}
          </Typography.Text>
        </div>
      }
      footer={
        readOnly ? (
          <Flex justify="end">
            <Button onClick={onClose}>{t("common.close")}</Button>
          </Flex>
        ) : (
          <Flex align="center" gap={8}>
            {base.overridden && (
              <Button
                disabled={latest !== null}
                loading={write.isPending && write.variables === null}
                onClick={() => write.mutate(null)}
              >
                {t("edit.restore")}
              </Button>
            )}
            <span style={{ flex: 1 }} />
            <Button onClick={onClose}>{t("common.cancel")}</Button>
            <Button
              type="primary"
              disabled={!changed || latest !== null}
              loading={write.isPending && write.variables !== null}
              onClick={() => result.ok && write.mutate(result.value)}
            >
              {t("common.save")}
            </Button>
          </Flex>
        )
      }
    >
      {latest && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("edit.conflict")}
          description={
            <div>
              <div>
                <Rich>{t.rich("edit.changedBy", { user: renderUser(latest.updated_by), time: formatTime(latest.updated_at) })}</Rich>
              </div>
              <div style={{ margin: "6px 0 8px" }}>
                <ValueView type={type} value={latest.effective} /> <StateTag overridden={latest.overridden} />
              </div>
              <Button size="small" onClick={() => reloadLatest(latest)}>
                {t("edit.reload")}
              </Button>
            </div>
          }
        />
      )}
      {error && (
        <Alert type="error" showIcon closable style={{ marginBottom: 16 }} message={error} onClose={() => setError(null)} />
      )}
      {base.restart && <Alert type="warning" showIcon style={{ marginBottom: 16 }} message={t("edit.needsRestart")} />}

      <Descriptions
        column={1}
        size="small"
        style={{ marginBottom: 20 }}
        items={[
          {
            key: "current",
            label: t("param.current"),
            children: (
              <span>
                <ValueView type={type} value={base.effective} /> <StateTag overridden={base.overridden} />
              </span>
            ),
          },
          {
            key: "version",
            label: t("param.lastChanged"),
            children: (
              <span>
                {renderUser(base.updated_by)} · {formatTime(base.updated_at)}
                <Button type="text" size="small" onClick={onHistory}>
                  {t("param.history")}
                </Button>
              </span>
            ),
          },
        ]}
      />

      {!readOnly && (
        <>
          {label(t("edit.newValue"))}
          <ValueEditor type={type} draft={draft} result={result} onChange={setDraft} />
          <div style={{ marginTop: 6, fontSize: 12 }}>
            {result.ok ? (
              <Typography.Text type="secondary">{hint(type, base.default)}</Typography.Text>
            ) : (
              <Typography.Text type="danger">{result.error}</Typography.Text>
            )}
          </div>

          {result.ok && (
            <div
              style={{
                marginTop: 16,
                padding: "10px 12px",
                borderRadius: token.borderRadius,
                background: token.colorFillQuaternary,
                border: `1px solid ${token.colorBorderSecondary}`,
              }}
            >
              <div style={{ marginBottom: 6, fontWeight: 500 }}>{t("edit.diff")}</div>
              <ChangePreview type={type} before={base.effective} after={result.value} />
            </div>
          )}

          <div style={{ marginTop: 20 }}>
            {label(t("edit.note"), t("common.optional"))}
            <Input
              value={note}
              maxLength={500}
              showCount
              placeholder={t("edit.noteExample")}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>
        </>
      )}
    </Drawer>
  );
}
