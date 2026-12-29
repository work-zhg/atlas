"use client";

import { LanguageSelect } from "@atlas/shell-ui";
import { errorText, Icon, PersonAvatar } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Form, Input } from "antd";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { Me, PasswordRules } from "@/lib/types";

import styles from "./auth.module.css";

export function AuthCard({ children }: { children: ReactNode }) {
  return (
    <div className={styles.wrap}>
      <LanguageSelect className={styles.language} />
      <div className={styles.brand}>
        <span className={styles.logo}>A</span>Atlas
      </div>
      <div className={styles.card}>{children}</div>
      <div className={styles.foot}>{t("login.tagline")}</div>
    </div>
  );
}

export function AuthError({ error }: { error: unknown }) {
  const code = error instanceof ApiError ? error.code : "";
  const warn = ["ACCOUNT_LOCKED", "TENANT_DISABLED", "TEMP_PASSWORD_EXPIRED"].includes(code);
  return <Alert type={warn ? "warning" : "error"} showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

export function ruleList(r: PasswordRules, old: string | undefined): { label: string; ok: (p: string) => boolean }[] {
  return [
    { label: t("password.minLength", { count: r.min_len }), ok: (p) => p.length >= r.min_len },
    ...(r.need_upper ? [{ label: t("password.upper"), ok: (p: string) => /[A-Z]/.test(p) }] : []),
    ...(r.need_digit ? [{ label: t("password.digit"), ok: (p: string) => /\d/.test(p) }] : []),
    ...(r.need_symbol ? [{ label: t("password.symbol"), ok: (p: string) => /[^\p{L}\p{N}]/u.test(p) }] : []),
    ...(old ? [{ label: t("password.differs"), ok: (p: string) => p.length > 0 && p !== old }] : []),
  ];
}

export function SetPasswordForm({
  me,
  oldPassword,
  title,
  submitText,
  onDone,
  onSwitchAccount,
}: {
  me: Me;
  oldPassword?: string;
  title?: string;
  submitText: string;
  onDone: () => void;
  onSwitchAccount?: () => void;
}) {
  const qc = useQueryClient();
  const [old, setOld] = useState(oldPassword ?? "");
  const [pw1, setPw1] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState<unknown>();
  const [loading, setLoading] = useState(false);
  const rules = ruleList(me.password_rules, old || undefined);
  const ready = !!old && rules.every((r) => r.ok(pw1)) && pw1 === pw2;

  async function submit() {
    setLoading(true);
    setErr(undefined);
    try {
      await api.post("/auth/password", { old_password: old, new_password: pw1 });
      await qc.invalidateQueries({ queryKey: ["me"] });
      onDone();
    } catch (e) {
      setErr(e);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {onSwitchAccount && (
        <div className={styles.who}>
          <PersonAvatar name={me.user.name} size={32} />
          <div className="uc-grow">
            <b>{me.user.name}</b>
            <div className="uc-sub">
              {me.user.account} · {me.tenant.name}
            </div>
          </div>
          <a onClick={onSwitchAccount}>{t("password.notYou")}</a>
        </div>
      )}
      <h1 className={styles.title}>{title ?? t("password.setNew")}</h1>
      <p className={styles.sub}>
        {title ? t("password.rulesAre", { rules: me.password_policy }) : me.first_login ? t("password.firstTime") : t("password.mustChange")}
      </p>
      {err !== undefined && <AuthError error={err} />}
      <Form layout="vertical" requiredMark={false} onFinish={() => ready && void submit()}>
        {!oldPassword && (
          <Form.Item label={title ? t("password.current") : t("password.currentTemp")}>
            <Input.Password size="large" autoComplete="current-password" value={old} onChange={(e) => setOld(e.target.value)} autoFocus />
          </Form.Item>
        )}
        <Form.Item label={t("password.new")} style={{ marginBottom: 14 }}>
          <Input.Password size="large" autoComplete="new-password" value={pw1} onChange={(e) => setPw1(e.target.value)} autoFocus={!!oldPassword} />
          <div className={styles.rules} aria-live="polite">
            {rules.map((r) => (
              <span key={r.label} className={`${styles.rule} ${r.ok(pw1) ? styles.ok : ""}`}>
                <span className={styles.dot}>{r.ok(pw1) && <Icon name="check" size={10} />}</span>
                {r.label}
              </span>
            ))}
          </div>
        </Form.Item>
        <Form.Item label={t("password.confirm")}>
          <Input.Password size="large" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
          {pw2 && (
            <div className={`${styles.rule} ${pw1 === pw2 ? styles.ok : styles.bad}`} style={{ marginTop: 6 }}>
              {pw1 === pw2 ? (
                <>
                  <span className={styles.dot}>
                    <Icon name="check" size={10} />
                  </span>
                  {t("password.match")}
                </>
              ) : (
                <>
                  <Icon name="alert" size={14} />
                  {t("password.mismatch")}
                </>
              )}
            </div>
          )}
        </Form.Item>
        <Button type="primary" htmlType="submit" size="large" block loading={loading} disabled={!ready}>
          {submitText}
        </Button>
      </Form>
    </>
  );
}
