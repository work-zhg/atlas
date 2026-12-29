"use client";

import { CountFilter, DataTable, Icon, ListToolbar, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { Alert, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { roleOf } from "@/lib/format";
import { useCurrentInstance } from "@/lib/session";
import type { Project, ProjectKind } from "@/lib/types";

const PROJECTS_PAGE = 50;

export default function ProjectsPageView() {
  const router = useRouter();
  const { instance } = useCurrentInstance();
  const [kind, setKind] = useState<ProjectKind>("project");
  const [q, setQ] = useState("");
  const search = useDebounced(q.trim(), 300);
  const iid = instance?.instance_uuid;
  const { page, openEnded } = usePaging(`${iid} ${kind} ${search}`);

  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ["projects", iid, kind, search, page],
    queryFn: () => api.get(`/instances/${iid}/projects`, { kind, q: search, page }),
    enabled: !!iid,
  });

  if (!instance) return null;
  const admin = atLeast(instance.level, "READ");
  const manageRole = roleOf(instance.roles, instance.manage_role);
  const items = data?.items ?? [];

  return (
    <>
      <PageHead
        title={t("common.projects")}
        sub={
          admin
            ? t("project.titleOn", { name: instance.name, groups: instance.kind === "gitlab" ? t("project.andGroups") : "" })
            : t("project.about", { instance: instance.name, role: manageRole?.name ?? instance.manage_role })
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("project.search")} value={q} onChange={setQ} />
        {instance.kind === "gitlab" && (
          <CountFilter<ProjectKind>
            value={kind}
            onChange={setKind}
            options={[
              { value: "project", label: t("common.project") },
              { value: "group", label: t("project.group") },
            ]}
          />
        )}
      </ListToolbar>
      {data?.notice && <Alert type="info" showIcon message={data.notice} style={{ marginBottom: 12 }} />}
      <DataTable<Project>
        rowKey={(p) => `${p.kind}:${p.id}`}
        loading={isFetching}
        error={error}
        onRetry={() => void refetch()}
        pagination={openEnded(data?.has_more, PROJECTS_PAGE)}
        dataSource={items}
        onOpen={(p) => router.push(`/i/${instance.instance_uuid}/projects/${p.kind === "group" ? "groups" : "projects"}/${p.id}`)}
        empty={admin || search
            ? t("project.noMatch")
            : t("project.noneManaged", { name: instance.name, kind: instance.kind_title })}
        columns={[
          {
            title: kind === "group" ? t("project.group") : t("common.project"),
            render: (_, p) => (
              <div className="cr-row">
                <Icon name={p.kind === "group" ? "folder" : "book"} style={{ color: "var(--fg-3)" }} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 550 }}>
                    {p.path}
                    {p.kind === "group" && (
                      <Tag style={{ marginLeft: 6 }} bordered={false}>
                        {t("project.group")}
                      </Tag>
                    )}
                  </div>
                  {p.description && <div className="cr-xs cr-muted">{p.description}</div>}
                </div>
              </div>
            ),
          },
        ]}
      />
    </>
  );
}
