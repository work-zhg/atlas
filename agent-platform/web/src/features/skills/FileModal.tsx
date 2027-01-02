"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { App as AntdApp, Button, Modal, Skeleton, Tag } from "antd";
import { useEffect, useRef, useState } from "react";

import { type FileOf, useSkillFile } from "@/api/skill-app";
import type { Finding } from "@/api/skill-types";
import { t } from "@/i18n";
import styles from "./skills.module.css";
import { useCheckWords } from "./useCheckWords";

const LINE_HEIGHT = 21;
const ABOVE = 4;

interface FileModalProps {
  file: FileOf;
  line?: number;
  risks: Finding[];
  onSave?: (text: string) => Promise<unknown>;
  onClose: () => void;
}

export function FileModal({ file, line, risks, onSave, onClose }: FileModalProps) {
  const { message } = AntdApp.useApp();
  const words = useCheckWords();
  const q = useSkillFile(file);
  const [edited, setEdited] = useState<string>();
  const [saving, setSaving] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const original = q.data;
  const text = edited ?? original ?? "";
  const changed = edited !== undefined && edited !== original;
  const marked = new Set(changed ? [] : risks.map((one) => one.line));
  const lines = text.split("\n");

  useEffect(() => {
    if (original !== undefined && line) scroller.current?.scrollTo({ top: Math.max(0, line - ABOVE) * LINE_HEIGHT });
  }, [original, line]);

  const save = async () => {
    setSaving(true);
    try {
      await onSave?.(text);
      onClose();
    } catch (e) {
      message.error(errorText(e as Error));
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      width={980}
      title={<span className={styles.mono}>{file.path}</span>}
      maskClosable={!changed}
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>
          {onSave ? t("common.cancel") : t("common.close")}
        </Button>,
        onSave && (
          <Button key="save" type="primary" disabled={!changed} loading={saving} onClick={() => void save()}>
            {t("draft.saveAndCheck")}
          </Button>
        ),
      ]}
    >
      {risks.map((one) => (
        <div key={one.id} className={styles.hit}>
          <Tag color="error">{t("draft.line", { line: one.line })}</Tag>
          <span>{t("draft.riskAndAdvice", { title: words(one.item).title, advice: words(one.item).advice })}</span>
        </div>
      ))}
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      {q.isPending && <Skeleton active />}
      {original !== undefined && (
        <div className={styles.editor} ref={scroller}>
          <div className={styles.gutter} aria-hidden>
            {lines.map((_, i) => (
              <div key={i} data-marked={marked.has(i + 1) || undefined}>
                {i + 1}
              </div>
            ))}
          </div>
          <div className={styles.code}>
            {[...marked].map((at) => (
              <div key={at} className={styles.mark} style={{ top: 8 + (at - 1) * LINE_HEIGHT }} />
            ))}
            <textarea
              value={text}
              rows={lines.length}
              wrap="off"
              spellCheck={false}
              readOnly={!onSave}
              aria-label={file.path}
              onChange={(e) => setEdited(e.target.value)}
            />
          </div>
        </div>
      )}
    </Modal>
  );
}
