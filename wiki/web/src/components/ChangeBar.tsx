"use client";

import { dateTime, Icon } from "@atlas/ui";
import { Button, Segmented, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { useRevert } from "@/lib/actions";
import { useStanding } from "@/lib/hooks";
import { fileHref } from "@/lib/paths";
import type { Diff } from "@/lib/types";

import { Author } from "./History";
import styles from "./history.module.css";

export type ReadingMode = "change" | "page";

interface ChangeBarProps {
  project: string;
  diff: Diff;
  path: string;
  mode: ReadingMode;
  onMode?: (mode: ReadingMode) => void;
  editable: boolean;
}

function Step({ to, name, icon }: { to: string | undefined; name: string; icon: "left" | "right" }) {
  const button = <Button type="text" size="small" disabled={!to} icon={<Icon name={icon} size={14} />} aria-label={name} title={name} />;
  return to ? <Link href={to}>{button}</Link> : button;
}

export function ChangeBar({ project, diff, path, mode, onMode, editable }: ChangeBarProps) {
  const { commit: entry, parent, files, total } = diff;
  const standing = useStanding(project, entry.commit);
  const revert = useRevert(project);
  const [busy, setBusy] = useState(false);
  const undoneBy = standing.data?.undone_by ?? null;
  const restore = undoneBy ?? (entry.reverts ? entry.commit : null);
  const at = files.findIndex((f) => f.path === path);
  const hrefOf = (n: number) => files[n] && fileHref(project, files[n].path, entry.commit);
  const flip = async () => {
    setBusy(true);
    await revert(restore ?? entry.commit, restore ? "已恢复" : "已撤销");
    setBusy(false);
  };
  return (
    <div className={styles.bar}>
      <div className={styles.what}>
        <div className="wk-row">
          <b className="wk-cut" title={entry.title}>
            {entry.title}
          </b>
          {undoneBy && <Tag>{entry.reverts ? "已恢复" : "已撤销"}</Tag>}
        </div>
        <div className={styles.meta}>
          <Author entry={entry} />
          <span>{dateTime(entry.at)}</span>
          {entry.source && <span>资料：{entry.source}</span>}
        </div>
      </div>
      {total > 1 && (
        <span className={styles.pager}>
          <Step to={hrefOf(at - 1)} name="上一个文件" icon="left" />
          {at + 1} / {total} 个文件
          <Step to={hrefOf(at + 1)} name="下一个文件" icon="right" />
        </span>
      )}
      {onMode && (
        <Segmented
          value={mode}
          onChange={onMode}
          options={[
            { value: "page", label: "内容" },
            { value: "change", label: "改动" },
          ]}
        />
      )}
      {editable && parent && standing.data && !(undoneBy && entry.reverts) && (
        <Button size="small" type="text" loading={busy} onClick={() => void flip()}>
          {restore ? "恢复" : "撤销"}
        </Button>
      )}
    </div>
  );
}
