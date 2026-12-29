"use client";

import { CardGrid, errorText, ItemCard, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { ago } from "@/lib/format";
import { useTemplates } from "@/lib/queries";
import { useCan, useCurrentTeam } from "@/lib/team";

export default function TemplatesPage() {
  const { team, loading, error, retry } = useCurrentTeam();
  const can = useCan();
  const router = useRouter();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const list = useTemplates(team?.id);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");

  if (loading) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title={t("team.notInAny")} /></div></Page>;
  if (!can.configFlow)
    return (
      <Page>
        <div className="card">
          <Empty icon="lock" title={t("template.adminOnly")} />
        </div>
      </Page>
    );

  const create = async () => {
    try {
      const t = await api.post(`/teams/${team.id}/templates`, { name: name.trim() });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "templates"] });
      router.push(`/team/templates/${t.id}`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const rows = (list.data ?? []).filter((t) => t.status === "active");
  return (
    <Page>
      <PageHead
        title={t("template.title")}
        sub={t("template.about")}
        extra={
          <>
            <Button icon={<Icon name="grid" size={14} />} onClick={() => router.push("/market")}>
              {t("template.goMarket")}
            </Button>
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
              {t("template.blank")}
            </Button>
          </>
        }
      />
      {list.isPending ? (
        <Loading />
      ) : list.isLoadingError ? (
        <LoadError error={list.error} onRetry={() => void list.refetch()} />
      ) : !rows.length ? (
        <div className="card">
          <Empty icon="list" title={t("template.none")}>{t("template.noneNote")}</Empty>
        </div>
      ) : (
        <CardGrid>
          {rows.map((row) => (
            <ItemCard
              key={row.id}
              href={`/team/templates/${row.id}`}
              icon={
                <span className="ic2" style={{ background: "var(--primary)" }}>
                  <Icon name="share" size={16} />
                </span>
              }
              title={row.name}
              tags={row.origin && <Tag icon={<Icon name="grid" size={11} />}>{t("template.copiedFrom", { version: row.origin.version })}</Tag>}
              sub={row.latest_version_no ? t("template.versionUpdated", { version: row.latest_version_no, time: ago(row.updated_at) }) : t("template.notPublished")}
              desc={row.description ?? undefined}
              foot={row.summary && (row.summary.projects.length ? t("template.usedIn", { projects: row.summary.projects.join(t("common.listSeparator")) }) : t("template.unused"))}
              actions={row.summary?.has_form && <span className="rtag">{t("template.hasForm")}</span>}
            >
              {!!row.summary?.steps.length && <div className="sm">{row.summary.steps.join(" → ")}</div>}
            </ItemCard>
          ))}
        </CardGrid>
      )}
      <Modal open={creating} title={t("template.newBlank")} onCancel={() => setCreating(false)} onOk={() => void create()} okText={t("common.new")} okButtonProps={{ disabled: !name.trim() }}>
        <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} placeholder={t("template.nameHint")} />
        <div className="xs faint" style={{ marginTop: 6 }}>{t("template.blankNote")}</div>
      </Modal>
    </Page>
  );
}
