"use client";

import { Icon } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import { t } from "../i18n";
import { readDraft, saveDraft } from "../lib/draft";
import { ReferenceChip } from "../references/ReferenceChip";
import refStyles from "../references/references.module.css";
import { sourceOf, type ReferenceSource } from "../references/source";
import type { References } from "../references/useReferences";
import styles from "./chat.module.css";

export interface ComposerFill {
  seq: number;
  text?: string;
  add?: boolean;
}

interface Props {
  disabled?: boolean;
  running: boolean;
  interject?: boolean;
  sending?: boolean;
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
  above?: ReactNode;
  draftKey?: string;
  sources?: ReferenceSource[];
  references?: References;
}

const NO_SOURCES: ReferenceSource[] = [];
const NO_REFS: ChatRef[] = [];

function grow(el: HTMLTextAreaElement): void {
  el.style.height = "auto";
  el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
}

export function Composer({
  disabled = false,
  running,
  interject = false,
  sending = false,
  onSend,
  onCancel,
  toolbar,
  placeholder = t("composer.placeholder"),
  acceptFiles = false,
  autoFocus = false,
  size = "normal",
  bare = false,
  foot,
  fill,
  above,
  draftKey,
  sources = NO_SOURCES,
  references,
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
  const refs = references?.refs ?? NO_REFS;

  useEffect(() => {
    if (!fill || fill.seq === filled.current) return;
    filled.current = fill.seq;
    if (fill.text !== undefined) {
      const kept = fill.add ? (ref.current?.value.trim() ?? "") : "";
      const text = kept ? `${kept}\n${fill.text}` : fill.text;
      setText(text);
      saveDraft(draftKey, text);
    }
    ref.current?.focus();
  }, [fill, draftKey]);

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

  const submit = async () => {
    const text = value.trim();
    if (!text || (running && !interject) || disabled || busy) return;
    const result = onSend(text, files, refs);
    setValue("");
    if (result instanceof Promise) {
      setBusy(true);
      try {
        await result;
      } catch {
        const typed = ref.current?.value.trim();
        setValue(typed ? `${text}\n${typed}` : text);
        return;
      } finally {
        setBusy(false);
      }
    }
    setFiles((now) => now.filter((f) => !files.includes(f)));
    refs.forEach((r) => references?.remove(r));
  };

  useEffect(() => {
    if (!ref.current) return;
    if (value) grow(ref.current);
    else ref.current.style.height = "auto";
  }, [value]);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape" && running && onCancel && !value && !e.nativeEvent.isComposing) {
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
          {t("composer.dropToUpload")}
        </div>
      )}
      {!sending && (files.length > 0 || refs.length > 0) && (
        <div className={styles.attachList}>
          {refs.map((r) => (
            <ReferenceChip key={`${r.system}|${r.item}|${r.quote ?? ""}`} value={r} onRemove={() => references?.remove(r)} />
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
                aria-label={t("composer.removeFile", { name: f.name })}
              >
                <Icon name="x" size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
      {unreadable.map((system) => (
        <div key={system} className={refStyles.warning}>
          {t("composer.skillMissing", { name: sourceOf(system)?.name ?? system })}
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
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        aria-label={t("composer.inputLabel")}
      />
      <div className={styles.composerBar}>
        {acceptFiles && (
          <button
            type="button"
            className={styles.iconBtn}
            title={t("composer.addFilesHint")}
            aria-label={t("composer.addFiles")}
            disabled={disabled || busy}
            onClick={() => fileRef.current?.click()}
          >
            <Icon name="clip" size={17} />
          </button>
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
        {running && onCancel && (
          <button type="button" className={`${styles.send} ${styles.stopBtn}`} onClick={onCancel} title={t("common.stop")} aria-label={t("common.stop")}>
            <Icon name="stop" size={14} />
          </button>
        )}
        {(!running || !onCancel || (interject && (busy || value.trim()))) && (
          <button
            type="button"
            className={styles.send}
            disabled={disabled || busy || (running && !interject) || !value.trim()}
            onClick={() => void submit()}
            title={running ? t("input.sendWhileRunning") : t("common.send")}
            aria-label={t("common.send")}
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
      {above}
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
  return new File([file], t("composer.screenshotName", { stamp, random: Math.random().toString(36).slice(2, 5), ext }), { type: file.type });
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
