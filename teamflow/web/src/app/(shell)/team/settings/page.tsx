"use client";

/** 团队 · 团队设置：基本信息、归档。只有团队管理员能看。
 *  ★ 通知渠道（企业微信 / 钉钉 / 邮件）后端还没实现，不放出来：能开却一条都不发，评审会被耽误 */
import { errorText, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { useCan, useCurrentTeam } from "@/lib/team";
import type { Team } from "@/lib/types";

export default function TeamSettings() {
  const { team, loading, error, retry } = useCurrentTeam();
  const can = useCan();
  if (loading) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title="你还不在任何团队里" /></div></Page>;
  if (!can.configTeam)
    return (
      <Page>
        <div className="card">
          <Empty icon="lock" title="团队设置只有团队管理员能看" />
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
      message.success("已保存");
    } catch (e) {
      message.error(errorText(e));
    }
  };
  const archive = () =>
    modal.confirm({
      title: `归档「${team.name}」？`,
      content: "归档后不能再发起流程，进行中的流程继续跑完。",
      okText: "归档",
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
      <PageHead title={`团队设置 · ${team.name}`} />
      <div className="card pad" style={{ marginBottom: 16 }}>
        <h2 style={{ marginBottom: 12 }}>基本信息</h2>
        <div className="col" style={{ gap: 12, maxWidth: 560 }}>
          <div>
            <div className="sm" style={{ marginBottom: 6 }}>团队名称</div>
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} />
          </div>
          <div>
            <div className="sm" style={{ marginBottom: 6 }}>说明</div>
            <Input.TextArea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} autoSize={{ minRows: 2 }} />
          </div>
          <div className="row">
            <span className="sp" />
            <Button type="primary" disabled={!name.trim()} onClick={() => void save()}>
              保存
            </Button>
          </div>
        </div>
      </div>
      <div className="card pad">
        <div className="row">
          <div className="grow">
            <h2>归档团队</h2>
            <div className="sm muted" style={{ marginTop: 4 }}>
              归档后不能再发起流程，进行中的流程继续跑完
            </div>
          </div>
          <Button danger icon={<Icon name="archive" size={14} />} onClick={archive}>
            归档
          </Button>
        </div>
      </div>
    </Page>
  );
}
