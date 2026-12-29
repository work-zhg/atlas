"use client";

import { copyText, DataTable, EmptyState, errorText, Icon, type IconName, PageHead, Rich, SearchInput } from "@atlas/ui";
import { byName } from "@atlas/web-core";
import {
  App as AntdApp,
  Alert,
  Button,
  Dropdown,
  Input,
  Modal,
  Result,
  Skeleton,
  Switch,
  Tooltip,
  type TableColumnsType,
} from "antd";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { t } from "@/i18n";
import {
  downloadWorkspaceFile,
  downloadWorkspaceZip,
  useDeleteEntries,
  useMakeFolder,
  useMoveEntry,
  useWorkspaceDir,
  useWorkspaceOverview,
  useWorkspaceRefs,
  useWorkspaceSearch,
  type WorkspaceFile,
} from "@/api/workspace";
import { formatBytes } from "@/features/files/format";
import { extOf } from "@/features/files/previewKind";
import { relativeTime } from "@/lib/format";

import { DirBrowser } from "./DirPicker";
import { filesFromDrop, useUploads, type PickedFile } from "./uploads";
import { WorkspacePreview } from "./WorkspacePreview";
import styles from "./workspace.module.css";

interface Row {
  key: string;
  kind: "dir" | "file";
  name: string;
  path: string;
  size: number;
  modified_at?: string | null;
  files?: number;
  file?: WorkspaceFile;
}

type Dialog =
  | { type: "folder" }
  | { type: "rename"; row: Row }
  | { type: "move"; row: Row }
  | { type: "delete"; rows: Row[] };

const join = (a: string, b: string) => (a ? `${a}/${b}` : b);
const parentOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/")) : "");
const isHidden = (p: string) => p.split("/").some((s) => s.startsWith("."));

