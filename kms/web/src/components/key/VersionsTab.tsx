"use client";

/**
 * 密钥详情 · 版本：每个版本一行（状态 + 这个状态能做什么、生成时间、最近一次解密、说明、操作）。
 *
 * ★「最近一次解密」是判断能不能停用的依据：可解密的版本 14 天以上没人解，就提示「可以停用」；
 *   近期还有人解，就提示「还有旧密文没换新」。
 * ★ 主版本没有操作（要停先轮换）；可解密 → 停用（读写）；已停用 → 恢复（读写）、计划销毁（Owner）；
 *   待销毁 → 撤销（Owner）。已销毁的行保留、置灰。
 */
import { DataTable, type RowAction, RowActions } from "@atlas/ui";

import { date, daysSince, daysUntil, VSTATE } from "@/lib/format";
import { guard } from "@/lib/session";
import type { KeyDetail, Level, VersionRow } from "@/lib/types";

import { Hint, VersionTag } from "../common";

export type VersionAction = "disable" | "enable" | "destroy" | "cancel";

function LastRead({ v }: { v: VersionRow }) {
  if (v.state === "destroyed") return <span className="kms-muted">—</span>;
  if (!v.last_read) return <span className="kms-muted">还没有解密过</span>;
  const d = daysSince(v.last_read) ?? 0;
  return (
    <span className="kms-nw">
      {date(v.last_read)}
      <div className="kms-xs kms-muted">{d === 0 ? "今天" : `${d} 天前`}</div>
    </span>
  );
}

function Note({ v }: { v: VersionRow }) {
  switch (v.state) {
    case "primary":
      return <span className="kms-sm kms-muted">新加密都用它</span>;
    case "enabled": {
      const d = daysSince(v.last_read);
      if (d === null || d >= 14)
        return <Hint tone="ok">{d === null ? "没人解密过" : `${d} 天没人解密`}，换新应该做完了，可以停用</Hint>;
      return <Hint tone="warn">{d} 天前还有人解密：还有旧密文没换新</Hint>;
    }
    case "disabled":
      return (
        <Hint tone={v.denied_since_disabled ? "bad" : "ok"}>
          停用于 {date(v.state_changed_at)}；之后被拒 {v.denied_since_disabled} 次
        </Hint>
      );
    case "pending_destroy":
      return (
        <div>
          <Hint tone="bad">
            {date(v.destroy_after)} 销毁（还有 {daysUntil(v.destroy_after)} 天）
          </Hint>
          <div className="kms-xs kms-muted" style={{ marginTop: 2 }}>
            待销毁期间被拒 {v.denied_since_disabled} 次{v.denied_since_disabled ? "：还有人在用，应该撤销" : ""}
          </div>
        </div>
      );
    case "destroyed":
      return <span className="kms-sm kms-muted">{date(v.destroyed_at)} 销毁，材料已删</span>;
  }
}

export function VersionsTab({
  k,
  level,
  onAction,
}: {
  k: KeyDetail;
  level: Level;
  onAction: (a: VersionAction, v: VersionRow) => void;
}) {
  const write = guard(level, "WRITE");
  const owner = guard(level, "OWNER");
  const actions = (v: VersionRow): RowAction[] => {
    switch (v.state) {
      case "enabled":
        return [{ key: "disable", label: "停用", primary: true, disabled: write.disabled, hint: write.title, onClick: () => onAction("disable", v) }];
      case "disabled":
        return [
          { key: "enable", label: "恢复", primary: true, disabled: write.disabled, hint: write.title, onClick: () => onAction("enable", v) },
          { key: "destroy", label: "计划销毁", danger: true, disabled: owner.disabled, hint: owner.title, onClick: () => onAction("destroy", v) },
        ];
      case "pending_destroy":
        return [{ key: "cancel", label: "撤销销毁", primary: true, disabled: owner.disabled, hint: owner.title, onClick: () => onAction("cancel", v) }];
      default:
        return [];
    }
  };
  return (
    <>
      <DataTable<VersionRow>
        rowKey="version"
        dataSource={k.versions}
        rowClassName={(v) => (v.state === "destroyed" ? "kms-dead" : "")}
        columns={[
          { title: "版本", dataIndex: "version", width: 70, render: (n: number) => <b className="kms-mono">v{n}</b> },
          {
            title: "状态",
            render: (_, v) => (
              <div>
                <VersionTag state={v.state} />
                <div className="kms-xs kms-muted" style={{ marginTop: 3 }}>
                  {VSTATE[v.state].can}
                </div>
              </div>
            ),
          },
          { title: "生成", render: (_, v) => <span className="kms-nw">{date(v.created_at)}</span> },
          { title: "最近一次解密", render: (_, v) => <LastRead v={v} /> },
          { title: "说明", render: (_, v) => <Note v={v} /> },
          {
            title: "",
            align: "right",
            render: (_, v) =>
              v.state === "primary" ? (
                <span className="kms-xs kms-muted">要停先轮换</span>
              ) : (
                <RowActions items={actions(v)} />
              ),
          },
        ]}
      />
      <p className="kms-sm kms-muted" style={{ margin: "12px 0 0" }}>
        轮换只决定新加密用哪个版本，旧密文照样能解；要把旧密文换成主版本，由持有密文的应用调「换新」（明文不出 KMS）。停用：所有副本马上拒绝这个版本的解密，可以恢复。销毁：只能销毁已停用的版本，要再等 7–30 天；到期删材料，之后用它加密的数据永远解不开。
      </p>
    </>
  );
}
