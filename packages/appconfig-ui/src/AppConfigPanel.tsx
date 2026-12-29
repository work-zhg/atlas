"use client";

import { DataTable, ListToolbar, LOCAL_PAGING, NameCell, RowActions, SearchInput } from "@atlas/ui";
import { Checkbox, Modal, Tag, message } from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { t } from "./i18n";
import { type ConfigOut, type PlainConfig, SYSTEM, appConfigApi, useConfigs } from "./api";
import { EditDrawer } from "./EditDrawer";
import { HistoryDrawer } from "./HistoryDrawer";
import { SecretTag, StateTag, ValueView } from "./ValueView";
import { type ValueType, compactText, formatTime, parseType } from "./value";

export interface AppConfigPanelProps {
  endpoint: string;
  readOnly?: boolean;
  renderUser?: (by: string) => ReactNode;
  lead?: ReactNode;
}

const defaultUser = (by: string): ReactNode => (by === SYSTEM ? t("param.system") : by);

export function AppConfigPanel({ endpoint, readOnly = false, renderUser = defaultUser, lead }: AppConfigPanelProps) {
  const api = useMemo(() => appConfigApi(endpoint), [endpoint]);
  const q = useConfigs(api);
  const [messageApi, messageHolder] = message.useMessage();
  const [modalApi, modalHolder] = Modal.useModal();
  const [changedOnly, setChangedOnly] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [edit, setEdit] = useState<{ entry: PlainConfig; type: ValueType; open: boolean; nonce: number } | null>(null);
  const [history, setHistory] = useState<{ key: string; open: boolean } | null>(null);

  const list = useMemo(() => q.data ?? [], [q.data]);
  const rows = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return list.filter((c) => (!changedOnly || c.overridden) && (!kw || `${c.key}\n${c.description}`.toLowerCase().includes(kw)));
  }, [list, changedOnly, keyword]);

  function openEdit(entry: ConfigOut) {
    const type = parseType(entry.type);
    if (type === null || entry.secret) return openHistory(entry.key);
    setHistory((h) => h && { ...h, open: false });
    setEdit({ entry, type, open: true, nonce: Date.now() });
  }

  function openHistory(key: string) {
    setEdit((e) => e && { ...e, open: false });
    setHistory({ key, open: true });
  }

  const historyEntry = history ? list.find((c) => c.key === history.key) : undefined;
  const notify = (text: string) => void messageApi.success(text);
  const notifyError = (text: ReactNode) => void messageApi.error(text);

  return (
    <div>
      {messageHolder}
      {modalHolder}
      <ListToolbar>
        {lead}
        <SearchInput placeholder={t("param.search")} value={keyword} onChange={setKeyword} />
        <Checkbox checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)}>
          {t("param.changedOnly")}
        </Checkbox>
      </ListToolbar>
      <DataTable<ConfigOut>
        rowKey="key"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={list.length === 0 ? t("param.none") : t("param.noMatch")}
        onOpen={openEdit}
        columns={[
          {
            title: t("common.parameter"),
            minWidth: 280,
            render: (_, r) => <NameCell name={r.description} sub={r.key} mono tags={r.restart && <Tag color="orange">{t("param.needsRestart")}</Tag>} />,
          },
          {
            title: t("param.current"),
            width: 260,
            render: (_, r) =>
              r.secret ? (
                <SecretTag overridden={r.overridden} />
              ) : (
                <>
                  <ValueView type={parseType(r.type)} value={r.effective} short /> {r.overridden && <StateTag overridden />}
                </>
              ),
          },
          { title: t("common.defaultValue"), width: 180, render: (_, r) => <span style={{ wordBreak: "break-all" }}>{compactText(parseType(r.type), r.default)}</span> },
          { title: t("param.lastChanged"), width: 170, render: (_, r) => (r.updated_by !== SYSTEM ? <NameCell name={renderUser(r.updated_by)} sub={formatTime(r.updated_at)} /> : "—") },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, r) => (
              <RowActions
                items={[
                  parseType(r.type) !== null && !r.secret && {
                    key: "edit",
                    label: t("common.edit"),
                    primary: true,
                    disabled: readOnly,
                    hint: readOnly ? t("common.noEditAccess") : undefined,
                    onClick: () => openEdit(r),
                  },
                  { key: "history", label: t("param.history"), onClick: () => openHistory(r.key) },
                ]}
              />
            ),
          },
        ]}
      />

      {edit && (
        <EditDrawer
          key={edit.nonce}
          api={api}
          entry={edit.entry}
          type={edit.type}
          open={edit.open}
          readOnly={readOnly}
          renderUser={renderUser}
          notify={notify}
          onClose={() => setEdit((e) => e && { ...e, open: false })}
          onClosed={() => setEdit((e) => (e?.open ? e : null))}
          onHistory={() => openHistory(edit.entry.key)}
        />
      )}
      {history && historyEntry && (
        <HistoryDrawer
          api={api}
          entry={historyEntry}
          type={parseType(historyEntry.type)}
          open={history.open}
          readOnly={readOnly}
          renderUser={renderUser}
          modal={modalApi}
          notify={notify}
          notifyError={notifyError}
          onClose={() => setHistory((h) => h && { ...h, open: false })}
        />
      )}
    </div>
  );
}
