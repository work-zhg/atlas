"use client";

import { usePathParams } from "@atlas/site";
import { useQueryClient } from "@tanstack/react-query";
import { Tag } from "antd";
import { useRef, useState } from "react";

import { t } from "@/i18n";
import { TemplateEditor } from "@/components/TemplateEditor";
import { Icon, LoadError, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useTemplate } from "@/lib/queries";
import { useFollowTeam } from "@/lib/team";
import type { Structure } from "@/lib/types";

export default function TeamTemplateEditor() {
  const { id } = usePathParams("/team/templates/[id]");
  const qc = useQueryClient();
  const one = useTemplate(id, { fresh: true });
  useFollowTeam(one.data?.team_id);
  const rev = useRef<number | null>(null);
  const [edited, setEdited] = useState(false);

  if (one.isLoadingError) return <LoadError error={one.error} onRetry={() => void one.refetch()} />;
  if (!one.data?.draft) return <Loading />;
  const tpl = one.data;
  const draft = tpl.draft!;
  if (rev.current === null) rev.current = draft.rev;

  const save = async (structure: Structure) => {
    const r = await api.put(`/templates/${id}/draft`, { structure, rev: rev.current ?? draft.rev });
    rev.current = r.rev;
    return r;
  };
  const takeNewer = () => {
    if (draft.rev <= (rev.current ?? draft.rev)) return null;
    rev.current = draft.rev;
    setEdited(false);
    return draft.structure;
  };
  const publish = async (note: string) => {
    await api.post(`/templates/${id}/publish`, { note: note || null, rev: rev.current });
    await qc.invalidateQueries({ queryKey: ["template", id] });
    await qc.invalidateQueries({ queryKey: ["team", tpl.team_id, "templates"] });
  };

  return (
    <TemplateEditor
      key={tpl.id}
      title={tpl.name}
      backHref="/team/templates"
      structure={draft.structure}
      nextVersion={tpl.latest_version_no + 1}
      save={save}
      publish={publish}
      roleHint={t("template.rolesNote")}
      publishHint={t("template.publishNote")}
      onEdit={() => setEdited(true)}
      takeNewer={takeNewer}
      tags={
        <>
          {tpl.latest_version_no > 0 && <Tag>{t("template.publishedVersion", { version: tpl.latest_version_no })}</Tag>}
          {(draft.changed || edited) && <Tag color="warning">{tpl.latest_version_no > 0 ? t("template.hasChanges") : t("template.notPublished")}</Tag>}
          {tpl.origin && <Tag icon={<Icon name="grid" size={11} />}>{t("template.copiedFrom", { version: tpl.origin.version })}</Tag>}
        </>
      }
    />
  );
}