export function WorkspacePage() {
  const router = useRouter();
  const params = useSearchParams();
  const dir = params.get("dir") ?? "";
  const previewPath = params.get("file") ?? "";
  const { message } = AntdApp.useApp();
  const qc = useQueryClient();

  const [hidden, setHidden] = useState(false);
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [dialog, setDialog] = useState<Dialog | null>(null);

  const overview = useWorkspaceOverview();
  const listing = useWorkspaceDir(dir, hidden);
  const mkdir = useMakeFolder();
  const search = useWorkspaceSearch(q, hidden);
  const refresh = useCallback(() => void qc.invalidateQueries({ queryKey: ["workspace"] }), [qc]);
  const uploads = useUploads({ maxBytes: overview.data?.upload_max_bytes ?? 0, onChanged: refresh });

  const writable = !isHidden(dir);
  const searching = q.trim().length > 0;

  const go = useCallback(
    (to: string, file?: string) => {
      const sp = new URLSearchParams();
      if (to) sp.set("dir", to);
      if (file) sp.set("file", file);
      const qs = sp.toString();
      router.push(qs ? `/workspace?${qs}` : "/workspace");
    },
    [router],
  );
  useEffect(() => setSelected([]), [dir, hidden]);

  const rows = useMemo<Row[]>(() => {
    const d = listing.data;
    if (!d) return [];
    return [
      ...d.dirs.map((x) => ({ key: `d:${x.path}`, kind: "dir" as const, name: x.name, path: x.path, size: x.size, modified_at: x.modified_at, files: x.files })),
      ...d.files.map((f) => ({ key: `f:${f.path}`, kind: "file" as const, name: f.name, path: f.path, size: f.size, modified_at: f.modified_at, file: f })),
    ];
  }, [listing.data]);
  const files = useMemo(() => rows.filter((r) => r.kind === "file"), [rows]);
  const previewIndex = files.findIndex((r) => r.path === previewPath);
  const previewFile = files[previewIndex]?.file;

  const pickFiles = useRef<HTMLInputElement>(null);
  const pickDir = useRef<HTMLInputElement>(null);
  const enqueue = (picked: PickedFile[]) => void uploads.enqueue(picked, dir);
  const [drag, setDrag] = useState(false);
  const canDrop = writable && !searching && overview.data?.configured !== false;
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: DragEvent) => [...(e.dataTransfer?.types ?? [])].includes("Files");
    const enter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      if (depth++ === 0) setDrag(true);
    };
    const over = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const leave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      if (--depth <= 0) {
        depth = 0;
        setDrag(false);
      }
    };
    const drop = (e: DragEvent) => {
      if (!hasFiles(e) || !e.dataTransfer) return;
      e.preventDefault();
      depth = 0;
      setDrag(false);
      if (!canDrop) return;
      void filesFromDrop(e.dataTransfer).then((picked) => uploads.enqueue(picked, dir));
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
      window.removeEventListener("dragleave", leave);
    };
  }, [canDrop, dir, uploads]);

  const newChat = (path: string) => router.push(`/?dir=${encodeURIComponent(path)}`);
  const download = (row: Row) =>
    (row.kind === "dir" ? downloadWorkspaceZip(row.path) : downloadWorkspaceFile(row.path)).catch((e: Error) =>
      message.error(errorText(e)),
    );
  const copyPath = async (path: string) => {
    if (await copyText(path)) message.success(t("workspace.copiedPath", { path }));
    else message.error(t("workspace.copyFailed"));
  };
  const open = (row: Row) => (row.kind === "dir" ? go(row.path) : go(dir, row.path));

  const opButton = (title: string, icon: IconName, onClick: () => void, className?: string) => (
    <Tooltip title={title}>
      <Button
        size="small"
        type="text"
        className={className}
        aria-label={title}
        icon={<Icon name={icon} size={15} />}
        onClick={(e) => {
          e.stopPropagation();
          onClick();
        }}
      />
    </Tooltip>
  );
  const moreMenu = (row: Row) => {
    const rw = !isHidden(row.path);
    return (
      <Dropdown
        trigger={["click"]}
        menu={{
          items: [
            ...(row.kind === "dir" && rw ? [{ key: "chat", icon: <Icon name="chat" size={14} />, label: t("workspace.newChatInDir") }, { type: "divider" as const }] : []),
            row.kind === "dir"
              ? { key: "zip", icon: <Icon name="download" size={14} />, label: t("workspace.downloadZip") }
              : { key: "download", icon: <Icon name="download" size={14} />, label: t("common.download") },
            { key: "copy", icon: <Icon name="copy" size={14} />, label: t("workspace.copyPath") },
            ...(rw
              ? [
                  { type: "divider" as const },
                  { key: "rename", icon: <Icon name="pencil" size={14} />, label: t("common.rename") },
                  { key: "move", icon: <Icon name="folder" size={14} />, label: t("memoryOp.move") },
                  { key: "delete", icon: <Icon name="trash" size={14} />, label: t("common.delete"), danger: true },
                ]
              : []),
          ],
          onClick: ({ key, domEvent }) => {
            domEvent.stopPropagation();
            if (key === "chat") newChat(row.path);
            if (key === "zip" || key === "download") void download(row);
            if (key === "copy") void copyPath(row.path);
            if (key === "rename") setDialog({ type: "rename", row });
            if (key === "move") setDialog({ type: "move", row });
            if (key === "delete") setDialog({ type: "delete", rows: [row] });
          },
        }}
      >
        <Button size="small" type="text" aria-label={t("common.more")} icon={<Icon name="more" size={15} />} onClick={(e) => e.stopPropagation()} />
      </Dropdown>
    );
  };

  const columns: TableColumnsType<Row> = [
    {
      title: t("common.name"),
      key: "name",
      sorter: (a, b) => (a.kind === b.kind ? byName(a.name, b.name) : a.kind === "dir" ? -1 : 1),
      render: (_, row) => (
        <div className={styles.name}>
          <FileIcon row={row} />
          <span className={styles.text}>{row.name}</span>
          {row.kind === "dir" && <span className={styles.count}>{t("dir.items", { count: row.files })}</span>}
          {isHidden(row.name) && (
            <span className={styles.lock}>
              <Icon name="lock" size={12} />
              {t("workspace.internal")}
            </span>
          )}
        </div>
      ),
    },
    {
      title: t("common.size"),
      key: "size",
      width: 110,
      sorter: (a, b) => a.size - b.size,
      render: (_, row) => <span style={{ color: "var(--fg-3)" }}>{row.kind === "dir" && !row.files ? "—" : formatBytes(row.size)}</span>,
    },
    {
      title: t("workspace.modifiedAt"),
      key: "modified",
      width: 120,
      responsive: ["lg"],
      sorter: (a, b) => (a.modified_at ?? "").localeCompare(b.modified_at ?? ""),
      render: (_, row) => <span style={{ color: "var(--fg-3)" }}>{row.modified_at ? relativeTime(row.modified_at) : "—"}</span>,
    },
    {
      title: "",
      key: "ops",
      width: 116,
      render: (_, row) => (
        <div className={styles.ops}>
          {row.kind === "dir"
            ? !isHidden(row.path) && opButton(t("workspace.newChatInDir"), "chat", () => newChat(row.path), styles.chatOp)
            : opButton(t("common.preview"), "eye", () => go(dir, row.path))}
          {opButton(row.kind === "dir" ? t("workspace.downloadZip") : t("common.download"), "download", () => void download(row))}
          {moreMenu(row)}
        </div>
      ),
    },
  ];

  if (overview.data && !overview.data.configured) {
    return (
      <div className={styles.page}>
        <Result status="info" title={t("workspace.unavailable")} subTitle={t("workspace.noStorage")} style={{ margin: "auto" }} />
      </div>
    );
  }

  const parts = dir ? dir.split("/") : [];
  const head = dir ? (
    <div className={styles.titleRow}>
      <nav className={styles.crumbs} aria-label={t("dir.location")}>
        <button type="button" onClick={() => go("")}>
          {t("dir.myWorkspace")}
        </button>
        {parts.map((p, i) => (
          <span key={i} style={{ display: "contents" }}>
            <span className={styles.sep}>
              <Icon name="right" size={16} />
            </span>
            {i === parts.length - 1 ? (
              <span className={styles.cur}>{p}</span>
            ) : (
              <button type="button" onClick={() => go(parts.slice(0, i + 1).join("/"))}>
                {p}
              </button>
            )}
          </span>
        ))}
      </nav>
      {!previewFile && <SearchInput placeholder={t("workspace.search")} value={q} onChange={setQ} />}
    </div>
  ) : (
    <PageHead
      title={t("dir.myWorkspace")}
      sub={
        overview.data ? (
          <>
            {t("workspace.used", { size: formatBytes(overview.data.used_bytes) })}
            {t("workspace.quotaAndFiles", { quota: overview.data.quota_bytes > 0 ? ` / ${formatBytes(overview.data.quota_bytes)}` : "", count: overview.data.files })}
          </>
        ) : (
          "…"
        )
      }
      extra={<SearchInput placeholder={t("workspace.search")} value={q} onChange={setQ} />}
    />
  );

  const toolbar = selected.length ? (
    <>
      <span style={{ fontWeight: 600, fontSize: 13 }}>{t("workspace.selected", { count: selected.length })}</span>
      {writable && (
        <Button size="small" danger icon={<Icon name="trash" size={14} />} onClick={() => setDialog({ type: "delete", rows: rows.filter((r) => selected.includes(r.key)) })}>
          {t("common.delete")}
        </Button>
      )}
      <Button size="small" type="text" onClick={() => setSelected([])}>
        {t("workspace.clearSelection")}
      </Button>
    </>
  ) : (
    writable && (
      <>
        <Dropdown
          trigger={["click"]}
          menu={{
            items: [
              { key: "files", icon: <Icon name="file" size={14} />, label: t("workspace.uploadFiles") },
              { key: "dir", icon: <Icon name="folder" size={14} />, label: t("workspace.uploadFolder") },
            ],
            onClick: ({ key }) => (key === "files" ? pickFiles : pickDir).current?.click(),
          }}
        >
          <Button type="primary" icon={<Icon name="upload" size={14} />}>
            {t("common.upload")} <Icon name="down" size={12} />
          </Button>
        </Dropdown>
        <Button icon={<Icon name="folder" size={14} />} onClick={() => setDialog({ type: "folder" })}>
          {t("workspace.newFolder")}
        </Button>
        {dir && (
          <Tooltip title={t("workspace.newChatHint")}>
            <Button icon={<Icon name="chat" size={14} />} onClick={() => newChat(dir)}>
              {t("workspace.newChatHere")}
            </Button>
          </Tooltip>
        )}
      </>
    )
  );

  let content: ReactNode;
  if (searching) {
    content = <SearchResults q={q} result={search} onOpenDir={(p) => (setQ(""), go(p))} onOpenFile={(p) => (setQ(""), go(parentOf(p), p))} />;
  } else if (listing.error) {
    content = <Alert type="error" showIcon message={t("file.readFailed")} description={errorText(listing.error)} />;
  } else if (listing.isPending) {
    content = <Skeleton active />;
  } else if (!rows.length) {
    content = (
      <EmptyState>
        {dir
          ? writable
            ? t("workspace.emptyCanUpload")
            : t("workspace.empty")
          : t("workspace.noFiles")}
      </EmptyState>
    );
  } else {
    content = (
      <DataTable<Row>
        rowKey="key"
        columns={columns}
        dataSource={rows}
        rowSelection={writable ? { selectedRowKeys: selected, onChange: (keys) => setSelected(keys as string[]) } : undefined}
        rowClassName={(row) => `${styles.row} ${row.path === previewPath ? styles.current : ""}`}
        onOpen={(row) => open(row)}
        footer={listing.data?.truncated ? () => t("workspace.statsPartial") : undefined}
      />
    );
  }

  return (
    <div className={styles.page}>
      <div className={styles.main}>
        <header className={styles.head}>
          {head}
          {dir && isHidden(dir) && (
            <div className={styles.meta}>
              <Icon name="lock" size={13} />
              {t("workspace.internalNote")}
            </div>
          )}
          {!searching && (
            <div className={styles.toolbar}>
              {toolbar}
              <span style={{ flex: 1 }} />
              <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 12.5, color: "var(--fg-3)", cursor: "pointer" }}>
                <Switch size="small" checked={hidden} onChange={setHidden} />
                {t("workspace.showHidden")}
              </label>
            </div>
          )}
        </header>
        <div className={styles.body}>{content}</div>
      </div>

      {previewFile && !searching && (
        <WorkspacePreview
          file={previewFile}
          canPrev={previewIndex > 0}
          canNext={previewIndex < files.length - 1}
          onStep={(d) => go(dir, files[previewIndex + d]?.path)}
          onClose={() => go(dir)}
        />
      )}

      <input
        ref={pickFiles}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          const picked = [...(e.target.files ?? [])].map((file) => ({ file, rel: file.name }));
          e.target.value = "";
          enqueue(picked);
        }}
      />
      <input
        ref={pickDir}
        type="file"
        multiple
        hidden
        {...{ webkitdirectory: "" }}
        onChange={(e) => {
          const picked = [...(e.target.files ?? [])].map((file) => ({ file, rel: file.webkitRelativePath || file.name }));
          e.target.value = "";
          enqueue(picked);
        }}
      />

      {drag && (
        <div className={styles.drop}>
          <div className={`${styles.dropIn} ${canDrop ? "" : styles.dropNo}`}>
            <Icon name={canDrop ? "upload" : "folder"} size={36} />
            {canDrop ? t("workspace.dropTo", { dir: dir || t("dir.myWorkspace") }) : t("workspace.cantUploadHere")}
          </div>
        </div>
      )}
      {uploads.panel}
      {uploads.conflict}

      {dialog?.type === "folder" && (
        <NameModal
          title={t("workspace.newFolder")}
          initial={t("workspace.newFolder")}
          okText={t("common.create")}
          taken={rows.map((r) => r.name)}
          onClose={() => setDialog(null)}
          onSubmit={(name) => makeFolder(join(dir, name))}
        />
      )}
      {dialog?.type === "rename" && <RenameModal row={dialog.row} taken={rows.map((r) => r.name)} onClose={() => setDialog(null)} onDone={(to) => previewPath === dialog.row.path && go(dir, to)} />}
      {dialog?.type === "move" && (
        <MoveModal
          row={dialog.row}
          onClose={() => setDialog(null)}
          onDone={() => {
            setSelected([]);
            if (previewPath === dialog.row.path) go(dir);
          }}
        />
      )}
      {dialog?.type === "delete" && (
        <DeleteModal
          rows={dialog.rows}
          onClose={() => setDialog(null)}
          onDone={() => {
            setSelected([]);
            if (dialog.rows.some((r) => r.path === previewPath)) go(dir);
          }}
        />
      )}
    </div>
  );

  async function makeFolder(path: string) {
    await mkdir.mutateAsync(path);
    message.success(t("workspace.folderCreated"));
  }
}

