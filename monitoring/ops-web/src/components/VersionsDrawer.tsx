"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, RowActions, usePaging } from "@atlas/ui";
import { App, Drawer, Tag } from "antd";

import { useAct, useConfig, useMonitoring, useVersions, type Version } from "@/lib/monitoring";

/** 发布过的每一版：谁、什么时候、改了什么；可以回到以前的一版。 */
export function VersionsDrawer({ config, onClose }: { config: { config_uuid: string; name: string }; onClose: () => void }) {
  const id = config.config_uuid;
  const paging = usePaging(id);
  const q = useVersions(id, paging.page);
  const { data: current } = useConfig(id);
  const { owner } = useMonitoring();
  const { modal } = App.useApp();
  const act = useAct();

  const rollback = (v: Version) =>
    modal.confirm({
      title: `回到第 ${v.version} 版？`,
      content: "拿那一版的内容再发布一次，一两分钟生效。没发布的修改留着。",
      okText: "回滚",
      onOk: () => act((api) => api.post(`/monitoring/configs/${id}/rollback`, { version: v.version }), "正在生效，一般一两分钟"),
    });

  return (
    <Drawer open width={720} title={`历史版本：${config.name}`} onClose={onClose}>
      <DataTable<Version>
        inset
        rowKey="version"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="还没有发布过"
        expandable={{
          expandedRowRender: (v) => (
            <>
              <pre className="ops-code" style={{ whiteSpace: "pre-wrap" }}>{v.definition.query}</pre>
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
                第 {v.version} 版 {current?.live_version === v.version && <Tag color="success">在用</Tag>}
              </span>
            ),
          },
          { title: "改了什么", render: (_, v) => v.summary },
          {
            title: "发布",
            width: 170,
            render: (_, v) => (
              <>
                {v.author}
                <div className="ops-sub ops-nw">{dateTime(v.created_at)}</div>
              </>
            ),
          },
          {
            width: 80,
            render: (_, v) =>
              owner && current && !(current.live_version === v.version && current.state === "on") && <RowActions items={[{ key: "back", label: "回滚", primary: true, onClick: () => rollback(v) }]} />,
          },
        ]}
      />
    </Drawer>
  );
}
