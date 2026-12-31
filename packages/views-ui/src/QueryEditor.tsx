"use client";

import { type KeyboardEvent, type Ref, useImperativeHandle, useRef } from "react";

import { insertAtCursor, moveToEnd } from "./insert";
import styles from "./query.module.css";
import { Painted } from "./QueryText";
import type { QueryLanguage } from "./tokens";

export interface QueryEditorHandle {
  insert: (text: string) => void;
}

export interface QueryEditorProps {
  ref?: Ref<QueryEditorHandle>;
  language: QueryLanguage;
  value: string;
  onChange: (value: string) => void;
  onRun: () => void;
  label: string;
  wrongLine?: number;
  readOnly?: boolean;
}

const LINE = 21;
const EDGE = 22;
const FEWEST = 9;
const SPARE = 2;

export function QueryEditor({ ref, language, value, onChange, onRun, label, wrongLine, readOnly }: QueryEditorProps) {
  const box = useRef<HTMLTextAreaElement>(null);
  const back = useRef<HTMLPreElement>(null);
  const entered = useRef(false);
  const lines = value.split("\n").length;

  useImperativeHandle(
    ref,
    () => ({
      insert: (text) => {
        const el = box.current;
        if (!el || el.readOnly) return;
        if (!entered.current) moveToEnd(el);
        insertAtCursor(el, text);
      },
    }),
    [],
  );

  const run = (e: KeyboardEvent) => {
    if (e.key !== "Enter" || !(e.metaKey || e.ctrlKey)) return;
    e.preventDefault();
    onRun();
  };

  return (
    <div className={styles.editor} style={{ height: Math.max(FEWEST, lines + SPARE) * LINE + EDGE }}>
      <div className={styles.lines} aria-hidden>
        {Array.from({ length: lines }, (_, i) => (
          <span key={i} className={i + 1 === wrongLine ? styles.wrong : undefined}>
            {i + 1}
          </span>
        ))}
      </div>
      <pre ref={back} aria-hidden>
        <Painted language={language} text={value} />
        {"\n"}
      </pre>
      <textarea
        ref={box}
        value={value}
        readOnly={readOnly}
        wrap="off"
        spellCheck={false}
        autoCapitalize="off"
        autoComplete="off"
        aria-label={label}
        onFocus={() => {
          entered.current = true;
        }}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={run}
        onScroll={(e) => {
          if (back.current) back.current.scrollLeft = e.currentTarget.scrollLeft;
        }}
      />
    </div>
  );
}