function FileIcon({ row }: { row: Row }) {
  if (row.kind === "dir") {
    return (
      <span className={`${styles.fi} ${styles.fiDir}`}>
        <Icon name="folder" size={16} />
      </span>
    );
  }
  const ext = extOf(row.path);
  const [cls, icon]: [string | undefined, IconName] = ["png", "jpg", "jpeg", "gif", "webp", "svg"].includes(ext)
    ? [styles.fiImg, "file"]
    : ["csv", "xlsx", "xls", "tsv"].includes(ext)
      ? [styles.fiSheet, "grid"]
      : ["md", "markdown", "txt", "pdf", "docx", "doc", "html"].includes(ext)
        ? [styles.fiDoc, "file"]
        : ["", "file"];
  return (
    <span className={`${styles.fi} ${cls}`}>
      <Icon name={icon} size={16} />
    </span>
  );
}

function SearchResults({
  q,
  result,
  onOpenDir,
  onOpenFile,
}: {
  q: string;
  result: ReturnType<typeof useWorkspaceSearch>;
  onOpenDir: (path: string) => void;
  onOpenFile: (path: string) => void;
}) {
  if (result.isPending) return <Skeleton active />;
  if (result.error) return <Alert type="error" showIcon message={t("workspace.searchFailed")} description={errorText(result.error)} />;
  const data = result.data!;
  const rows: Row[] = [
    ...data.dirs.map((d) => ({ key: `d:${d.path}`, kind: "dir" as const, name: d.name, path: d.path, size: 0 })),
    ...data.files.map((f) => ({ key: `f:${f.path}`, kind: "file" as const, name: f.name, path: f.path, size: f.size, modified_at: f.modified_at })),
  ];
  if (!rows.length) return <EmptyState>{t("workspace.searchEmpty", { query: q.trim() })}</EmptyState>;
  return (
    <DataTable<Row>
      rowKey="key"
      dataSource={rows}
      rowClassName={() => styles.row ?? ""}
      onOpen={(row) => (row.kind === "dir" ? onOpenDir(row.path) : onOpenFile(row.path))}
      footer={data.truncated ? () => t("workspace.searchTruncated") : undefined}
      columns={[
        {
          title: t("workspace.searchFor", { query: q.trim() }),
          key: "name",
          render: (_, row) => (
            <div className={styles.name}>
              <FileIcon row={row} />
              <span className={styles.text}>{row.name}</span>
            </div>
          ),
        },
        {
          title: t("workspace.foundIn"),
          key: "where",
          width: 260,
          render: (_, row) => <span style={{ color: "var(--fg-3)" }}>{parentOf(row.path) || t("dir.myWorkspace")}</span>,
        },
        {
          title: t("common.size"),
          key: "size",
          width: 110,
          render: (_, row) => <span style={{ color: "var(--fg-3)" }}>{row.kind === "file" ? formatBytes(row.size) : "—"}</span>,
        },
      ]}
    />
  );
}

