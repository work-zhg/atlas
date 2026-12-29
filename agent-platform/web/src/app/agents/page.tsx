"use client";

import { CardGrid, CountFilter, EmptyState, ErrorBox, errorText, Icon, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { byName } from "@atlas/web-core";
import { Alert, App as AntdApp, Button, Input, Modal, Select, Skeleton } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { t } from "@/i18n";
import { useAgents, useAgentTemplates, useCreateAgent, useDefaultAgent } from "@/api/agents";
import { useModels } from "@/api/meta";
import type { Agent } from "@/api/types";
import { PageFrame } from "@/components/PageFrame";
import { AgentCard } from "@/features/agents/AgentCard";
import styles from "@/features/agents/agents.module.css";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { type CliWhere, createBody, isCliTemplate } from "@/features/agents/templates";
import { can, useMe } from "@/lib/session";

type Scope = "all" | "mine" | "shared" | "digital";
type Sort = "recent" | "updated" | "name";

const time = (s?: string | null) => (s ? new Date(s).getTime() : 0);

function CreateModal({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const { message } = AntdApp.useApp();
  const createAgent = useCreateAgent();
  const modelsQ = useModels();
  const templatesQ = useAgentTemplates();
  const templates = templatesQ.data ?? [];
  const [name, setName] = useState("");
  const [tpl, setTpl] = useState("general");
  const [where, setWhere] = useState<CliWhere>("pod");
  const model = (modelsQ.data?.data ?? []).find((m) => m.is_available && m.selectable)?.model;
  const picked = templates.find((t) => t.id === tpl) ?? templates[0];
  const noModel = modelsQ.isSuccess && !model;

  return (
    <Modal
      open
      title={t("agent.create")}
      okText={t("common.create")}
      cancelText={t("common.cancel")}
      width={620}
      confirmLoading={createAgent.isPending}
      okButtonProps={{ disabled: !picked || !model }}
      onCancel={onClose}
      onOk={() =>
        picked &&
        model &&
        createAgent.mutate(createBody(picked, name.trim() || picked.name, model, where), {
          onSuccess: (a) => router.push(`/agents/${a.id}`),
          onError: (e) => message.error(errorText(e)),
        })
      }
    >
      {noModel && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 14 }}
          message={t("agent.noModels")}
          description={t("agent.noModelsHint")}
        />
      )}
      <div style={{ fontWeight: 600, marginBottom: 6 }}>{t("common.name")}</div>
      <Input value={name} onChange={(e) => setName(e.target.value)} placeholder={t("agent.nameExample")} maxLength={64} autoFocus />
      <div style={{ fontWeight: 600, margin: "16px 0 6px" }}>{t("agent.startFrom")}</div>
      {templatesQ.isPending && <Skeleton active paragraph={{ rows: 3 }} />}
      <ErrorBox error={templatesQ.error} onRetry={() => void templatesQ.refetch()} />
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        {templates.map((t) => (
          <div
            key={t.id}
            role="radio"
            aria-checked={tpl === t.id}
            tabIndex={0}
            className={styles.template}
            onClick={() => setTpl(t.id)}
            onKeyDown={(e) => e.key === "Enter" && setTpl(t.id)}
          >
            <span
              className={styles.avatar}
              style={{ width: 32, height: 32, fontSize: 13, background: t.id === "blank" ? "var(--line-2)" : avatarBackground(t.avatar_key) }}
            >
              {t.id === "blank" ? <Icon name="plus" size={15} /> : avatarLetter(t.name)}
            </span>
            <div>
              <b>{t.name}</b>
              <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{t.description}</div>
            </div>
          </div>
        ))}
      </div>
      {picked && isCliTemplate(picked) && (
        <>
          <div style={{ fontWeight: 600, margin: "16px 0 6px" }}>{t("agent.runsOn")}</div>
          <div style={{ display: "grid", gap: 8 }}>
            {(
              [
                ["pod", t("agent.sandbox"), t("agent.sandboxHint")],
                [
                  "device",
                  t("agent.ownComputer"),
                  t("agent.ownComputerHint"),
                ],
              ] as const
            ).map(([v, title, desc]) => (
              <div
                key={v}
                role="radio"
                aria-checked={where === v}
                tabIndex={0}
                className={styles.template}
                onClick={() => setWhere(v)}
                onKeyDown={(e) => e.key === "Enter" && setWhere(v)}
              >
                <Icon name={v === "device" ? "laptop" : "layers"} size={18} />
                <div>
                  <b>{title}</b>
                  <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{desc}</div>
                </div>
              </div>
            ))}
          </div>
          <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 6 }}>
            {t("agent.runsOnFixed")}
          </div>
        </>
      )}
    </Modal>
  );
}

