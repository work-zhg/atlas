"use client";

/**
 * 输入框：首页与对话页共用。
 *
 * ★ 添加的文件只收集，不在这里上传：首页发第一句话时会话还没建，上传要等建好之后；对话页则
 *   在发送前上传。都交给 onSend 去做 —— 它返回 Promise 时这里显示「发送中」，失败就保留
 *   输入的文字和文件，用户不用重打。
 * ★ Enter 发送，Shift+Enter 换行；输入法选词时的 Enter 不算发送（中文用户选词会误发）。生成中 Esc 停止。
 * ★ 文件三种加法：回形针、粘贴（截图）、拖进输入框（产品走查 2026-12-17 #4）。粘贴的内容里有文字
 *   时按文字粘（从表格复制会同时带文字和图片，用户要的是文字）。
 */
import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { Icon } from "../components/Icon";
import styles from "./chat.module.css";

interface Props {
  disabled?: boolean;
  /** 正在运行 —— 发送按钮变成"停止" */
  running: boolean;
  onSend: (text: string, files: File[]) => void | Promise<void>;
  onCancel?: () => void;
  /** 底栏里添加文件按钮之后的控件（选智能体、执行前确认……） */
  toolbar?: ReactNode;
  placeholder?: string;
  /** 显示「添加文件」按钮 */
  acceptFiles?: boolean;
  autoFocus?: boolean;
  /** 首页用大号：两行起步 */
  size?: "large" | "normal";
  /** 不要外层留白（首页、调试预览自己排版） */
  bare?: boolean;
  /** 输入框下面的一行说明 */
  foot?: ReactNode;
  /** 外部要往输入框里填字（快捷问题）：值变了就填进去 */
  fill?: { text: string; seq: number };
}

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
}: Props) {
  const [value, setValue] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const filled = useRef(0);

  if (fill && fill.seq !== filled.current) {
    filled.current = fill.seq;
    // 渲染期间同步一次（不用 effect：避免先渲染旧值再闪成新值）
    if (value !== fill.text) setValue(fill.text);
    queueMicrotask(() => ref.current?.focus());
  }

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

  // 拖进来的是文件才接（拖一段文字进来照常插到输入框里）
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
    const result = onSend(text, files);
    if (result instanceof Promise) {
      setBusy(true);
      try {
        await result;
      } catch {
        return; // 调用方已提示错误；保留输入
      } finally {
        setBusy(false);
      }
    }
    setValue("");
    setFiles([]);
    // 高度是随内容长起来的，清空后要手动收回去
    if (ref.current) ref.current.style.height = "auto";
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    // 生成中按 Esc 停下（输入法选词时的 Esc 是取消选词，不算）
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
      {files.length > 0 && (
        <div className={styles.attachList}>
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
        }}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        aria-label="消息输入框"
      />
      <div className={styles.composerBar}>
        {acceptFiles && (
          <>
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
          </>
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

/**
 * 粘贴的截图浏览器一律叫 image.png：连贴几张会重名（上传到同一个目录互相覆盖），按时间改个名。
 */
function screenshotName(file: File): File {
  if (file.name && file.name !== "image.png") return file;
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  const stamp = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
  const ext = file.type === "image/jpeg" ? "jpg" : file.type.split("/")[1] || "png";
  return new File([file], `截图-${stamp}-${Math.random().toString(36).slice(2, 5)}.${ext}`, { type: file.type });
}

/** 图片附件的小图：发出去之前看一眼贴的是不是那张 */
function Thumb({ file }: { file: File }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url ? <img src={url} alt="" className={styles.attachThumb} /> : null;
}
