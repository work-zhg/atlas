"use client";

import { errorText, Icon, useDebounced } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { Input, Spin, type InputRef } from "antd";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import styles from "./references.module.css";
import type { ReferenceOption, ReferenceSource } from "./source";

interface Props {
  source: ReferenceSource;
  actsAs?: string;
  onPick: (ref: ChatRef) => void;
  onClose: () => void;
}

export function ReferencePicker({ source, actsAs, onPick, onClose }: Props) {
  const [typed, setTyped] = useState("");
  const [inside, setInside] = useState<ChatRef>();
  const [active, setActive] = useState(0);
  const text = useDebounced(typed.trim(), 250);
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<InputRef>(null);
  const found = useQuery({
    queryKey: ["references", source.system, text, inside?.item ?? "", actsAs ?? ""],
    queryFn: ({ signal }) => source.search({ text, inside, actsAs, signal }),
    placeholderData: (previous) => previous,
    staleTime: 10_000,
  });
  const options = found.data ?? [];

  useEffect(() => {
    let frame = 0;
    const focus = () => {
      input.current?.focus({ preventScroll: true });
      if (document.activeElement !== input.current?.input) frame = requestAnimationFrame(focus);
    };
    focus();
    return () => cancelAnimationFrame(frame);
  }, [inside]);
  useEffect(() => setActive(0), [text, inside]);
  useEffect(() => {
    list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const enter = (project?: ChatRef) => {
    setInside(project);
    setTyped("");
  };
  const choose = (option: ReferenceOption) => (option.opens ? enter(option.ref) : onPick(option.ref));

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return;
    const option = options[active];
    if (e.key === "Escape") onClose();
    else if (e.key === "ArrowDown") setActive(Math.min(active + 1, options.length - 1));
    else if (e.key === "ArrowUp") setActive(Math.max(active - 1, 0));
    else if (e.key === "Enter" && option && !found.isPlaceholderData) choose(option);
    else if (e.key === "Backspace" && !typed && inside) enter();
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div className={styles.picker} role="dialog" aria-label={`引用 ${source.name}`}>
      <div className={styles.head}>
        {inside && (
          <div className={styles.inside}>
            <button type="button" className={styles.remove} onClick={() => enter()} aria-label="返回">
              <Icon name="left" size={14} />
            </button>
            <b>{inside.name}</b>
          </div>
        )}
        <Input
          ref={input}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={onKeyDown}
          prefix={<Icon name="search" size={13} />}
          placeholder={source.prompt(Boolean(inside))}
          aria-label={source.prompt(Boolean(inside))}
        />
      </div>
      <div className={styles.list} role="listbox" ref={list}>
        {found.isPending ? (
          <Spin size="small" className={styles.state} />
        ) : found.isLoadingError ? (
          <div className={styles.state}>{errorText(found.error)}</div>
        ) : options.length === 0 ? (
          <div className={styles.state}>{text ? "没有符合条件的文件" : source.empty}</div>
        ) : (
          options.map((o, i) => (
            <div
              key={`${o.ref.item}|${o.label}`}
              role="option"
              aria-selected={i === active}
              className={styles.option}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(o)}
              title={o.label}
            >
              <Icon name={o.icon} size={14} />
              <span className={styles.label}>{o.label}</span>
              {o.hint && <span className={styles.hint}>{o.hint}</span>}
              {o.opens && <Icon name="right" size={13} />}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
