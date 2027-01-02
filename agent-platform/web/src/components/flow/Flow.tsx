"use client";

import { ErrorBox, Icon, type IconName, PageHead } from "@atlas/ui";
import { Radio, Skeleton, Steps } from "antd";
import { type ReactNode, useState } from "react";

import { t } from "@/i18n";
import styles from "./flow.module.css";

interface FlowProps {
  title: ReactNode;
  tags?: ReactNode;
  back: string;
  extra?: ReactNode;
  steps?: StepsLineProps;
  foot?: ReactNode;
  children: ReactNode;
}

export function Flow({ title, tags, back, extra, steps, foot, children }: FlowProps) {
  return (
    <div className={styles.page}>
      <div className={styles.scroll}>
        <div className={styles.column}>
          <PageHead title={title} tags={tags} back={back} extra={extra} />
          {steps && <StepsLine {...steps} />}
          {children}
        </div>
      </div>
      {foot && (
        <footer className={styles.foot}>
          <div>{foot}</div>
        </footer>
      )}
    </div>
  );
}

interface WaitingProps {
  title: string;
  back: string;
  error?: unknown;
  onRetry?: () => void;
}

export function Waiting({ title, back, error, onRetry }: WaitingProps) {
  return (
    <Flow title={title} back={back}>
      {error ? <ErrorBox error={error} onRetry={onRetry} /> : <Skeleton active />}
    </Flow>
  );
}

export interface Step {
  title: string;
  hint?: string;
}

interface StepsLineProps {
  names: readonly Step[];
  current: number;
  hints?: boolean;
}

function StepsLine({ names, current, hints }: StepsLineProps) {
  return (
    <Steps
      className={styles.steps}
      size="small"
      current={current}
      items={names.map((one) => ({ title: one.title, description: hints ? one.hint : undefined }))}
    />
  );
}

export function StepCards({ names }: { names: readonly Step[] }) {
  return (
    <ol className={styles.cards}>
      {names.map((one, i) => (
        <li key={one.title}>
          <b>
            <span className={styles.number}>{i + 1}</span>
            {one.title}
          </b>
          <p>{one.hint}</p>
        </li>
      ))}
    </ol>
  );
}

export function Welcome({ title, children }: { title: ReactNode; children?: ReactNode }) {
  return (
    <div className={styles.welcome}>
      <b>{title}</b>
      {children}
    </div>
  );
}

export function Block({ children, center }: { children: ReactNode; center?: boolean }) {
  return <section className={center ? `${styles.block} ${styles.center}` : styles.block}>{children}</section>;
}

export function Heading({ children, extra }: { children: ReactNode; extra?: ReactNode }) {
  return (
    <h2 className={styles.heading}>
      {children}
      {extra}
    </h2>
  );
}

export function Fold({ title, note, children }: { title: ReactNode; note?: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <section className={styles.block}>
      <button type="button" className={styles.foldHead} aria-expanded={open} onClick={() => setOpen(!open)}>
        <b>{title}</b>
        <span className={styles.note}>{note}</span>
        <span className={styles.foldToggle}>{open ? t("common.collapse") : t("flow.expand")}</span>
      </button>
      {open && <div className={styles.foldBody}>{children}</div>}
    </section>
  );
}

interface Choice<V> {
  value: V;
  title: string;
  hint: string;
}

interface ChoicesProps<V> {
  label: string;
  value: V;
  options: readonly Choice<V>[];
  disabled?: boolean;
  onChange: (value: V) => void;
}

export function Choices<V extends string>({ label, value, options, disabled, onChange }: ChoicesProps<V>) {
  return (
    <Radio.Group
      className={styles.choices}
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value as V)}
    >
      {options.map((one) => (
        <Radio key={one.value} value={one.value} className={styles.choice}>
          <b>{one.title}</b>
          <span className={styles.note}>{one.hint}</span>
        </Radio>
      ))}
    </Radio.Group>
  );
}

const TONE_ICON = { good: "check", warn: "alert", stop: "alert", plain: "alert" } as const;

interface NoticeProps {
  tone: keyof typeof TONE_ICON;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  busy?: boolean;
}

export function Notice({ tone, title, children, action, busy }: NoticeProps) {
  return (
    <div className={styles.notice} data-tone={tone} role={tone === "stop" ? "alert" : "status"}>
      {busy ? <Spinner /> : <Icon name={TONE_ICON[tone]} size={16} />}
      <div className={styles.noticeMain}>
        <b>{title}</b>
        {children && <div>{children}</div>}
      </div>
      {action && <div className={styles.noticeAction}>{action}</div>}
    </div>
  );
}

export function Spinner() {
  return <span className={styles.spinner} aria-hidden />;
}

export function Milestone({ icon, tone, title, children }: { icon: IconName; tone: "good" | "warn"; title: ReactNode; children?: ReactNode }) {
  return (
    <Block center>
      <span className={styles.badge} data-tone={tone}>
        <Icon name={icon} size={24} />
      </span>
      <b className={styles.milestone}>{title}</b>
      {children}
    </Block>
  );
}

export function Said({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={styles.said}>
      <div className={styles.label}>{label}</div>
      <div className={styles.text}>{children}</div>
    </div>
  );
}

export function Facts({ items }: { items: { label: string; value: ReactNode }[] }) {
  return (
    <dl className={styles.facts}>
      {items.map((one) => (
        <div key={one.label}>
          <dt>{one.label}</dt>
          <dd>{one.value}</dd>
        </div>
      ))}
    </dl>
  );
}
