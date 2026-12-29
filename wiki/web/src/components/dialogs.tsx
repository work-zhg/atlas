"use client";

import { copyText, errorText, ErrorBox, Icon } from "@atlas/ui";
import { App, AutoComplete, Button, Form, Input, Modal, Segmented, Spin, Tag, Upload, type UploadFile, type UploadProps } from "antd";
import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { useClone, useMe, useRefresh, useSource } from "@/lib/hooks";
import { sizeText } from "@/lib/kinds";
import { allFolders, baseOf, extensionOf, stemOf } from "@/lib/paths";
import type { Done, Tree, WikiFile } from "@/lib/types";

import styles from "./dialogs.module.css";

interface DialogProps {
  project: string;
  onClose: () => void;
}

type OnDone = (text: string, done: Done) => void;

interface Staged {
  id: string;
  name: string;
  size: number;
}

const MAX_FILES = 50;

function useStaging(limit: number) {
  const [files, setFiles] = useState<UploadFile<Staged>[]>([]);
  const kept = useRef(false);
  const latest = useRef(files);
  latest.current = files;
  const discard = (dropped: UploadFile<Staged>[]) => {
    const ids = dropped.flatMap((f) => (f.response ? [f.response.id] : []));
    if (ids.length) api.post("/uploads/discard", { ids }).catch(() => undefined);
  };
  useEffect(
    () => () => {
      if (!kept.current) discard(latest.current);
    },
    [],
  );
  const customRequest: UploadProps["customRequest"] = ({ file, onSuccess, onError }) => {
    const chosen = file as File;
    api.putFile("/uploads", chosen, { name: chosen.name }).then(
      (staged) => onSuccess?.(staged),
      (e: Error) => onError?.(e),
    );
  };
  return {
    files,
    ready: files.length > 0 && files.every((f) => f.status === "done"),
    staged: files.flatMap((f) => (f.response ? [f.response] : [])),
    keep: () => {
      kept.current = true;
    },
    props: {
      fileList: files,
      customRequest,
      onChange: ({ fileList }: { fileList: UploadFile<Staged>[] }) => setFiles(fileList),
      onRemove: (file: UploadFile<Staged>) => discard([file]),
      beforeUpload: (file: File) => {
        const fits = !limit || file.size <= limit;
        return fits || Upload.LIST_IGNORE;
      },
    },
  };
}

function useSubmit(project: string, onClose: () => void) {
  const { message } = App.useApp();
  const refresh = useRefresh(project);
  const [busy, setBusy] = useState(false);
  const submit = async (action: () => Promise<Done>, done: (made: Done) => void) => {
    setBusy(true);
    try {
      const made = await action();
      await refresh();
      onClose();
      done(made);
    } catch (e) {
      message.error(errorText(e));
      void refresh();
    } finally {
      setBusy(false);
    }
  };
  return { busy, submit };
}

function useTooLarge(limit: number) {
  const { message } = App.useApp();
  return (file: File) => {
    if (limit && file.size > limit) message.error(`${file.name} 超过 ${sizeText(limit)}`);
  };
}

const joined = (folder: string, name: string) => (folder ? `${folder}/${name}` : name);

export function UploadDialog({ project, tree, folder: start, onClose, onDone }: DialogProps & { tree: Tree; folder: string; onDone: OnDone }) {
  const limit = useMe().data?.max_file_bytes ?? 0;
  const [folder, setFolder] = useState(start);
  const staging = useStaging(limit);
  const { busy, submit } = useSubmit(project, onClose);
  const warn = useTooLarge(limit);
  const at = folder.trim().replace(/^\/+|\/+$/g, "");
  const now = new Map(tree.files.map((f) => [f.path, f]));
  const upload = () =>
    submit(
      () => {
        staging.keep();
        const files = staging.staged.map(({ id, name }) => ({ id, name, expected: now.get(joined(at, name))?.blob_id }));
        return api.post(`/projects/${project}/files/upload`, { folder: at, files });
      },
      (done) => onDone(staging.staged.length === 1 ? `已上传 ${staging.staged[0]!.name}` : `已上传 ${staging.staged.length} 个文件`, done),
    );
  return (
    <Modal open title="上传文件" okText="上传" okButtonProps={{ disabled: !staging.ready }} confirmLoading={busy} onOk={() => void upload()} onCancel={onClose}>
      <Form layout="vertical">
        <Form.Item label="目录" tooltip="可选择已有目录，或输入新目录的名称">
          <AutoComplete
            allowClear
            value={folder}
            onChange={(value: string | undefined) => setFolder(value ?? "")}
            placeholder="根目录"
            options={allFolders(tree.files).map((value) => ({ value }))}
            filterOption={(typed, option) => !typed || typed === start || (option?.value ?? "").includes(typed)}
          />
        </Form.Item>
        <Upload.Dragger
          {...staging.props}
          multiple
          maxCount={MAX_FILES}
          beforeUpload={(file) => {
            warn(file);
            return staging.props.beforeUpload(file);
          }}
          itemRender={(node, file) => (
            <div className={styles.picked}>
              <div className="wk-grow">{node}</div>
              {now.has(joined(at, file.name)) && <Tag color="warning">同名，作为新版本</Tag>}
              <span className="wk-sub">{sizeText(file.size)}</span>
            </div>
          )}
        >
          <Icon name="upload" size={22} style={{ color: "var(--fg-4)" }} />
          <div>选择文件，或拖放到此处</div>
          {limit > 0 && <div className="wk-sub">支持任意类型，单个文件不超过 {sizeText(limit)}</div>}
        </Upload.Dragger>
      </Form>
    </Modal>
  );
}

