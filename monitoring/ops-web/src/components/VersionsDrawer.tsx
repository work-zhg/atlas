"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, NameCell, RowActions, usePaging } from "@atlas/ui";
import { App, Drawer, Tag } from "antd";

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
      title: `回滚到 v${v.version}？`,
      content: "将以该版本的内容重新发布，未发布的修改保留。",
      okText: "回滚",
      onOk: () => act(() => monitoring.post(`/monitoring/configs/${id}/rollback`, { version: v.version }), "已回滚，预计 1～2 分钟生效"),
    });

  return (
    <Drawer open width={760} title={`版本记录：${config.name}`} onClose={onClose}>
      <DataTable<Version>
        inset
        rowKey="version"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="暂无版本记录"
        expandable={{
          expandedRowRender: (v) => (
            <>
              <pre className="ops-code" style={{ whiteSpace: "pre-wrap" }}>
                {v.definition.query}
              </pre>
              {v.definition.rules?.map((r) => (
                <div key={r.id} style={{ marginTop: 8 }}>
                  {r.name}：<span className="ops-mono">{r.expression}</span>
                  {!!r.hold_minutes && `，持续 ${r.hold_minutes} 分钟`}
                </div>
              ))}
            </>
          ),
        }}
        columns={[
          {
            title: "版本",
            width: 130,
            render: (_, v) => (
              <span className="ops-nw">
                v{v.version} {current?.live_version === v.version && <Tag color="success">当前版本</Tag>}
              </span>
            ),
          },
          { title: "变更内容", minWidth: 200, dataIndex: "summary" },
          { title: "发布人", width: 180, render: (_, v) => <NameCell name={v.author} sub={dateTime(v.created_at)} /> },
          {
            title: "操作",
            width: 80,
            render: (_, v) =>
              current &&
              !(current.live_version === v.version && current.state === "on") && (
                <RowActions items={[{ key: "back", label: "回滚", primary: true, disabled: !can.own, hint: can.ownHint, onClick: () => rollback(v) }]} />
              ),
          },
        ]}
      />
    </Drawer>
  );
}
