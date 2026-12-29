"use client";

import { dateTime, EmptyState, ErrorBox, errorText, Icon, SiderMask, useSider } from "@atlas/ui";
import { usePathParams } from "@atlas/site";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Result, Space, Spin } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, useCallback, useEffect, useState } from "react";

import { LocalDialog, RenameDialog, ReplaceDialog, SourceDialog, UploadDialog } from "@/components/dialogs";
import { type Dialog, FilePane } from "@/components/FilePane";
import { HistoryDrawer } from "@/components/History";
import styles from "@/components/reader.module.css";
import { SettingsDrawer } from "@/components/SettingsDrawer";
import { Sidebar } from "@/components/Sidebar";
import { openChat, useAnnounce, useRemoveProject, wikiRef } from "@/lib/actions";
import { api } from "@/lib/api";
import { isMissing, useDiff, useProject, useTree } from "@/lib/hooks";
import { fileHref, folderOf } from "@/lib/paths";
import type { Done, Project } from "@/lib/types";

const NEW_FILE = "新建文件：";

function Creating({ project }: { project: Project }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const remove = useRemoveProject(project);
  const retry = useMutation({
    mutationFn: () => api.post(`/projects/${project.id}/retry`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", project.id] }),
    onError: (e) => message.error(errorText(e)),
  });
  if (!project.error)
    return (
      <Result icon={<Spin size="large" />} title="正在创建项目" subTitle="完成后自动打开" />
    );
  return (
    <Result
      status="error"
      title="创建失败"
      subTitle={project.error}
      extra={
        <Space>
          {project.removable && <Button onClick={remove}>移除</Button>}
          <Button type="primary" loading={retry.isPending} onClick={() => retry.mutate()}>
            重试
          </Button>
        </Space>
      }
    />
  );
}

function Reading() {
  const { id } = usePathParams("/projects/[id]");
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const sider = useSider("atlas.wiki.tree");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const commit = params.get("commit");
  const asked = params.get("path");

  const projectQ = useProject(id);
  const project = projectQ.data;
  const treeQ = useTree(id, !!project && project.status !== "creating");
  const tree = treeQ.data;
  const diffQ = useDiff(id, commit ?? "");
  const change = commit ? diffQ.data : undefined;
  const inside = asked?.endsWith("/") ? tree?.files.find((f) => f.path.startsWith(asked))?.path : undefined;
  const path = inside ?? asked ?? change?.files[0]?.path ?? tree?.home ?? tree?.files[0]?.path ?? "";
  const file = tree?.files.find((f) => f.path === path);
  const changed = change?.files.some((f) => f.path === path);

  useEffect(() => {
    void qc.invalidateQueries({ queryKey: ["tree", id] });
  }, [qc, id, asked]);

  const goHome = useCallback(() => router.replace(fileHref(id)), [router, id]);
  const announce = useAnnounce(id, goHome);
  const close = () => setDialog(null);
  const moved = (text: string, done: Done) => {
    announce(text, done);
    router.replace(fileHref(id, done.path));
  };
  const reverted = () => {
    close();
    goHome();
  };

  if (projectQ.isLoadingError)
    return (
      <main className={styles.main}>
        {isMissing(projectQ.error) ? (
          <Result
            status="403"
            title="没有访问权限"
            subTitle="项目不存在或没有访问权限"
            extra={
              <Link href="/">
                <Button>返回项目列表</Button>
              </Link>
            }
          />
        ) : (
          <div className={styles.state}>
            <ErrorBox error={projectQ.error} onRetry={() => void projectQ.refetch()} />
          </div>
        )}
      </main>
    );
  if (!project) return <Spin style={{ display: "block", margin: "120px auto" }} />;
  if (project.status === "creating")
    return (
      <main className={styles.main}>
        <Creating project={project} />
      </main>
    );

  const editable = tree?.edit.allowed ?? false;
  const newChat = () => openChat([wikiRef(project)], NEW_FILE);
  const settings = project.level === "OWNER" && (
    <Button type="text" size="small" icon={<Icon name="sliders" size={15} />} onClick={() => setDialog("settings")} aria-label="项目设置" title="项目设置" />
  );
  const treeButton = (
    <span className={styles.treeButton}>
      <Button type="text" size="small" icon={<Icon name="menu" />} aria-label="目录" onClick={sider.toggle} />
    </span>
  );

  let content: ReactNode;
  if (treeQ.isLoadingError)
    content = (
      <div className={styles.state}>
        <ErrorBox error={treeQ.error} onRetry={() => void treeQ.refetch()} />
      </div>
    );
  else if (!tree || diffQ.isLoading) content = <Spin style={{ display: "block", margin: "120px auto" }} />;
  else if (file || changed)
    content = (
      <FilePane
        key={`${path}@${commit ?? ""}`}
        project={project}
        tree={tree}
        path={path}
        file={file}
        change={change}
        cited={params.get("q") ?? undefined}
        treeButton={treeButton}
        onOpen={setDialog}
        onDeleted={(text, done) => (announce(text, done), goHome())}
      />
    );
  else
    content = (
      <div className={styles.state}>
        {treeButton}
        {tree.files.length === 0 ? (
          <EmptyState
            action={
              editable && (
                <Space>
                  <Button type="primary" icon={<Icon name="spark" size={14} />} onClick={newChat}>
                    在对话中新建
                  </Button>
                  <Button icon={<Icon name="upload" size={14} />} onClick={() => setDialog("upload")}>
                    上传文件
                  </Button>
                </Space>
              )
            }
          >
            暂无文件
          </EmptyState>
        ) : (
          <EmptyState action={<Button onClick={goHome}>返回首页</Button>}>文件不存在，可能已重命名或删除</EmptyState>
        )}
      </div>
    );

  return (
    <div className={styles.body}>
      <aside className={styles.sider} data-closed={sider.min || undefined}>
        <Sidebar project={project} settings={settings} tree={tree} current={path} onNewChat={newChat} onUpload={() => setDialog("upload")} />
      </aside>
      <SiderMask sider={sider} />
      <main className={styles.main}>
        {tree?.stale && (
          <Alert
            banner
            type="warning"
            message={`Git 服务连接失败，当前为 ${dateTime(tree.at)} 的内容，暂时不能修改`}
            action={
              <Button size="small" loading={treeQ.isFetching} onClick={() => void treeQ.refetch()}>
                重试
              </Button>
            }
          />
        )}
        {tree && !tree.stale && tree.edit.reason && ["push_rule", "repo_missing"].includes(tree.edit.reason) && <Alert banner type="warning" message={tree.edit.message} />}
        {diffQ.isLoadingError && <Alert banner type="warning" message={errorText(diffQ.error)} />}
        {content}
      </main>
      {dialog === "settings" && <SettingsDrawer id={id} onClose={close} />}
      {dialog === "history" && <HistoryDrawer project={id} path={path} editable={editable} onClose={close} onReverted={reverted} />}
      {dialog === "local" && <LocalDialog project={id} canPush={project.level !== "READ" && !project.archived} onClose={close} />}
      {tree && dialog === "upload" && <UploadDialog project={id} tree={tree} folder={folderOf(path)} onClose={close} onDone={announce} />}
      {tree && file && dialog === "source" && <SourceDialog project={id} path={path} commit={tree.commit} onClose={close} />}
      {file && dialog === "replace" && <ReplaceDialog project={id} file={file} onClose={close} onDone={announce} />}
      {file && dialog === "rename" && <RenameDialog project={id} file={file} onClose={close} onDone={moved} />}
    </div>
  );
}

export default function ProjectPage() {
  return (
    <Suspense>
      <Reading />
    </Suspense>
  );
}
