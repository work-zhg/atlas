"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, NameCell, Rich, RowActions, usePaging } from "@atlas/ui";
import { App, Drawer, Tag } from "antd";

import { t } from "@/i18n";
import { monitoring, useCan } from "@/lib/api";
import { useAct, useConfig, useVersions, type Version } from "@/lib/monitoring";

export function VersionsDrawer({ config, onClose }: { config: { config_uuid: string; name: string }; onClose: () => void }) {
  const id = config.config_uuid;
  const paging = usePaging(id);
  const q = useVersions(id, paging.page);
  const { data: current } = useConfig(id);
  const can = useCan();
  const { modal } = App.useApp();
  const act = useAct();

  const rollback = (v: Version) =>
    modal.confirm({
      title: t("version.confirmRollback", { version: v.version }),
      content: t("version.rollbackEffect"),
      okText: t("version.rollback"),
      onOk: () => act(() => monitoring.post(`/monitoring/configs/${id}/rollback`, { version: v.version }), t("version.rolledBack")),
    });

  return (
    <Drawer open width={760} title={t("version.titleOf", { name: config.name })} onClose={onClose}>
      <DataTable<Version>
        inset
        rowKey="version"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty={t("version.none")}
        expandable={{
          expandedRowRender: (v) => (
            <>
              <pre className="ops-code" style={{ whiteSpace: "pre-wrap" }}>
                {v.definition.query}
              </pre>
              {v.definition.rules?.map((r) => (
                <div key={r.id} style={{ marginTop: 8 }}>
                  <Rich>{t.rich("version.condition", { name: r.name, expression: <span className="ops-mono">{r.expression}</span> })}</Rich>
                  {!!r.hold_minutes && t("version.hold", { minutes: r.hold_minutes })}
                </div>
              ))}
            </>
          ),
        }}
        columns={[
          {
            title: t("common.version"),
            width: 130,
            render: (_, v) => (
              <span className="ops-nw">
                v{v.version} {current?.live_version === v.version && <Tag color="success">{t("version.current")}</Tag>}
              </span>
            ),
          },
          { title: t("version.changes"), minWidth: 200, dataIndex: "summary" },
          { title: t("version.publishedBy"), width: 180, render: (_, v) => <NameCell name={v.author} sub={dateTime(v.created_at)} /> },
          {
            title: t("common.actions"),
            width: 80,
            render: (_, v) =>
              current &&
              !(current.live_version === v.version && current.state === "on") && (
                <RowActions items={[{ key: "back", label: t("version.rollback"), primary: true, disabled: !can.own, hint: can.ownHint, onClick: () => rollback(v) }]} />
              ),
          },
        ]}
      />
    </Drawer>
  );
}
