"use client";

import { errorText, Icon } from "@atlas/ui";
import { Alert, Dropdown, Modal, Spin } from "antd";
import { type ReactNode, useState } from "react";

import { useWorkspaceDir } from "@/api/workspace";
import chat from "@atlas/chat-ui/src/chat/chat.module.css";

import styles from "./workspace.module.css";

export const workspaceHref = (dir: string) => `/workspace?dir=${encodeURIComponent(dir)}`;

const DEFAULT_DIR = "workspace";
const BROWSE = ".browse";
const GROUP = ".workspace";

export function DirPicker({ value, onChange }: { value: string; onChange: (dir: string) => void }) {
  const [listing, setListing] = useState(false);
  const top = useWorkspaceDir("", false, listing);
  const [browsing, setBrowsing] = useState<string | null>(null);

  const folders = (top.data?.dirs ?? []).filter((f) => f.path !== DEFAULT_DIR);
  const paths = new Set(folders.map((f) => f.path));
  const current = value || DEFAULT_DIR;
  const deeper = current !== DEFAULT_DIR && !paths.has(current) ? [current] : [];

  return (
    <>
      <Dropdown
        trigger={["click"]}
        onOpenChange={(o) => o && setListing(true)}
        menu={{
          selectable: true,
          selectedKeys: [current],
          style: { maxHeight: 420, overflowY: "auto" },
          items: [
            {
              key: DEFAULT_DIR,
              icon: <Icon name="folder" size={14} />,
              label: "默认文件夹",
            },
            { type: "divider" },
            top.isPending
              ? { key: ".loading", disabled: true, label: "正在列工作空间里的目录…" }
              : top.error
                ? { key: ".error", disabled: true, label: errorText(top.error) }
                : {
                    key: GROUP,
                    type: "group" as const,
                    label: folders.length || deeper.length ? "工作空间" : "工作空间里还没有目录",
                    children: [...deeper, ...folders.map((f) => f.path)].map((path) => ({
                      key: path,
                      icon: <Icon name="folder" size={14} />,
                      label: path,
                    })),
                  },
            { type: "divider" },
            { key: BROWSE, icon: <Icon name="search" size={14} />, label: "浏览更多目录…" },
          ],
          onClick: ({ key }) => {
            if (key === DEFAULT_DIR) onChange("");
            else if (key === BROWSE) setBrowsing(value);
            else if (paths.has(key) || deeper.includes(key)) onChange(key);
          },
        }}
      >
        {value ? (
          <button type="button" className={chat.pill} aria-label="选择工作目录" title={`在 ${value} 里工作`}>
            <Icon name="folder" size={14} />
            <span style={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis" }}>{value}</span>
            <Icon name="down" size={13} />
          </button>
        ) : (
          <button type="button" className={chat.iconBtn} aria-label="选择工作目录" title="在某个文件夹里工作…">
            <Icon name="folder" size={16} />
          </button>
        )}
      </Dropdown>

      {browsing !== null && (
        <DirBrowser
          start={browsing}
          onCancel={() => setBrowsing(null)}
          onPick={(dir) => {
            onChange(dir);
            setBrowsing(null);
          }}
        />
      )}
    </>
  );
}

export function DirBrowser({
  start,
  title = "选择工作目录",
  okText = "使用这个目录",
  hint,
  refuse,
  busy,
  blocked,
  onCancel,
  onPick,
}: {
  start: string;
  title?: string;
  okText?: string;
  hint?: (dir: string) => ReactNode;
  refuse?: (dir: string) => boolean;
  busy?: boolean;
  blocked?: ReactNode;
  onCancel: () => void;
  onPick: (dir: string) => void;
}) {
  const [dir, setDir] = useState(start);
  const q = useWorkspaceDir(dir, false);
  const parts = dir ? dir.split("/") : [];

  return (
    <Modal
      open
      title={title}
      okText={okText}
      cancelText="取消"
      confirmLoading={busy}
      okButtonProps={{ disabled: !!blocked || (refuse ? refuse(dir) : !dir) }}
      onCancel={onCancel}
      onOk={() => onPick(dir)}
    >
      {blocked}
      <nav className={styles.pickCrumbs} aria-label="位置">
        <button type="button" onClick={() => setDir("")}>
          我的工作空间
        </button>
        {parts.map((p, i) => (
          <span key={i} style={{ display: "contents" }}>
            <Icon name="right" size={13} />
            <button type="button" onClick={() => setDir(parts.slice(0, i + 1).join("/"))}>
              {p}
            </button>
          </span>
        ))}
      </nav>
      <div className={styles.pickList}>
        {q.isPending ? (
          <Spin size="small" style={{ margin: 16 }} />
        ) : q.error ? (
          <Alert type="error" showIcon message={errorText(q.error)} />
        ) : q.data.dirs.length ? (
          q.data.dirs.map((f) => (
            <button key={f.path} type="button" className={styles.pickRow} onClick={() => setDir(f.path)}>
              <Icon name="folder" size={15} />
              <span className={styles.pickName}>{f.name}</span>
              <span className={styles.count}>{f.files} 项</span>
              <Icon name="right" size={14} />
            </button>
          ))
        ) : (
          <div className={styles.pickEmpty}>没有子目录</div>
        )}
      </div>
      <div className={styles.hint} style={{ marginTop: 10 }}>
        {hint ? (
          hint(dir)
        ) : dir ? (
          <span>
            用 <code>{dir}</code> 作为工作目录
          </span>
        ) : (
          "点进一个目录再使用：不能用工作空间的根目录"
        )}
      </div>
    </Modal>
  );
}

export function DirHint({ dir }: { dir: string }) {
  return (
    <span className={styles.hint}>
      <Icon name="folder" size={13} />
      <span>
        工作目录 <code>{dir}</code>：智能体能读写这个目录里的文件，看不到工作空间的其他目录
      </span>
    </span>
  );
}
