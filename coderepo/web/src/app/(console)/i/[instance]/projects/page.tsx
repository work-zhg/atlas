"use client";

/**
 * 项目：实例只读以上看实例上的全部项目（用实例的搜索和分页）；其他人看「我能管成员的项目」，
 * 由实例按他的身份筛（GitLab 用 sudo）。每次打开都现取，不缓存；也不显示成员数这类跨项目汇总。
 */
import { CountFilter, DataTable, ListToolbar, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import { roleOf } from "@/lib/format";
import { atLeast, useCurrentInstance } from "@/lib/session";
import type { Project, ProjectKind, ProjectsPage } from "@/lib/types";

/** 一页多少个由后端定（代码托管实例的接口一次最多 50） */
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
    queryFn: () => api.get<ProjectsPage>(`/instances/${iid}/projects`, { kind, q: search, page }),
    enabled: !!iid,
  });

  if (!instance) return null;
  const admin = atLeast(instance.level, "READ");
  const manageRole = roleOf(instance.roles, instance.manage_role);
  const items = data?.items ?? [];

  return (
    <>
      <PageHead
        title="项目"
        sub={
          admin
            ? `${instance.name} 上的项目${instance.kind === "gitlab" ? "和群组" : ""}`
            : `你能管理成员的项目（你在 ${instance.name} 上是${manageRole?.name ?? instance.manage_role}以上的）`
        }
      />
      <ListToolbar>
        <SearchInput placeholder="搜索项目路径" value={q} onChange={setQ} />
        {instance.kind === "gitlab" && (
          <CountFilter<ProjectKind>
            value={kind}
            onChange={setKind}
            options={[
              { value: "project", label: "项目" },
              { value: "group", label: "群组" },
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
            ? "没有找到项目"
            : `你在 ${instance.name} 上没有能管理成员的项目。要看自己有哪些项目，到 ${instance.kind_title} 上看`}
        columns={[
          {
            title: kind === "group" ? "群组" : "项目",
            render: (_, p) => (
              <div className="cr-row">
                <Icon name={p.kind === "group" ? "folder" : "repo"} style={{ color: "var(--fg-3)" }} />
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 550 }}>
                    {p.path}
                    {p.kind === "group" && (
                      <Tag style={{ marginLeft: 6 }} bordered={false}>
                        群组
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
