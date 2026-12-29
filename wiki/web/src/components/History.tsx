"use client";

import { dateTime, EmptyState, ErrorBox, Icon, LoadMore, PersonAvatar } from "@atlas/ui";
import { Button, Drawer, Segmented, Spin, Tag } from "antd";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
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
      {entry.edited_by && <span className="wk-sub">{t("history.onBehalf", { author: entry.author })}</span>}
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
  onReverted: () => void;
}

function Entry({ project, entry, undone, first, editable, onReverted }: EntryProps) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const revert = useRevert(project);
  const again = entry.reverts !== null;
  const undo = async () => {
    setBusy(true);
    if (await revert(entry.commit, again ? t("history.restored") : t("common.undone"))) onReverted();
    setBusy(false);
  };
  return (
    <div className={styles.entry}>
      <div className="wk-row">
        <b className="wk-grow">{entry.title}</b>
        {undone && <Tag>{t("common.undone")}</Tag>}
      </div>
      <div className={styles.meta}>
        <Author entry={entry} />
        <span>{dateTime(entry.at)}</span>
        {entry.local && <span>{t("history.local")}</span>}
        {entry.source && <span>{t("history.sources", { sources: entry.source })}</span>}
      </div>
      {open && <Changes project={project} commit={entry.commit} />}
      <div className="wk-row">
        <Button size="small" onClick={() => setOpen(!open)}>
          {open ? t("history.hideChanges") : t("history.showChanges")}
        </Button>
        {editable && !undone && !first && (
          <Button size="small" type="text" loading={busy} onClick={() => void undo()}>
            {again ? t("history.restore") : t("common.undo")}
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
      {total > files.length && <div className="wk-sub">{t("history.firstFiles", { total, count: files.length })}</div>}
    </div>
  );
}

interface HistoryDrawerProps {
  project: string;
  path: string;
  editable: boolean;
  onClose: () => void;
  onReverted: () => void;
}

export function HistoryDrawer({ project, path, editable, onClose, onReverted }: HistoryDrawerProps) {
  const [scope, setScope] = useState<"file" | "all">(path ? "file" : "all");
  const history = useHistory(project, scope === "file" ? path : null);
  const listed = useMemo(() => history.data?.pages.flatMap((p) => p.items) ?? [], [history.data]);
  const undone = useMemo(() => undoneIn(listed), [listed]);
  const oldest = history.hasNextPage ? undefined : listed.at(-1)?.commit;
  return (
    <Drawer open title={t("history.title")} width={680} onClose={onClose}>
      {path && (
        <Segmented
          style={{ marginBottom: 14 }}
          value={scope}
          onChange={setScope}
          options={[
            { value: "file", label: t("history.thisFile") },
            { value: "all", label: t("history.wholeProject") },
          ]}
        />
      )}
      {history.isLoadingError ? (
        <ErrorBox error={history.error} onRetry={() => void history.refetch()} />
      ) : history.isLoading ? (
        <Spin style={{ display: "block", marginTop: 60 }} />
      ) : listed.length === 0 ? (
        <EmptyState>{t("history.none")}</EmptyState>
      ) : (
        <div className={styles.entries}>
          {listed.map((e) => (
            <Entry
              key={e.commit}
              project={project}
              entry={e}
              undone={undone.has(e.commit)}
              first={scope === "all" && e.commit === oldest}
              editable={editable}
              onReverted={onReverted}
            />
          ))}
          <LoadMore query={history} />
        </div>
      )}
      {history.data && !editable && listed.length > 0 && (
        <div className={styles.hint}>
          <Icon name="info" size={13} /> {t("history.needWrite")}
        </div>
      )}
    </Drawer>
  );
}
