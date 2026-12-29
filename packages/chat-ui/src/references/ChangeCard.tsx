"use client";

import { errorText, FileIcon, Icon } from "@atlas/ui";
import { ApiError, baseOf } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Tag } from "antd";
import { useState } from "react";

import { usePageLink } from "./chat";
import { Marks } from "./Marks";
import styles from "./references.module.css";
import type { Change, ChangedFile, Changes, ReferenceSource } from "./source";
import { sourceKey } from "./useChanges";

const SHOWN = 3;

function Sample({ file }: { file: ChangedFile }) {
  const { change, old_path, label, sample } = file;
  const renamed = change === "renamed" && old_path && baseOf(old_path) !== baseOf(file.path);
  if (!renamed && !sample.length) return null;
  return (
    <span className={styles.sample}>
      {label && <b>{label}</b>}
      {sample.length === 0 && old_path && `原名称：${baseOf(old_path)}`}
      {sample.map(({ op, text }, i) => (op === "-" ? <del key={i}>{text}</del> : op === "+" ? <ins key={i}>{text}</ins> : <span key={i}>{text}</span>))}
    </span>
  );
}

interface Later {
  title: string;
  author: string;
}

function useUndo(source: ReferenceSource, project: string) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const undo = async (commit: string, done: string) => {
    setBusy(true);
    try {
      await source.revert(project, commit);
      await qc.invalidateQueries({ queryKey: sourceKey(source) });
      message.success(done);
    } catch (e) {
      const later = e instanceof ApiError ? (e.details.blocked_by as Later[] | undefined) : undefined;
      if (later?.length)
        modal.warning({
          title: errorText(e),
          content: (
            <ul className={styles.later}>
              {later.map((x, i) => (
                <li key={i}>
                  {x.title}（{x.author}）
                </li>
              ))}
            </ul>
          ),
        });
      else message.error(errorText(e));
    }
    setBusy(false);
  };
  return { busy, undo };
}

interface Props {
  source: ReferenceSource;
  project: Changes["projects"][number];
  change: Change;
}

export function ChangeCard({ source, project, change }: Props) {
  const pageLink = usePageLink();
  const { busy, undo } = useUndo(source, project.id);
  const [all, setAll] = useState(false);
  const { commit, undone_by: undoneBy, reverts, files, total } = change;
  const restore = undoneBy ?? (reverts ? commit : null);
  const shown = all || files.length <= SHOWN + 1 ? files : files.slice(0, SHOWN);
  return (
    <section className={styles.card} aria-label={`「${project.name}」的改动`}>
      <div className={styles.cardHead}>
        <Icon name={source.icon} size={14} />
        <b>{project.name}</b>
        <Tag color={undoneBy ? undefined : "success"}>{undoneBy ? (reverts ? "已恢复" : "已撤销") : "已保存"}</Tag>
        {project.editable && !(undoneBy && reverts) && (
          <Button size="small" type="text" loading={busy} onClick={() => void (restore ? undo(restore, "已恢复") : undo(commit, "已撤销"))}>
            {restore ? "恢复" : "撤销"}
          </Button>
        )}
      </div>
      {shown.map((file) => (
        <a key={file.path} className={styles.changed} data-undone={undoneBy !== null || undefined} {...pageLink(source.link(project.id, file.path, commit))} title={`在 ${source.name} 中查看 ${file.path}`}>
          <span className={styles.changedFile}>
            <FileIcon kind={file.kind} path={file.path} size={16} />
            <span className={styles.cut}>{baseOf(file.path)}</span>
            <Marks file={file} />
            <Icon name="external" size={13} />
          </span>
          <Sample file={file} />
        </a>
      ))}
      {shown.length < files.length ? (
        <button type="button" className={styles.cardMore} onClick={() => setAll(true)}>
          显示全部 {total} 个文件
        </button>
      ) : (
        total > files.length && (
          <a className={styles.cardMore} {...pageLink(source.link(project.id, files[0]?.path, commit))}>
            共 {total} 个文件，在 {source.name} 中查看其他文件
          </a>
        )
      )}
    </section>
  );
}

export function HiddenCard() {
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <Icon name="lock" size={14} />
        <span className={styles.faint}>没有权限查看该项目的改动</span>
      </div>
    </section>
  );
}