function nameError(name: string, taken: string[], original?: string): string | undefined {
  if (!name) return t("workspace.nameRequired");
  if (/[\\/]/.test(name)) return t("workspace.nameNoSlash");
  if (name.startsWith(".")) return t("workspace.nameNoDot");
  if (name !== original && taken.includes(name)) return t("workspace.nameTaken");
  return undefined;
}

function NameModal({
  title,
  initial,
  okText,
  taken,
  original,
  extra,
  blocked,
  onClose,
  onSubmit,
}: {
  title: string;
  initial: string;
  okText: string;
  taken: string[];
  original?: string;
  extra?: ReactNode;
  blocked?: boolean;
  onClose: () => void;
  onSubmit: (name: string) => Promise<unknown>;
}) {
  const { message } = AntdApp.useApp();
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    const name = value.trim();
    const err = nameError(name, taken, original);
    if (err) return setError(err);
    if (name === original) return onClose();
    setBusy(true);
    try {
      await onSubmit(name);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={title} okText={okText} cancelText={t("common.cancel")} onCancel={onClose} onOk={() => void submit()} confirmLoading={busy} okButtonProps={{ disabled: blocked }}>
      {!blocked && (
        <>
          <Input
            autoFocus
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              setError(undefined);
            }}
            onPressEnter={() => void submit()}
            status={error ? "error" : undefined}
          />
          {error && <div style={{ color: "var(--danger)", fontSize: 12.5, marginTop: 6 }}>{error}</div>}
        </>
      )}
      {extra}
    </Modal>
  );
}

