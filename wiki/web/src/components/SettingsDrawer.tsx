"use client";

import { copyText, errorText, ErrorBox, Icon } from "@atlas/ui";
import { useMutation } from "@tanstack/react-query";
import { Alert, App, Button, Drawer, Form, Space, Spin, Tabs } from "antd";

import { t } from "@/i18n";
import { useRemoveProject } from "@/lib/actions";
import { api } from "@/lib/api";
import { useClone, useProject, useRefresh } from "@/lib/hooks";
import type { Project } from "@/lib/types";

import { MembersPanel } from "./MembersPanel";
import { ProjectFieldItems, type ProjectFields } from "./ProjectForm";
import styles from "./settings.module.css";

const WIDTH = 640;

function RepoAddress({ id }: { id: string }) {
  const { message } = App.useApp();
  const clone = useClone(id);
  if (clone.isLoadingError) return <ErrorBox error={clone.error} onRetry={() => void clone.refetch()} />;
  const url = clone.data?.clone_url;
  return (
    <div className={styles.repo}>
      <Icon name="git" size={14} />
      <span className="wk-cut wk-grow">{url}</span>
      <Button
        type="text"
        size="small"
        aria-label={t("repo.copyUrl")}
        disabled={!url}
        icon={<Icon name="copy" size={14} />}
        onClick={async () => {
          if (url && (await copyText(url))) message.success(t("common.copied"));
        }}
      />
    </div>
  );
}

function BasePanel({ project, onClose }: { project: Project; onClose: () => void }) {
  const { message, modal } = App.useApp();
  const refresh = useRefresh(project.id);
  const [form] = Form.useForm<ProjectFields>();
  const visibility = Form.useWatch("visibility", form);
  const save = useMutation({
    mutationFn: (fields: ProjectFields) => api.patch(`/projects/${project.id}`, fields),
    onSuccess: async () => {
      await refresh();
      message.success(t("common.saved"));
      onClose();
    },
    onError: (e) => message.error(errorText(e)),
  });
  const run = async (action: () => Promise<unknown>, done: string) => {
    try {
      await action();
      await refresh();
      message.success(done);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  const archive = () =>
    modal.confirm({
      title: t("common.confirmArchive", { name: project.name }),
      content: t("project.archiveEffect"),
      okText: t("common.archive"),
      okButtonProps: { danger: true },
      onOk: () => run(() => api.post(`/projects/${project.id}/archive`, { archived: true }), t("project.archived")),
    });
  const remove = useRemoveProject(project);
  return (
    <>
      <Form form={form} layout="vertical" initialValues={project} disabled={project.archived} onFinish={(fields) => save.mutate(fields)}>
        <ProjectFieldItems />
        {visibility === "public" && project.visibility === "private" && (
          <Alert type="info" showIcon style={{ marginBottom: 20 }} message={t("project.publicEffect")} />
        )}
      </Form>
      <div className={styles.label}>{t("repo.git")}</div>
      <RepoAddress id={project.id} />
      <div className={styles.label}>{t("common.archive")}</div>
      {project.archived ? (
        <Button onClick={() => void run(() => api.post(`/projects/${project.id}/archive`, { archived: false }), t("project.unarchived"))}>{t("project.unarchive")}</Button>
      ) : (
        <Space>
          <Button danger onClick={archive}>
            {t("project.archive")}
          </Button>
          <span className="wk-sub">{t("project.archiveNote")}</span>
        </Space>
      )}
      {project.removable && (
        <>
          <div className={styles.label}>{t("common.remove")}</div>
          <Button danger onClick={remove}>
            {t("project.remove")}
          </Button>
        </>
      )}
      <div className={styles.foot}>
        <Button onClick={onClose}>{t("common.cancel")}</Button>
        <Button type="primary" disabled={project.archived} loading={save.isPending} onClick={form.submit}>
          {t("common.save")}
        </Button>
      </div>
    </>
  );
}

export function SettingsDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const project = useProject(id);
  return (
    <Drawer open title={t("project.settings")} width={WIDTH} onClose={onClose}>
      {project.isLoadingError ? (
        <ErrorBox error={project.error} onRetry={() => void project.refetch()} />
      ) : !project.data ? (
        <Spin />
      ) : (
        <Tabs
          items={[
            { key: "base", label: t("project.general"), children: <BasePanel project={project.data} onClose={onClose} /> },
            { key: "members", label: t("common.members"), children: <MembersPanel project={project.data} /> },
          ]}
        />
      )}
    </Drawer>
  );
}
