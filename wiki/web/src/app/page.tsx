"use client";

import { CardGrid, CountFilter, date, EmptyState, ErrorBox, FileIcon, Highlight, Icon, ItemCard, ListToolbar, LoadMore, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Pagination, Spin, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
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
          {!open && <Tag>{t("project.private")}</Tag>}
          {project.archived && <Tag>{t("project.archived")}</Tag>}
          {project.status === "creating" && (project.error ? <Tag color="error">{t("project.createFailed")}</Tag> : <Tag color="processing">{t("project.creating")}</Tag>)}
          {project.status === "missing" && <Tag color="error">{t("project.unreachable")}</Tag>}
        </>
      }
      desc={project.description}
      href={fileHref(project.id)}
      muted={project.archived}
      foot={
        <span className={styles.foot}>
          <span>{t("project.fileCount", { count: project.files })}</span>
          <span>{t("project.updated", { time: date(project.changed_at) })}</span>
        </span>
      }
      actions={
        project.level === "OWNER" && (
          <Button type="text" size="small" icon={<Icon name="sliders" size={15} />} title={t("common.settings")} aria-label={t("project.settingsOf", { name: project.name })} onClick={onSettings} />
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
        {t("common.file")} <span className="wk-muted">{search.data?.pages[0]?.total}</span>
      </h3>
      {search.isLoadingError ? (
        <ErrorBox error={search.error} onRetry={() => void search.refetch()} />
      ) : search.isLoading ? (
        <Spin />
      ) : hits.length === 0 ? (
        <div className="wk-muted">{t("project.noFileMatch")}</div>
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
      {t("project.new")}
    </Button>
  );
  const nothing = !q && counts.data?.all === 0 && counts.data.archived === 0;

  return (
    <>
      <PageHead title="Wiki" extra={!nothing && create} />
      {!nothing && (
        <ListToolbar>
          <SearchInput value={typed} onChange={setTyped} width={300} placeholder={t("project.search")} aria-label={t("project.search")} />
          <CountFilter<Scope>
            value={scope}
            onChange={setScope}
            options={[
              { value: "all", label: t("common.all"), count: counts.data?.all },
              { value: "mine", label: t("project.mine"), count: counts.data?.mine },
              ...(counts.data?.archived ? [{ value: "archived" as const, label: t("project.archived"), count: counts.data.archived }] : []),
            ]}
          />
        </ListToolbar>
      )}
      {q && <h3 className="wk-h3">{t("common.project")}</h3>}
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
        <div className="wk-muted">{t("project.noMatch")}</div>
      ) : (
        <EmptyState action={nothing && create}>{scope === "mine" ? t("project.noneMine") : t("project.none")}</EmptyState>
      )}
      <div className="wk-pager">
        <Pagination {...pagination(total)} pageSize={PROJECTS_PER_PAGE} showTotal={(n) => t("project.total", { count: n })} />
      </div>
      {q && <FileHits q={q} />}
      {creating && <CreateDrawer onClose={() => setCreating(false)} />}
      {setting && <SettingsDrawer id={setting} onClose={() => setSetting(null)} />}
    </>
  );
}