const threadNames = (ts: { title: string }[]) =>
  ts
    .slice(0, 3)
    .map((one) => t("workspace.quoted", { title: one.title || t("thread.untitled") }))
    .join(t("common.listSeparator")) + (ts.length > 3 ? t("workspace.andMore", { count: ts.length }) : "");

function RenameModal({ row, taken, onClose, onDone }: { row: Row; taken: string[]; onClose: () => void; onDone: (to: string) => void }) {
  const move = useMoveEntry();
  const refs = useWorkspaceRefs(row.kind === "dir" ? [row.path] : []);
  const users = refs.data ?? [];
  const blocked = row.kind === "dir" && users.length > 0;
  return (
    <NameModal
      title={t("workspace.renameKind", { kind: row.kind === "dir" ? t("workspace.folder") : t("common.file") })}
      initial={row.name}
      original={row.name}
      okText={t("common.ok")}
      taken={taken}
      blocked={blocked}
      extra={
        blocked && (
          <Alert
            type="warning"
            showIcon
            message={t("workspace.cantRename", { chats: threadNames(users) })}
            description={t("workspace.cantRenameHint")}
          />
        )
      }
      onClose={onClose}
      onSubmit={async (name) => {
        const to = join(parentOf(row.path), name);
        await move.mutateAsync({ src: row.path, dst: to });
        onDone(to);
      }}
    />
  );
}