export function ReplaceDialog({ project, file, onClose, onDone }: DialogProps & { file: WikiFile; onDone: OnDone }) {
  const { message } = App.useApp();
  const limit = useMe().data?.max_file_bytes ?? 0;
  const staging = useStaging(limit);
  const { busy, submit } = useSubmit(project, onClose);
  const warn = useTooLarge(limit);
  const extension = extensionOf(file.path);
  const replace = () =>
    submit(
      () => {
        staging.keep();
        const { id, name } = staging.staged[0]!;
        return api.post(`/projects/${project}/files/replace`, { path: file.path, file: { id, name, expected: file.blob_id } });
      },
      (done) => onDone(`${baseOf(file.path)} 已更新为新版本`, done),
    );
  return (
    <Modal open title="上传新版本" okText="上传" okButtonProps={{ disabled: !staging.ready }} confirmLoading={busy} onOk={() => void replace()} onCancel={onClose}>
      <Upload.Dragger
        {...staging.props}
        maxCount={1}
        accept={extension ? `.${extension}` : undefined}
        beforeUpload={(chosen) => {
          if (extensionOf(chosen.name) !== extension) {
            message.error(extension ? `请选择 .${extension} 文件` : "请选择没有扩展名的文件");
            return Upload.LIST_IGNORE;
          }
          warn(chosen);
          return staging.props.beforeUpload(chosen);
        }}
      >
        <Icon name="upload" size={22} style={{ color: "var(--fg-4)" }} />
        <div>选择文件，或拖放到此处</div>
        <div className="wk-sub">替换「{baseOf(file.path)}」，名称不变</div>
      </Upload.Dragger>
    </Modal>
  );
}

export function RenameDialog({ project, file, onClose, onDone }: DialogProps & { file: WikiFile; onDone: OnDone }) {
  const extension = extensionOf(file.path);
  const [stem, setStem] = useState(stemOf(file.path));
  const { busy, submit } = useSubmit(project, onClose);
  const name = stem.trim() + (extension && `.${extension}`);
  const same = !stem.trim() || name === baseOf(file.path);
  const rename = () =>
    submit(
      () => api.post(`/projects/${project}/files/rename`, { path: file.path, expected: file.blob_id, name }),
      (done) => onDone(done.updated_links.length ? `已重命名，并更新 ${done.updated_links.length} 个文件里的链接` : "已重命名", done),
    );
  return (
    <Modal open title="重命名" okText="重命名" okButtonProps={{ disabled: same }} confirmLoading={busy} onOk={() => void rename()} onCancel={onClose}>
      <Form layout="vertical" onFinish={() => !same && void rename()}>
        <Form.Item label="名称">
          <Input autoFocus value={stem} maxLength={200} addonAfter={extension && `.${extension}`} onChange={(e) => setStem(e.target.value)} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function Command({ children }: { children: string }) {
  const { message } = App.useApp();
  return (
    <div className={styles.command}>
      <span>{children}</span>
      <Button
        type="text"
        size="small"
        aria-label="复制"
        icon={<Icon name="copy" size={14} />}
        onClick={async () => {
          if (await copyText(children)) message.success("已复制");
        }}
      />
    </div>
  );
}

export function LocalDialog({ project, canPush, onClose }: DialogProps & { canPush: boolean }) {
  const clone = useClone(project);
  const [way, setWay] = useState<"https" | "ssh">("https");
  const { clone_url: https, ssh_url: ssh } = clone.data ?? {};
  const url = way === "ssh" && ssh ? ssh : https;
  return (
    <Modal open title="本地编辑" footer={<Button onClick={onClose}>关闭</Button>} onCancel={onClose}>
      {clone.isLoadingError ? (
        <ErrorBox error={clone.error} onRetry={() => void clone.refetch()} />
      ) : !url ? (
        <Spin />
      ) : (
        <div className={styles.local}>
          {ssh && (
            <Segmented
              value={way}
              onChange={setWay}
              options={[
                { value: "https", label: "HTTPS" },
                { value: "ssh", label: "SSH" },
              ]}
            />
          )}
          <h4>拉取</h4>
          <Command>git lfs install</Command>
          <Command>{`git clone ${url}`}</Command>
          <div className="wk-sub">图片、PDF 和 Office 文件通过 Git LFS 存储，本机需安装 Git LFS</div>
          <h4>推送</h4>
          {canPush ? (
            <>
              <Command>git push</Command>
              <div className="wk-sub">推送后直接生效</div>
            </>
          ) : (
            <div className="wk-sub">当前为只读权限，可拉取，不可推送</div>
          )}
        </div>
      )}
    </Modal>
  );
}

export function SourceDialog({ project, path, commit, onClose }: DialogProps & { path: string; commit: string | null }) {
  const source = useSource(project, path, commit);
  const { text = "", total = 0 } = source.data ?? {};
  return (
    <Modal open width={860} title={baseOf(path)} footer={<Button onClick={onClose}>关闭</Button>} onCancel={onClose}>
      {source.isLoadingError ? (
        <ErrorBox error={source.error} onRetry={() => void source.refetch()} />
      ) : !source.data ? (
        <Spin />
      ) : (
        <>
          <pre className={styles.source}>{text}</pre>
          {text.length < total && <div className="wk-sub">内容较多，只显示了一部分，完整内容请下载后查看</div>}
        </>
      )}
    </Modal>
  );
}

