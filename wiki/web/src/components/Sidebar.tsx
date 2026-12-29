"use client";

import { ErrorBox, FileIcon, Highlight, Icon, LoadMore, SearchInput, useDebounced } from "@atlas/ui";
import { type Folder, folderTree } from "@atlas/web-core";
import { Button, Dropdown, Spin, type MenuProps } from "antd";
import Link from "next/link";
import { type ReactNode, useMemo, useState } from "react";

import { useProjects, useSearch } from "@/lib/hooks";
import { baseOf, fileHref } from "@/lib/paths";
import type { Project, Tree, WikiFile } from "@/lib/types";

import styles from "./reader.module.css";

const OPEN_ALL_BELOW = 30;
const INDENT_PX = 15;
const pad = (depth: number) => ({ paddingLeft: 8 + depth * INDENT_PX });

function ProjectSwitch({ project }: { project: Project }) {
  const [open, setOpen] = useState(false);
  const projects = useProjects("all", "", 1);
  const items: MenuProps["items"] = [
    { key: "all", icon: <Icon name="grid" size={14} />, label: <Link href="/">全部项目</Link> },
    { type: "divider" },
    ...(projects.data?.items ?? []).map((p) => ({
      key: p.id,
      icon: <Icon name={p.visibility === "public" ? "book" : "lock"} size={14} />,
      label: <Link href={fileHref(p.id)}>{p.name}</Link>,
    })),
  ];
  return (
    <Dropdown trigger={["click"]} open={open} onOpenChange={setOpen} menu={{ items, selectedKeys: [project.id], onClick: () => setOpen(false), className: styles.projects }}>
      <button type="button" className={styles.project} aria-label="切换项目">
        <span className="wk-cut">{project.name}</span>
        {project.visibility === "private" && <Icon name="lock" size={13} />}
        <Icon name="down" size={14} />
      </button>
    </Dropdown>
  );
}

function Leaf({ project, file, current, depth }: { project: string; file: WikiFile; current: string; depth: number }) {
  const on = file.path === current;
  return (
    <Link href={fileHref(project, file.path)} className={styles.node} style={pad(depth)} aria-current={on ? "page" : undefined} title={baseOf(file.path)}>
      <FileIcon kind={file.kind} path={file.path} />
      <span className="wk-cut">{baseOf(file.path)}</span>
    </Link>
  );
}

interface BranchProps {
  project: string;
  folder: Folder<WikiFile>;
  current: string;
  depth: number;
  isOpen: (path: string) => boolean;
  onToggle: (path: string) => void;
}

function Branch({ folder, depth, ...rest }: BranchProps) {
  return (
    <>
      {folder.folders.map((f) => {
        const open = rest.isOpen(f.path);
        return (
          <div key={f.path}>
            <button type="button" className={styles.node} style={pad(depth)} aria-expanded={open} title={f.name} onClick={() => rest.onToggle(f.path)}>
              <span className={styles.arrow}>
                <Icon name="right" size={14} />
              </span>
              <span className="wk-cut">{f.name}</span>
            </button>
            {open && <Branch folder={f} depth={depth + 1} {...rest} />}
          </div>
        );
      })}
      {folder.files.map((f) => (
        <Leaf key={f.path} project={rest.project} file={f} current={rest.current} depth={depth} />
      ))}
    </>
  );
}

function Hits({ project, q }: { project: string; q: string }) {
  const search = useSearch(q, project, 30);
  if (search.isLoadingError) return <ErrorBox error={search.error} onRetry={() => void search.refetch()} />;
  if (search.isLoading) return <Spin style={{ display: "block", margin: "40px auto" }} />;
  const hits = search.data?.pages.flatMap((p) => p.items) ?? [];
  const indexing = search.data?.pages.at(-1)?.indexing;
  if (!hits.length) return <div className={styles.nothing}>{indexing ? "正在建立搜索，请稍后再试" : "没有符合条件的文件"}</div>;
  return (
    <>
      {indexing && <div className={styles.nothing}>正在建立搜索，结果不完整</div>}
      {hits.map((h) => (
        <Link key={h.path} href={fileHref(project, h.path)} className={styles.hit}>
          <span className="wk-row">
            <FileIcon kind={h.kind} path={h.path} />
            <b className="wk-cut">
              <Highlight text={baseOf(h.path)} q={q} />
            </b>
          </span>
          {h.snippet && (
            <span className={styles.snippet}>
              <Highlight text={h.snippet} q={q} />
            </span>
          )}
        </Link>
      ))}
      <LoadMore query={search} />
    </>
  );
}

interface SidebarProps {
  project: Project;
  settings: ReactNode;
  tree: Tree | undefined;
  current: string;
  onNewChat: () => void;
  onUpload: () => void;
}

export function Sidebar({ project, settings, tree, current, onNewChat, onUpload }: SidebarProps) {
  const [typed, setTyped] = useState("");
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const q = useDebounced(typed.trim(), 250);
  const files = tree?.files;
  const { home, root } = useMemo(() => {
    const all = files ?? [];
    const first = all.find((f) => f.path === tree?.home);
    return { home: first, root: folderTree(all.filter((f) => f !== first)) };
  }, [files, tree?.home]);
  const isOpen = (path: string) => toggled[path] ?? (current.startsWith(`${path}/`) || (files?.length ?? 0) < OPEN_ALL_BELOW);
  return (
    <>
      <div className={styles.siderTop}>
        <div className="wk-row">
          <ProjectSwitch project={project} />
          {settings}
        </div>
        <SearchInput value={typed} onChange={setTyped} width="100%" placeholder="搜索文件" aria-label="搜索文件" />
      </div>
      <nav className={styles.tree} aria-label="文件目录">
        {q ? (
          <Hits project={project.id} q={q} />
        ) : (
          <>
            <div className={styles.treeHead}>
              文件
              {tree?.edit.allowed && (
                <Dropdown
                  trigger={["click"]}
                  menu={{
                    items: [
                      { key: "chat", icon: <Icon name="spark" size={14} />, label: "在对话中新建", onClick: onNewChat },
                      { key: "upload", icon: <Icon name="upload" size={14} />, label: "上传文件", onClick: onUpload },
                    ],
                  }}
                >
                  <Button type="text" size="small" icon={<Icon name="plus" size={15} />} aria-label="新建或上传" title="新建或上传" />
                </Dropdown>
              )}
            </div>
            {home && <Leaf project={project.id} file={home} current={current} depth={0} />}
            <Branch project={project.id} folder={root} current={current} depth={0} isOpen={isOpen} onToggle={(path) => setToggled((t) => ({ ...t, [path]: !isOpen(path) }))} />
          </>
        )}
      </nav>
    </>
  );
}
