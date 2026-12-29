"use client";

import { DataTable, LOCAL_PAGING, type RowAction, RowActions } from "@atlas/ui";

import { t } from "@/i18n";
import { date, dateTime } from "@/lib/format";
import { useGates } from "@/lib/access";
import type { KeyDetail, VersionRow } from "@/lib/types";

import { VersionTag } from "../common";
import type { useKeyActions } from "../useKeyActions";

function Due({ v }: { v: VersionRow }) {
  if (v.state === "pending_destroy") return <div className="ops-sub">{t("version.destroyOn", { date: date(v.destroy_after) })}</div>;
  if (v.state === "destroyed") return <div className="ops-sub">{date(v.destroyed_at)}</div>;
  return null;
}

export function VersionsTab({ k, actions }: { k: KeyDetail; actions: ReturnType<typeof useKeyActions> }) {
  const { write, owner } = useGates();
  const w = { disabled: write.disabled, hint: write.title };
  const o = { disabled: owner.disabled, hint: owner.title };
  const of = (v: VersionRow): RowAction[] => {
    switch (v.state) {
      case "enabled":
        return [{ key: "disable", label: t("common.disable"), primary: true, ...w, onClick: () => actions.disableVersion(k, v) }];
      case "disabled":
        return [
          { key: "enable", label: t("common.enable"), primary: true, ...w, onClick: () => void actions.enableVersion(k, v) },
          { key: "destroy", label: t("version.schedule"), danger: true, ...o, onClick: () => actions.destroyVersion(k, v) },
        ];
      case "pending_destroy":
        return [{ key: "cancel", label: t("version.unschedule"), primary: true, ...o, onClick: () => void actions.cancelDestroy(k, v) }];
      default:
        return [];
    }
  };
  return (
    <DataTable<VersionRow>
      rowKey="version"
      dataSource={k.versions}
      pagination={LOCAL_PAGING}
      empty={t("version.none")}
      columns={[
        { title: t("common.version"), width: 120, render: (_, v) => <b>v{v.version}</b> },
        {
          title: t("common.status"),
          minWidth: 180,
          render: (_, v) => (
            <>
              <VersionTag state={v.state} />
              <Due v={v} />
            </>
          ),
        },
        { title: t("common.createdAt"), width: 190, render: (_, v) => dateTime(v.created_at) },
        { title: t("version.lastDecrypt"), width: 190, render: (_, v) => dateTime(v.last_read) },
        { title: t("common.actions"), width: 130, render: (_, v) => <RowActions items={of(v)} /> },
      ]}
    />
  );
}
