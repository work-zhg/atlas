"use client";

import { DataTable, LOCAL_PAGING, type RowAction, RowActions } from "@atlas/ui";

import { date, dateTime } from "@/lib/format";
import { guard } from "@/lib/session";
import type { KeyDetail, Level, VersionRow } from "@/lib/types";

import { VersionTag } from "../common";
import type { useKeyActions } from "../useKeyActions";

function Due({ v }: { v: VersionRow }) {
  if (v.state === "pending_destroy") return <div className="kms-sub">{date(v.destroy_after)} 销毁</div>;
  if (v.state === "destroyed") return <div className="kms-sub">{date(v.destroyed_at)}</div>;
  return null;
}

export function VersionsTab({ k, level, actions }: { k: KeyDetail; level: Level; actions: ReturnType<typeof useKeyActions> }) {
  const write = guard(level, "WRITE");
  const owner = guard(level, "OWNER");
  const w = { disabled: write.disabled, hint: write.title };
  const o = { disabled: owner.disabled, hint: owner.title };
  const of = (v: VersionRow): RowAction[] => {
    switch (v.state) {
      case "enabled":
        return [{ key: "disable", label: "停用", primary: true, ...w, onClick: () => actions.disableVersion(k, v) }];
      case "disabled":
        return [
          { key: "enable", label: "启用", primary: true, ...w, onClick: () => void actions.enableVersion(k, v) },
          { key: "destroy", label: "计划销毁", danger: true, ...o, onClick: () => actions.destroyVersion(k, v) },
        ];
      case "pending_destroy":
        return [{ key: "cancel", label: "取消销毁", primary: true, ...o, onClick: () => void actions.cancelDestroy(k, v) }];
      default:
        return [];
    }
  };
  return (
    <DataTable<VersionRow>
      rowKey="version"
      dataSource={k.versions}
      pagination={LOCAL_PAGING}
      empty="暂无版本"
      columns={[
        { title: "版本", width: 120, render: (_, v) => <b>v{v.version}</b> },
        {
          title: "状态",
          minWidth: 180,
          render: (_, v) => (
            <>
              <VersionTag state={v.state} />
              <Due v={v} />
            </>
          ),
        },
        { title: "创建时间", width: 190, render: (_, v) => dateTime(v.created_at) },
        { title: "最近解密时间", width: 190, render: (_, v) => dateTime(v.last_read) },
        { title: "操作", width: 130, render: (_, v) => <RowActions items={of(v)} /> },
      ]}
    />
  );
}
