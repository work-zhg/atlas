"use client";

import { CardGrid, CountFilter, date, EmptyState, ErrorBox, Icon, ItemCard, ListToolbar, LoadMore, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Pagination, Spin, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { FileIcon, Highlight } from "@/components/bits";
import { CreateDrawer } from "@/components/CreateDrawer";
import { SettingsDrawer } from "@/components/SettingsDrawer";
import { PROJECTS_PER_PAGE, type Scope, useCounts, useMe, useProjects, useSearch } from "@/lib/hooks";
import { fileHref, folderOf, baseOf } from "@/lib/paths";
import type { Project } from "@/lib/types";

import styles from "./projects.module.css";

function ProjectCard({ project, q, onSettings }: { project: Project; q: string; onSettings: () => void }) {
  const open = project.visibility === "public";
  return (
    <ItemCard
      icon={<Icon name={open ? "book" : "lock"} size={18} />}
      title={<Highlight text={project.name} q={q} />}
      tags={
        <>
          {!open && <Tag>私有</Tag>}
          {project.archived && <Tag>已归档</Tag>}
          {project.status === "creating" && (project.error ? <Tag color="error">创建失败</Tag> : <Tag color="processing">创建中</Tag>)}
          {project.status === "missing" && <Tag color="error">仓库无法访问</Tag>}
        </>
      }
      desc={project.description}
      href={fileHref(project.id)}
      muted={project.archived}
      foot={
        <span className={styles.foot}>
          <span>{project.files} 个文件</span>
          <span>{date(project.changed_at)} 更新</span>
        </span>
      }
      actions={
        project.level === "OWNER" && (
          <Button type="text" size="small" icon={<Icon name="sliders" size={15} />} title="设置" aria-label={`${project.name}的设置`} onClick={onSettings} />
        )
      }
    />
  );
}

function FileHits({ q }: { q: string }) {
  const search = useSearch(q);
  const hits = search.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <h3 className="wk-h3">
        文件 <span className="wk-muted">{search.data?.pages[0]?.total}</span>
      </h3>
      {search.isLoadingError ? (
        <ErrorBox error={search.error} onRetry={() => void search.refetch()} />
      ) : search.isLoading ? (
        <Spin />
      ) : hits.length === 0 ? (
        <div className="wk-muted">没有符合条件的文件</div>
      ) : (
        <div className={styles.hits}>
          {hits.map((h) => (
            <Link key={`${h.project_id}/${h.path}`} href={fileHref(h.project_id, h.path)} className={styles.hit}>
              <span className="wk-row">
                <FileIcon kind={h.kind} path={h.path} />
                <b className="wk-cut">
                  <Highlight text={baseOf(h.path)} q={q} />
                </b>
                <span className="wk-sub wk-cut">{[h.project_name, folderOf(h.path)].filter(Boolean).join(" / ")}</span>
              </span>
              {h.snippet && (
                <span className={styles.snippet}>
                  <Highlight text={h.snippet} q={q} />
                </span>
              )}
            </Link>
          ))}
          <LoadMore query={search} />
        </div>
      )}
    </>
  );
}

export default function ProjectsPage() {
  const { data: me } = useMe();
  const counts = useCounts();
  const [scope, setScope] = useState<Scope>("all");
  const [typed, setTyped] = useState("");
  const [creating, setCreating] = useState(false);
  const [setting, setSetting] = useState<string | null>(null);
  const q = useDebounced(typed.trim(), 250);
  const { page, pagination } = usePaging(`${scope} ${q}`);
  const projects = useProjects(scope, q, page);
  const items = projects.data?.items ?? [];
  const total = projects.data?.total ?? 0;
  const create = me?.can_create && (
    <Button type="primary" icon={<Icon name="plus" size={15} />} onClick={() => setCreating(true)}>
      新建项目
    </Button>
  );
  const nothing = !q && counts.data?.all === 0 && counts.data.archived === 0;

  return (
    <>
      <PageHead title="Wiki" extra={!nothing && create} />
      {!nothing && (
        <ListToolbar>
          <SearchInput value={typed} onChange={setTyped} width={300} placeholder="搜索项目、文件内容" aria-label="搜索项目、文件内容" />
          <CountFilter<Scope>
            value={scope}
            onChange={setScope}
            options={[
              { value: "all", label: "全部", count: counts.data?.all },
              { value: "mine", label: "我参与的", count: counts.data?.mine },
              ...(counts.data?.archived ? [{ value: "archived" as const, label: "已归档", count: counts.data.archived }] : []),
            ]}
          />
        </ListToolbar>
      )}
      {q && <h3 className="wk-h3">项目</h3>}
      {projects.isLoadingError ? (
        <ErrorBox error={projects.error} onRetry={() => void projects.refetch()} />
      ) : projects.isLoading ? (
        <Spin style={{ display: "block", marginTop: 80 }} />
      ) : items.length > 0 ? (
        <CardGrid>
          {items.map((p) => (
            <ProjectCard key={p.id} project={p} q={q} onSettings={() => setSetting(p.id)} />
          ))}
        </CardGrid>
      ) : q ? (
        <div className="wk-muted">没有符合条件的项目</div>
      ) : (
        <EmptyState action={nothing && create}>{scope === "mine" ? "暂无参与的项目" : "暂无 Wiki 项目"}</EmptyState>
      )}
      <div className="wk-pager">
        <Pagination {...pagination(total)} pageSize={PROJECTS_PER_PAGE} showTotal={(n) => `共 ${n} 个`} />
      </div>
      {q && <FileHits q={q} />}
      {creating && <CreateDrawer onClose={() => setCreating(false)} />}
      {setting && <SettingsDrawer id={setting} onClose={() => setSetting(null)} />}
    </>
  );
}
