"use client";

import { Icon } from "@atlas/ui";
import { useState } from "react";

import { Markdown } from "@/components/Markdown";
import { t } from "@/i18n";

import styles from "./tasks.module.css";

export function InstructionsMessage({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={styles.given}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="clock" size={14} />
        <span>{t("task.instructionsOf")}</span>
        <Icon name={open ? "down" : "right"} size={14} />
      </button>
      {open && <Markdown>{text}</Markdown>}
    </div>
  );
}
