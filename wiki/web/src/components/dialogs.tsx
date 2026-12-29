"use client";

import { copyText, errorText, ErrorBox, Icon } from "@atlas/ui";
import { App, AutoComplete, Button, Form, Input, Modal, Segmented, Spin, Tag, Upload, type UploadFile, type UploadProps } from "antd";
import { useEffect, useRef, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useClone, useMe, useRefresh, useSource } from "@/lib/hooks";
import { sizeText } from "@/lib/size";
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
    if (limit && file.size > limit) message.error(t("file.tooLarge", { name: file.name, limit: sizeText(limit) }));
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
      (done) => onDone(staging.staged.length === 1 ? t("file.uploaded", { name: staging.staged[0]!.name }) : t("file.uploadedMany", { count: staging.staged.length }), done),
    );
  return (
    <Modal open title={t("file.upload")} okText={t("common.upload")} okButtonProps={{ disabled: !staging.ready }} confirmLoading={busy} onOk={() => void upload()} onCancel={onClose}>
      <Form layout="vertical">
        <Form.Item label={t("common.directory")} tooltip={t("file.dirHint")}>
          <AutoComplete
            allowClear
            value={folder}
            onChange={(value: string | undefined) => setFolder(value ?? "")}
            placeholder={t("file.root")}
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
              {now.has(joined(at, file.name)) && <Tag color="warning">{t("file.sameName")}</Tag>}
              <span className="wk-sub">{sizeText(file.size)}</span>
            </div>
          )}
        >
          <Icon name="upload" size={22} style={{ color: "var(--fg-4)" }} />
          <div>{t("file.drop")}</div>
          {limit > 0 && <div className="wk-sub">{t("file.anyType", { limit: sizeText(limit) })}</div>}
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
      (done) => onDone(t("file.newVersion", { path: baseOf(file.path) }), done),
    );
  return (
    <Modal open title={t("file.uploadVersion")} okText={t("common.upload")} okButtonProps={{ disabled: !staging.ready }} confirmLoading={busy} onOk={() => void replace()} onCancel={onClose}>
      <Upload.Dragger
        {...staging.props}
        maxCount={1}
        accept={extension ? `.${extension}` : undefined}
        beforeUpload={(chosen) => {
          if (extensionOf(chosen.name) !== extension) {
            message.error(extension ? t("file.chooseExtension", { extension }) : t("file.chooseNoExtension"));
            return Upload.LIST_IGNORE;
          }
          warn(chosen);
          return staging.props.beforeUpload(chosen);
        }}
      >
        <Icon name="upload" size={22} style={{ color: "var(--fg-4)" }} />
        <div>{t("file.drop")}</div>
        <div className="wk-sub">{t("file.replaceNote", { path: baseOf(file.path) })}</div>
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
      (done) => onDone(done.updated_links.length ? t("file.renamedLinks", { count: done.updated_links.length }) : t("file.renamed"), done),
    );
  return (
    <Modal open title={t("common.rename")} okText={t("common.rename")} okButtonProps={{ disabled: same }} confirmLoading={busy} onOk={() => void rename()} onCancel={onClose}>
      <Form layout="vertical" onFinish={() => !same && void rename()}>
        <Form.Item label={t("common.name")}>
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
        aria-label={t("common.copy")}
        icon={<Icon name="copy" size={14} />}
        onClick={async () => {
          if (await copyText(children)) message.success(t("common.copied"));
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
    <Modal open title={t("file.editLocally")} footer={<Button onClick={onClose}>{t("common.close")}</Button>} onCancel={onClose}>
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
          <h4>{t("local.pull")}</h4>
          <Command>git lfs install</Command>
          <Command>{`git clone ${url}`}</Command>
          <div className="wk-sub">{t("local.lfs")}</div>
          <h4>{t("local.push")}</h4>
          {canPush ? (
            <>
              <Command>git push</Command>
              <div className="wk-sub">{t("local.pushNote")}</div>
            </>
          ) : (
            <div className="wk-sub">{t("local.readOnly")}</div>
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
    <Modal open width={860} title={baseOf(path)} footer={<Button onClick={onClose}>{t("common.close")}</Button>} onCancel={onClose}>
      {source.isLoadingError ? (
        <ErrorBox error={source.error} onRetry={() => void source.refetch()} />
      ) : !source.data ? (
        <Spin />
      ) : (
        <>
          <pre className={styles.source}>{text}</pre>
          {text.length < total && <div className="wk-sub">{t("preview.partialText")}</div>}
        </>
      )}
    </Modal>
  );
}

