"use client";

import { errorText, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { useCan, useCurrentTeam } from "@/lib/team";
import type { Team } from "@/lib/types";

export default function TeamSettings() {
  const { team, loading, error, retry } = useCurrentTeam();
  const can = useCan();
  if (loading) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title={t("team.notInAny")} /></div></Page>;
  if (!can.configTeam)
    return (
      <Page>
        <div className="card">
          <Empty icon="lock" title={t("team.settingsAdminOnly")} />
        </div>
      </Page>
    );
  return <Settings key={team.id} team={team} />;
}

function Settings({ team }: { team: Team }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const [name, setName] = useState(team.name);
  const [desc, setDesc] = useState(team.description ?? "");

  const save = async () => {
    try {
      await api.patch(`/teams/${team.id}`, { name: name.trim(), description: desc.trim(), version: team.version });
      await qc.invalidateQueries({ queryKey: ["teams"] });
      message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
  };
  const archive = () =>
    modal.confirm({
      title: t("common.confirmArchive", { name: team.name }),
      content: t("team.archiveEffect"),
      okText: t("common.archive"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.post(`/teams/${team.id}/archive`, { archived: true });
          await qc.invalidateQueries({ queryKey: ["teams"] });
          router.push("/projects");
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <Page narrow>
      <PageHead title={t("team.settingsTitle", { name: team.name })} />
      <div className="card pad" style={{ marginBottom: 16 }}>
        <h2 style={{ marginBottom: 12 }}>{t("common.basicInfo")}</h2>
        <div className="col" style={{ gap: 12, maxWidth: 560 }}>
          <div>
            <div className="sm" style={{ marginBottom: 6 }}>{t("team.name")}</div>
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} />
          </div>
          <div>
            <div className="sm" style={{ marginBottom: 6 }}>{t("common.notes")}</div>
            <Input.TextArea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} autoSize={{ minRows: 2 }} />
          </div>
          <div className="row">
            <span className="sp" />
            <Button type="primary" disabled={!name.trim()} onClick={() => void save()}>
              {t("common.save")}
            </Button>
          </div>
        </div>
      </div>
      <div className="card pad">
        <div className="row">
          <div className="grow">
            <h2>{t("team.archive")}</h2>
            <div className="sm muted" style={{ marginTop: 4 }}>
              {t("team.archiveNote")}
            </div>
          </div>
          <Button danger icon={<Icon name="archive" size={14} />} onClick={archive}>
            {t("common.archive")}
          </Button>
        </div>
      </div>
    </Page>
  );
}
