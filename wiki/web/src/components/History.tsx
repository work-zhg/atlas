"use client";

import { dateTime, EmptyState, ErrorBox, Icon, LoadMore, PersonAvatar } from "@atlas/ui";
import { Button, Drawer, Segmented, Spin, Tag } from "antd";
import { useEffect, useMemo, useRef, useState } from "react";

import { useRevert } from "@/lib/actions";
import { useDiff, useHistory } from "@/lib/hooks";
import type { History } from "@/lib/types";

import { DiffView } from "./DiffView";
import styles from "./history.module.css";

export function Author({ entry }: { entry: Pick<History, "author" | "edited_by"> }) {
  return (
    <span className={styles.author}>
      <PersonAvatar name={entry.edited_by ?? entry.author} size={22} digital={!!entry.edited_by} />
      {entry.edited_by ?? entry.author}
      {entry.edited_by && <span className="wk-sub">代 {entry.author}</span>}
    </span>
  );
}

function undoneIn(entries: History[]): Set<string> {
  const undone = new Set<string>();
  for (const e of entries) if (e.reverts && !undone.has(e.commit)) undone.add(e.reverts);
  return undone;
}

interface EntryProps {
  project: string;
  entry: History;
  undone: boolean;
  first: boolean;
  editable: boolean;
  opened?: boolean;
  onReverted: () => void;
}

function Entry({ project, entry, undone, first, editable, opened = false, onReverted }: EntryProps) {
  const [open, setOpen] = useState(opened);
  const [busy, setBusy] = useState(false);
  const revert = useRevert(project);
  const again = entry.reverts !== null;
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const entryBox = box.current;
    const scroller = opened ? entryBox?.closest(".ant-drawer-body") : null;
    if (entryBox && scroller) scroller.scrollTop += entryBox.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  }, [opened]);
  const undo = async () => {
    setBusy(true);
    if (await revert(entry.commit, again ? "已恢复" : "已撤销")) onReverted();
    setBusy(false);
  };
  return (
    <div className={styles.entry} ref={box}>
      <div className="wk-row">
        <b className="wk-grow">{entry.title}</b>
        {undone && <Tag>已撤销</Tag>}
      </div>
      <div className={styles.meta}>
        <Author entry={entry} />
        <span>{dateTime(entry.at)}</span>
        {entry.local && <span>本地</span>}
        {entry.source && <span>资料：{entry.source}</span>}
      </div>
      {open && <Changes project={project} commit={entry.commit} />}
      <div className="wk-row">
        <Button size="small" onClick={() => setOpen(!open)}>
          {open ? "收起改动" : "查看改动"}
        </Button>
        {editable && !undone && !first && (
          <Button size="small" type="text" loading={busy} onClick={() => void undo()}>
            {again ? "恢复" : "撤销"}
          </Button>
        )}
      </div>
    </div>
  );
}

function Changes({ project, commit }: { project: string; commit: string }) {
  const diff = useDiff(project, commit);
  if (diff.isLoadingError) return <ErrorBox error={diff.error} onRetry={() => void diff.refetch()} />;
  if (!diff.data) return <Spin size="small" />;
  const { files, total } = diff.data;
  return (
    <div>
      {files.map((f) => (
        <DiffView key={f.path} diff={f} />
      ))}
      {total > files.length && <div className="wk-sub">共 {total} 个文件，只显示前 {files.length} 个</div>}
    </div>
  );
}

interface HistoryDrawerProps {
  project: string;
  path: string;
  commit: string | null;
  editable: boolean;
  onClose: () => void;
  onReverted: () => void;
}

export function HistoryDrawer({ project, path, commit, editable, onClose, onReverted }: HistoryDrawerProps) {
  const [scope, setScope] = useState<"file" | "all">(commit || !path ? "all" : "file");
  const history = useHistory(project, scope === "file" ? path : null);
  const asked = useDiff(project, commit ?? "");
  const listed = useMemo(() => history.data?.pages.flatMap((p) => p.items) ?? [], [history.data]);
  const undone = useMemo(() => undoneIn(listed), [listed]);
  const missing = commit && scope === "all" && !history.isLoading && !listed.some((e) => e.commit === commit) ? asked.data?.commit : undefined;
  const entries = missing ? [missing, ...listed] : listed;
  const oldest = history.hasNextPage ? undefined : listed.at(-1)?.commit;
  return (
    <Drawer open title="修改记录" width={680} onClose={onClose}>
      {path && (
        <Segmented
          style={{ marginBottom: 14 }}
          value={scope}
          onChange={setScope}
          options={[
            { value: "file", label: "本文件" },
            { value: "all", label: "整个项目" },
          ]}
        />
      )}
      {history.isLoadingError ? (
        <ErrorBox error={history.error} onRetry={() => void history.refetch()} />
      ) : history.isLoading ? (
        <Spin style={{ display: "block", marginTop: 60 }} />
      ) : entries.length === 0 ? (
        <EmptyState>暂无修改记录</EmptyState>
      ) : (
        <div className={styles.entries}>
          {entries.map((e) => (
            <Entry
              key={e.commit}
              project={project}
              entry={e}
              undone={undone.has(e.commit)}
              first={scope === "all" && e.commit === oldest}
              editable={editable}
              opened={e.commit === commit}
              onReverted={onReverted}
            />
          ))}
          <LoadMore query={history} />
        </div>
      )}
      {history.data && !editable && listed.length > 0 && (
        <div className={styles.hint}>
          <Icon name="info" size={13} /> 需要读写权限才能撤销
        </div>
      )}
    </Drawer>
  );
}