function ProfileModal({ agent, onClose }: { agent: Agent; onClose: () => void }) {
  const router = useRouter();
  return (
    <Modal open footer={null} onCancel={onClose} width={460}>
      <div style={{ textAlign: "center", padding: "8px 8px 4px" }}>
        <span
          className={styles.avatar}
          style={{ width: 64, height: 64, fontSize: 26, borderRadius: 16, margin: "0 auto", background: avatarBackground(agent.avatar_key, agent.id) }}
        >
          {avatarLetter(agent.name)}
        </span>
        <h2 style={{ margin: "12px 0 2px", fontSize: 18 }}>{agent.name}</h2>
        <div style={{ fontSize: 13, color: "var(--fg-3)" }}>{agent.owner_name ? t("agent.createdBy", { name: agent.owner_name }) : t("agent.sharedWithMe")}</div>
        <p style={{ margin: "14px 0 18px", color: "var(--fg-2)" }}>{agent.description || t("common.noDescription")}</p>
        <Button
          type="primary"
          icon={<Icon name="chat" size={14} />}
          disabled={agent.status !== "enabled"}
          onClick={() => router.push(`/?agent=${agent.id}`)}
        >
          {t("agent.startChat")}
        </Button>
      </div>
    </Modal>
  );
}

function AgentsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: me } = useMe();
  const archivedView = params.get("view") === "archived";
  const [scope, setScope] = useState<Scope>("all");
  const [keyword, setKeyword] = useState("");
  const [sort, setSort] = useState<Sort>("recent");
  const [creating, setCreating] = useState(params.get("create") === "1");
  const [profile, setProfile] = useState<Agent>();

  const listQ = useAgents({ scope: scope === "mine" || scope === "shared" ? scope : undefined });
  const archivedQ = useAgents({ status: "archived" });
  const defaultQ = useDefaultAgent();
  const defaultId = defaultQ.data?.id;

  const agents = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    const rows = (archivedView ? archivedQ.data?.data : listQ.data?.data)?.filter(
      (a) => (archivedView ? a.status === "archived" : a.status !== "archived"),
    );
    const digital = (a: Agent) => a.auth_subject === "agent";
    const found = (rows ?? [])
      .filter((a) => archivedView || (scope === "digital" ? digital(a) : !digital(a) || a.id === defaultId))
      .filter((a) => !kw || `${a.name} ${a.description}`.toLowerCase().includes(kw));
    const by: Record<Sort, (a: Agent, b: Agent) => number> = {
      recent: (a, b) => time(b.last_used_at) - time(a.last_used_at) || time(b.updated_at) - time(a.updated_at),
      updated: (a, b) => time(b.updated_at) - time(a.updated_at),
      name: (a, b) => byName(a.name, b.name),
    };
    const sorted = [...found].sort(by[sort]);
    return [...sorted.filter((a) => a.id === defaultId), ...sorted.filter((a) => a.id !== defaultId)];
  }, [listQ.data, archivedQ.data, archivedView, keyword, sort, defaultId, scope]);

  const archivedCount = (archivedQ.data?.data ?? []).filter((a) => a.status === "archived").length;
  const shownQ = archivedView ? archivedQ : listQ;

  return (
    <PageFrame
      head={
        archivedView ? (
          <PageHead back="/agents" title={t("agent.archivedAgents")} />
        ) : (
          <>
            <PageHead
              title={t("common.agents")}
              extra={
                can(me, "agent:create") && (
                  <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
                    {t("agent.create")}
                  </Button>
                )
              }
            />
            <ListToolbar
              extra={
                <>
                  {archivedCount > 0 && (
                    <Button type="text" icon={<Icon name="archive" size={14} />} onClick={() => router.push("/agents?view=archived")}>
                      {t("agent.archivedCount", { count: archivedCount })}
                    </Button>
                  )}
                  <Select
                    style={{ width: 150 }}
                    value={sort}
                    onChange={setSort}
                    options={[
                      { value: "recent", label: t("agent.sortRecentlyUsed") },
                      { value: "updated", label: t("agent.sortRecentlyUpdated") },
                      { value: "name", label: t("common.name") },
                    ]}
                  />
                </>
              }
            >
              <SearchInput value={keyword} onChange={setKeyword} placeholder={t("agent.search")} />
              <CountFilter<Scope>
                value={scope}
                onChange={setScope}
                options={[
                  { value: "all", label: t("common.all") },
                  { value: "mine", label: t("agent.createdByMe") },
                  { value: "shared", label: t("agent.sharedWithMe") },
                  { value: "digital", label: t("common.digitalEmployees") },
                ]}
              />
            </ListToolbar>
          </>
        )
      }
    >
      {shownQ.isPending ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : shownQ.isLoadingError ? (
        <ErrorBox error={shownQ.error} onRetry={() => void shownQ.refetch()} />
      ) : agents.length === 0 ? (
        <EmptyState
          action={
            !keyword &&
            !archivedView &&
            can(me, "agent:create") && (
              <Button type="primary" onClick={() => setCreating(true)}>
                {t("agent.create")}
              </Button>
            )
          }
        >
          {keyword ? t("agent.noMatch") : archivedView ? t("agent.noArchived") : t("agent.empty")}
        </EmptyState>
      ) : (
        <CardGrid>
          {agents.map((a) => (
            <AgentCard
              key={a.id}
              agent={a}
              isDefault={a.id === defaultId}
              isAdmin={can(me, "settings:manage")}
              archivedView={archivedView}
              onProfile={setProfile}
            />
          ))}
        </CardGrid>
      )}

      {creating && <CreateModal onClose={() => setCreating(false)} />}
      {profile && <ProfileModal agent={profile} onClose={() => setProfile(undefined)} />}
    </PageFrame>
  );
}

export default function Page() {
  return (
    <Suspense>
      <AgentsPage />
    </Suspense>
  );
}