function MoveModal({ row, onClose, onDone }: { row: Row; onClose: () => void; onDone: () => void }) {
  const { message } = AntdApp.useApp();
  const move = useMoveEntry();
  const refs = useWorkspaceRefs(row.kind === "dir" ? [row.path] : []);
  const users = refs.data ?? [];
  const from = parentOf(row.path);
  const inside = (dir: string) => row.kind === "dir" && (dir === row.path || dir.startsWith(`${row.path}/`));
  const submit = async (dir: string) => {
    try {
      await move.mutateAsync({ src: row.path, dst: join(dir, row.name) });
      message.success(t("workspace.movedTo", { dir: dir || t("dir.myWorkspace") }));
      onDone();
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <DirBrowser
      start={from}
      title={t("workspace.move", { name: row.name })}
      okText={t("workspace.moveHere")}
      busy={move.isPending}
      refuse={(dir) => dir === from || inside(dir)}
      blocked={
        row.kind === "dir" &&
        users.length > 0 && (
          <Alert
            style={{ marginBottom: 12 }}
            type="warning"
            showIcon
            message={t("workspace.cantMove", { chats: threadNames(users) })}
          />
        )
      }
      hint={(dir) =>
        dir === from ? (
          t("workspace.alreadyHere")
        ) : inside(dir) ? (
          t("workspace.cantMoveIntoSelf")
        ) : (
          <span>
            <Rich>{t.rich("workspace.moveTo", { dir: <code>{dir || t("dir.myWorkspace")}</code> })}</Rich>
          </span>
        )
      }
      onCancel={onClose}
      onPick={(dir) => void submit(dir)}
    />
  );
}

function DeleteModal({ rows, onClose, onDone }: { rows: Row[]; onClose: () => void; onDone: () => void }) {
  const { message } = AntdApp.useApp();
  const del = useDeleteEntries();
  const dirs = rows.filter((r) => r.kind === "dir");
  const refs = useWorkspaceRefs(dirs.map((r) => r.path));
  const users = refs.data ?? [];
  const busy = users.filter((t) => t.running);
  const count = rows.reduce((n, r) => n + (r.kind === "dir" ? (r.files ?? 0) : 1), 0);
  const submit = async () => {
    try {
      await del.mutateAsync(rows.map((r) => r.path));
      message.success(t("workspace.deleted", { count: rows.length }));
      onDone();
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <Modal
      open
      title={t("workspace.confirmDelete", { count: rows.length })}
      okText={t("common.delete")}
      cancelText={t("common.cancel")}
      okButtonProps={{ danger: true, disabled: busy.length > 0 || refs.isPending }}
      confirmLoading={del.isPending}
      onCancel={onClose}
      onOk={() => void submit()}
    >
      <p>{t("workspace.deleteWarning", { total: count > rows.length ? t("workspace.folderContents", { count }) : "" })}</p>
      <div style={{ padding: "8px 12px", background: "var(--bg-2)", borderRadius: 9, fontSize: 13 }}>
        {rows.slice(0, 5).map((r) => (
          <div key={r.key} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {r.path}
            {r.kind === "dir" ? "/" : ""}
          </div>
        ))}
        {rows.length > 5 && <div style={{ color: "var(--fg-4)" }}>{t("workspace.moreItems", { count: rows.length - 5 })}</div>}
      </div>
      {busy.length > 0 ? (
        <Alert style={{ marginTop: 12 }} type="error" showIcon message={t("workspace.busy", { chats: threadNames(busy) })} />
      ) : (
        users.length > 0 && (
          <Alert style={{ marginTop: 12 }} type="info" showIcon message={t("workspace.usedByChats", { count: users.length, chats: threadNames(users) })} />
        )
      )}
    </Modal>
  );
}
