"use client";

import { copyText, errorText, ErrorBox, Icon } from "@atlas/ui";
import { useMutation } from "@tanstack/react-query";
import { Alert, App, Button, Drawer, Form, Space, Spin, Tabs } from "antd";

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
        aria-label="复制仓库地址"
        disabled={!url}
        icon={<Icon name="copy" size={14} />}
        onClick={async () => {
          if (url && (await copyText(url))) message.success("已复制");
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
      message.success("已保存");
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
      title: `归档「${project.name}」？`,
      content: "归档后只读，不再显示在项目列表，仓库保留。",
      okText: "归档",
      okButtonProps: { danger: true },
      onOk: () => run(() => api.post(`/projects/${project.id}/archive`, { archived: true }), "已归档"),
    });
  const remove = useRemoveProject(project);
  return (
    <>
      <Form form={form} layout="vertical" initialValues={project} disabled={project.archived} onFinish={(fields) => save.mutate(fields)}>
        <ProjectFieldItems />
        {visibility === "public" && project.visibility === "private" && (
          <Alert type="info" showIcon style={{ marginBottom: 20 }} message="公开后，企业全部成员可查看全部文件和历史版本" />
        )}
      </Form>
      <div className={styles.label}>Git 仓库</div>
      <RepoAddress id={project.id} />
      <div className={styles.label}>归档</div>
      {project.archived ? (
        <Button onClick={() => void run(() => api.post(`/projects/${project.id}/archive`, { archived: false }), "已取消归档")}>取消归档</Button>
      ) : (
        <Space>
          <Button danger onClick={archive}>
            归档项目
          </Button>
          <span className="wk-sub">归档后只读，不再显示在项目列表，仓库保留</span>
        </Space>
      )}
      {project.removable && (
        <>
          <div className={styles.label}>移除</div>
          <Button danger onClick={remove}>
            移除项目
          </Button>
        </>
      )}
      <div className={styles.foot}>
        <Button onClick={onClose}>取消</Button>
        <Button type="primary" disabled={project.archived} loading={save.isPending} onClick={form.submit}>
          保存
        </Button>
      </div>
    </>
  );
}

export function SettingsDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const project = useProject(id);
  return (
    <Drawer open title="项目设置" width={WIDTH} onClose={onClose}>
      {project.isLoadingError ? (
        <ErrorBox error={project.error} onRetry={() => void project.refetch()} />
      ) : !project.data ? (
        <Spin />
      ) : (
        <Tabs
          items={[
            { key: "base", label: "常规", children: <BasePanel project={project.data} onClose={onClose} /> },
            { key: "members", label: "成员", children: <MembersPanel project={project.data} /> },
          ]}
        />
      )}
    </Drawer>
  );
}
