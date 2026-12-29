"use client";

import { errorText, Icon, ItemCard, RowActions } from "@atlas/ui";
import { App as AntdApp, Button, Tag, Tooltip } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import { useCreateAgent, useSetAgentStatus, useSetDefaultAgent } from "@/api/agents";
import type { Agent } from "@/api/types";
import { http } from "@/lib/http";
import { relativeTime } from "@/lib/format";

import styles from "./agents.module.css";
import { avatarBackground, avatarLetter } from "./avatar";
import { newSlug } from "./templates";

export function canEditAgent(a: Pick<Agent, "my_level" | "auth_subject">): boolean {
  return a.my_level === "OWNER" || (a.my_level === "WRITE" && a.auth_subject === "user");
}

export function AgentCard({
  agent,
  isDefault,
  isAdmin,
  archivedView,
  onProfile,
}: {
  agent: Agent;
  isDefault: boolean;
  isAdmin: boolean;
  archivedView?: boolean;
  onProfile: (a: Agent) => void;
}) {
  const router = useRouter();
  const { message, modal } = AntdApp.useApp();
  const setStatus = useSetAgentStatus(agent.id);
  const setDefault = useSetDefaultAgent();
  const createAgent = useCreateAgent();
  const editable = canEditAgent(agent);
  const owner = agent.my_level === "OWNER";
  const who = agent.mine ? t("agent.createdByMe") : (agent.owner_name ?? t("agent.sharedWithMe"));

  const duplicate = async () => {
    try {
      const src = await http.get(`/v1/agents/${agent.id}`);
      const copy = await createAgent.mutateAsync({
        slug: newSlug("agent"),
        name: t("agent.copyName", { name: agent.name }),
        description: agent.description,
        avatar_key: agent.avatar_key,
        spec: src.spec as never,
        auth_subject: "user",
      });
      message.success(t("agent.duplicated"));
      router.push(`/agents/${copy.id}`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const archive = () =>
    modal.confirm({
      title: t("common.confirmArchive", { name: agent.name }),
      content: t("agent.archiveHint"),
      okText: t("common.archive"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () => setStatus.mutateAsync("archived").then(() => message.success(t("agent.archived"))),
    });

  const makeDefault = () =>
    setDefault.mutate(agent.id, {
      onSuccess: () => message.success(t("agent.madeDefault")),
      onError: (e) => message.error(errorText(e)),
    });

  const open = () => (editable ? router.push(`/agents/${agent.id}`) : onProfile(agent));
  return (
    <ItemCard
      icon={
        <span className={styles.avatar} style={{ background: avatarBackground(agent.avatar_key, agent.id) }} aria-hidden="true">
          {avatarLetter(agent.name)}
        </span>
      }
      title={agent.name}
      tags={
        <>
          {isDefault && <Tag color="processing">{t("agent.default")}</Tag>}
          {agent.status === "draft" && <Tag color="warning">{t("common.draft")}</Tag>}
          {agent.kind === "cli" && <Tag color="blue">Claude Code</Tag>}
          {agent.placement === "device" && (
            <Tag color="green" title={t("agent.localHint")}>
              {t("agent.local")}
            </Tag>
          )}
        </>
      }
      sub={who}
      desc={agent.description || t("common.noDescription")}
      onOpen={archivedView ? undefined : open}
      foot={
        archivedView ? (
          t("agent.archivedAt", { time: relativeTime(agent.updated_at) })
        ) : (
          <>
            <Icon name="clock" size={13} />
            {agent.last_used_at ? t("agent.lastUsed", { time: relativeTime(agent.last_used_at) }) : t("agent.neverUsed")}
          </>
        )
      }
      actions={
        archivedView ? (
          owner && (
            <Button
              size="small"
              loading={setStatus.isPending}
              onClick={() => setStatus.mutate("enabled", { onSuccess: () => message.success(t("agent.restored")) })}
            >
              {t("memoryOp.restore")}
            </Button>
          )
        ) : (
          <>
            <Tooltip title={agent.status === "draft" ? t("agent.publishFirst") : undefined}>
              <Button
                size="small"
                type="primary"
                icon={<Icon name="chat" size={13} />}
                disabled={agent.status !== "enabled"}
                onClick={() => router.push(`/?agent=${agent.id}`)}
              >
                {t("agent.chat")}
              </Button>
            </Tooltip>
            <RowActions
              items={[
                editable && { key: "edit", label: t("common.edit"), onClick: () => router.push(`/agents/${agent.id}`) },
                { key: "dup", label: t("agent.duplicate"), onClick: () => void duplicate() },
                isAdmin && agent.status === "enabled" && !isDefault && { key: "default", label: t("agent.makeDefault"), onClick: makeDefault },
                owner && { key: "archive", label: t("common.archive"), danger: true, onClick: archive },
              ]}
            />
          </>
        )
      }
    />
  );
}
