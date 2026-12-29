"use client";

import { AppIcon, uc } from "@atlas/ops-ui";
import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Skeleton, Tabs, Tag } from "antd";

import { t } from "@/i18n";
import { DataTypes } from "@/components/DataTypes";
import { Info } from "@/components/Info";
import { Menus } from "@/components/Menus";
import { Operations } from "@/components/Operations";
import { Roles } from "@/components/Roles";
import { useAppActions } from "@/components/useAppActions";

export default function AppPage() {
  const { id } = usePathParams("/apps/[id]");
  const actions = useAppActions();
  const q = useQuery({ queryKey: ["app", id], queryFn: () => uc.get(`/apps/${id}`) });
  const app = q.data;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  if (!app) return <Skeleton active />;
  const editable = actions.admin && !app.is_builtin;

  return (
    <>
      <PageHead
        back="/apps"
        icon={<AppIcon app={app} size={36} />}
        title={app.name}
        tags={
          <>
            <Tag>{app.is_platform ? t("common.builtIn") : t("app.external")}</Tag>
            {app.status === "disabled" && <Tag color="error">{t("common.disabled")}</Tag>}
          </>
        }
        extra={<RowActions items={actions.items(app)} />}
      />
      <Tabs
        items={[
          { key: "info", label: t("common.basicInfo"), children: <Info app={app} /> },
          { key: "ops", label: t("app.operations"), children: <Operations appId={id} editable={editable} removable={!app.is_platform} /> },
          { key: "menus", label: t("app.menus"), children: <Menus appId={id} editable={editable} /> },
          { key: "data", label: t("app.dataTypes"), children: <DataTypes appId={id} editable={editable} removable={!app.is_platform} /> },
          { key: "roles", label: t("app.builtInRoles"), children: <Roles app={app} admin={actions.admin} /> },
        ]}
      />
      {actions.element}
    </>
  );
}
