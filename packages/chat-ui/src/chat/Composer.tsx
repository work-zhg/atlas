"use client";

import { Icon } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import { Popover } from "antd";
import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { readDraft, saveDraft } from "../lib/draft";
import { AddMenu } from "../references/AddMenu";
import { ReferenceChip } from "../references/ReferenceChip";
import { ReferencePicker } from "../references/ReferencePicker";
import refStyles from "../references/references.module.css";
import { sourceOf, type ReferenceSource } from "../references/source";
import { useReferences } from "../references/useReferences";
import styles from "./chat.module.css";

export interface ComposerFill {
  seq: number;
  text?: string;
  refs?: ChatRef[];
}

interface Props {
  disabled?: boolean;
  running: boolean;
  onSend: (text: string, files: File[], refs: ChatRef[]) => void | Promise<void>;
  onCancel?: () => void;
  toolbar?: ReactNode;
  placeholder?: string;
  acceptFiles?: boolean;
  autoFocus?: boolean;
  size?: "large" | "normal";
  bare?: boolean;
  foot?: ReactNode;
  fill?: ComposerFill;
  draftKey?: string;
  sources?: ReferenceSource[];
  actsAs?: string;
}

const NO_SOURCES: ReferenceSource[] = [];

export function Composer({
  disabled = false,
  running,
  onSend,
  onCancel,
  toolbar,
  placeholder = "输入消息…",
  acceptFiles = false,
  autoFocus = false,
  size = "normal",
  bare = false,
  foot,
  fill,
  draftKey,
  sources = NO_SOURCES,
  actsAs,
}: Props) {
  const [value, setText] = useState("");
  const setValue = (text: string) => {
    setText(text);
    saveDraft(draftKey, text);
  };
  useEffect(() => {
    const kept = readDraft(draftKey);
    if (kept) setText((now) => now || kept);
  }, [draftKey]);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const filled = useRef(0);
  const { refs, replace: replaceRefs, add: addRef, remove: removeRef } = useReferences(draftKey);
  const [picking, setPicking] = useState<"menu" | ReferenceSource>();
  const mark = useRef<number>(undefined);

  useEffect(() => {
    if (!fill || fill.seq === filled.current) return;
    filled.current = fill.seq;
    if (fill.text !== undefined) {
      setText(fill.text);
      saveDraft(draftKey, fill.text);
    }
    if (fill.refs) replaceRefs(fill.refs);
    ref.current?.focus();
  }, [fill, draftKey, replaceRefs]);

  const openPicker = (at?: number) => {
    mark.current = at;
    setPicking(sources.length === 1 ? sources[0] : "menu");
  };
  const closePicker = () => {
    setPicking(undefined);
    ref.current?.focus();
  };
  const pick = (picked: ChatRef) => {
    addRef(picked);
    const at = mark.current;
    if (at !== undefined && value[at] === "@") setValue(value.slice(0, at) + value.slice(at + 1));
    closePicker();
  };
  const unreadable = [...new Set(refs.map((r) => r.system))].filter((system) => !sources.some((s) => s.system === system));

  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const canAttach = acceptFiles && !disabled && !busy;
  const addFiles = (picked: File[]) => {
    if (picked.length) setFiles((prev) => [...prev, ...picked]);
  };

  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    if (!canAttach || e.clipboardData.types.includes("text/plain")) return;
    const pasted = Array.from(e.clipboardData.files);
    if (!pasted.length) return;
    e.preventDefault();
    addFiles(pasted.map(screenshotName));
  };

  const hasFiles = (e: DragEvent) => canAttach && e.dataTransfer.types.includes("Files");
  const dropHandlers = {
    onDragEnter: (e: DragEvent<HTMLDivElement>) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      dragDepth.current += 1;
      setDragging(true);
    },
    onDragOver: (e: DragEvent<HTMLDivElement>) => {
      if (hasFiles(e)) e.preventDefault();
    },
    onDragLeave: (e: DragEvent<HTMLDivElement>) => {
      if (!hasFiles(e)) return;
      dragDepth.current = Math.max(0, dragDepth.current - 1);
      if (dragDepth.current === 0) setDragging(false);
    },
    onDrop: (e: DragEvent<HTMLDivElement>) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      dragDepth.current = 0;
      setDragging(false);
      addFiles(Array.from(e.dataTransfer.files));
    },
  };

  const grow = (el: HTMLTextAreaElement) => {
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  };

  const submit = async () => {
    const text = value.trim();
    if (!text || running || disabled || busy) return;
    const result = onSend(text, files, refs);
    if (result instanceof Promise) {
      setBusy(true);
      try {
        await result;
      } catch {
        return;
      } finally {
        setBusy(false);
      }
    }
    setValue("");
    setFiles([]);
    replaceRefs([]);
    if (ref.current) ref.current.style.height = "auto";
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape" && running && onCancel && !e.nativeEvent.isComposing) {
      e.preventDefault();
      onCancel();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  };

  const box = (
    <div className={styles.composerInner} style={{ position: "relative" }} {...dropHandlers}>
      {dragging && (
        <div className={styles.dropMask}>
          <Icon name="upload" size={18} />
          松开上传
        </div>
      )}
      {(files.length > 0 || refs.length > 0) && (
        <div className={styles.attachList}>
          {refs.map((r) => (
            <ReferenceChip key={`${r.system}|${r.item}|${r.quote ?? ""}`} value={r} onRemove={() => removeRef(r)} />
          ))}
          {files.map((f, i) => (
            <span key={`${f.name}-${i}`} className={styles.attachChip} title={f.name}>
              {f.type.startsWith("image/") ? <Thumb file={f} /> : <Icon name="file" size={13} />}
              <span>{f.name}</span>
              <button
                type="button"
                className={styles.iconBtn}
                style={{ width: 18, height: 18 }}
                onClick={() => setFiles(files.filter((_, j) => j !== i))}
                aria-label={`移除 ${f.name}`}
              >
                <Icon name="x" size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
      {unreadable.map((system) => (
        <div key={system} className={refStyles.warning}>
          当前智能体没有启用「{sourceOf(system)?.name ?? system}」技能，读不到引用的内容
        </div>
      ))}
      <textarea
        ref={ref}
        className={styles.composerInput}
        rows={size === "large" ? 2 : 1}
        style={size === "large" ? { minHeight: 56 } : undefined}
        value={value}
        disabled={disabled}
        placeholder={placeholder}
        autoFocus={autoFocus}
        onChange={(e) => {
          setValue(e.target.value);
          grow(e.target);
          const at = e.target.selectionStart - 1;
          const typed = (e.nativeEvent as InputEvent).data === "@";
          if (sources.length && typed && !/[A-Za-z0-9]/.test(e.target.value[at - 1] ?? "")) openPicker(at);
        }}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        aria-label="消息输入框"
      />
      <div className={styles.composerBar}>
        {sources.length > 0 ? (
          <Popover
            open={picking !== undefined}
            onOpenChange={(open) => {
              mark.current = undefined;
              setPicking(open ? "menu" : undefined);
            }}
            trigger="click"
            placement="topLeft"
            arrow={false}
            destroyOnHidden
            styles={{ body: { padding: 0 } }}
            content={
              typeof picking === "object" ? (
                <ReferencePicker source={picking} actsAs={actsAs} onPick={pick} onClose={closePicker} />
              ) : (
                <AddMenu
                  sources={sources}
                  onSource={setPicking}
                  onFile={
                    acceptFiles
                      ? () => {
                          setPicking(undefined);
                          fileRef.current?.click();
                        }
                      : undefined
                  }
                />
              )
            }
          >
            <button type="button" className={styles.iconBtn} title="引用或添加文件" aria-label="引用或添加文件" disabled={disabled || busy}>
              <Icon name="plus" size={17} />
            </button>
          </Popover>
        ) : (
          acceptFiles && (
            <button
              type="button"
              className={styles.iconBtn}
              title="添加文件（也可以粘贴截图、把文件拖进来）"
              aria-label="添加文件"
              disabled={disabled || busy}
              onClick={() => fileRef.current?.click()}
            >
              <Icon name="clip" size={17} />
            </button>
          )
        )}
        {acceptFiles && (
          <input
            ref={fileRef}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              addFiles(Array.from(e.target.files ?? []));
              e.target.value = "";
            }}
          />
        )}
        {toolbar}
        {running && onCancel ? (
          <button type="button" className={`${styles.send} ${styles.stopBtn}`} onClick={onCancel} title="停止" aria-label="停止">
            <Icon name="stop" size={14} />
          </button>
        ) : (
          <button
            type="button"
            className={styles.send}
            disabled={disabled || busy || running || !value.trim()}
            onClick={() => void submit()}
            title="发送"
            aria-label="发送"
          >
            {busy ? <span className={styles.spin} style={{ borderColor: "rgba(255,255,255,.4)", borderTopColor: "#fff" }} /> : <Icon name="up" size={16} />}
          </button>
        )}
      </div>
    </div>
  );

  if (bare) return box;
  return (
    <div className={styles.composer}>
      {box}
      {foot && <div className={styles.composerFoot}>{foot}</div>}
    </div>
  );
}

function screenshotName(file: File): File {
  if (file.name && file.name !== "image.png") return file;
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  const stamp = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
  const ext = file.type === "image/jpeg" ? "jpg" : file.type.split("/")[1] || "png";
  return new File([file], `截图-${stamp}-${Math.random().toString(36).slice(2, 5)}.${ext}`, { type: file.type });
}

function Thumb({ file }: { file: File }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img src={url} alt="" className={styles.attachThumb} /> : null;
}
