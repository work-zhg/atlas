"use client";

import { Icon, Rich } from "@atlas/ui";
import { locale, savedLocale } from "@atlas/web-core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Form, Input, Popover } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { t } from "@/i18n";
import { AuthCard, AuthError, SetPasswordForm } from "@/components/auth/AuthCard";
import styles from "@/components/auth/auth.module.css";
import { SquareIcon } from "@/components/common";
import { api, authApi, BASE_PATH } from "@/lib/api";
import { goNext, nextTarget, rememberTenant, rememberedTenant, useMe, withNext, type RememberedTenant } from "@/lib/session";
import { signupApi } from "@/lib/signup";
import type { Me } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [err, setErr] = useState<unknown>();
  const [loading, setLoading] = useState(false);
  const [caps, setCaps] = useState(false);
  const [tenant, setTenant] = useState<RememberedTenant | null>(null);
  const [step, setStep] = useState<{ me: Me; old: string } | null>(null);
  const [hasNext, setHasNext] = useState(false);
  const submitting = useRef(false);
  useEffect(() => {
    setTenant(rememberedTenant());
    setHasNext(!!nextTarget());
  }, []);
  const needTenant = useQuery({
    queryKey: ["tenant-required"],
    queryFn: () => api.get("/auth/tenant-required"),
  });
  const signup = useQuery({ queryKey: ["signup-status"], queryFn: signupApi.status, staleTime: 60_000 });
  const me = useMe();
  useEffect(() => {
    if (me.data?.must_change_password && !step && !submitting.current) router.replace(withNext("/change-password"));
  }, [me.data, step, router]);

  function done() {
    if (goNext()) return;
    if (savedLocale() && savedLocale() !== locale()) window.location.assign(`${BASE_PATH}/`);
    else router.replace("/");
  }

  async function submit(values: { tenant?: string; account: string; password: string }) {
    submitting.current = true;
    setLoading(true);
    setErr(undefined);
    const code = needTenant.data?.required ? (tenant?.code ?? values.tenant?.trim().toLowerCase()) : undefined;
    try {
      const r = await authApi.post("/auth/login", { account: values.account, password: values.password, tenant: code, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
      qc.removeQueries({ queryKey: ["me"] });
      const who = await qc.fetchQuery({ queryKey: ["me"], queryFn: () => api.get("/auth/me") });
      if (code) rememberTenant(code, who.tenant.name);
      if (r.must_change_password) setStep({ me: who, old: values.password });
      else done();
    } catch (e) {
      setErr(e);
    } finally {
      submitting.current = false;
      setLoading(false);
    }
  }

  async function switchAccount() {
    await authApi.post("/auth/logout").catch(() => undefined);
    qc.clear();
    setStep(null);
  }

  const onKey = (e: KeyboardEvent) => setCaps(e.getModifierState("CapsLock"));

  if (step)
    return (
      <AuthCard>
        <SetPasswordForm me={step.me} oldPassword={step.old} submitText={t("password.setAndEnter")} onDone={done} onSwitchAccount={() => void switchAccount()} />
      </AuthCard>
    );

  const showTenantInput = needTenant.data?.required && !tenant;
  const soleTenant = needTenant.data?.required ? null : needTenant.data?.tenant;
  return (
    <AuthCard>
      {hasNext && (
        <div className={styles.from}>
          <Icon name="arrowRight" size={14} />
          {t("login.backAfter")}
        </div>
      )}
      <h1 className={styles.title}>{t("login.signIn")}</h1>
      <p className={styles.sub}>{t("login.about")}</p>
      {err !== undefined && <AuthError error={err} />}
      <Form layout="vertical" onFinish={submit} requiredMark={false}>
        {needTenant.data?.required && tenant && (
          <Form.Item label={t("common.organization")}>
            <div className={styles.tenant}>
              <SquareIcon icon="building" size={32} />
              <div className="uc-grow">
                <b>{tenant.name ?? tenant.code}</b>
                <div className="uc-sub uc-mono">{tenant.code}</div>
              </div>
              <a onClick={() => setTenant(null)}>{t("common.replace")}</a>
            </div>
          </Form.Item>
        )}
        {soleTenant && (
          <Form.Item label={t("common.organization")}>
            <div className={styles.tenant}>
              <SquareIcon icon="building" size={32} />
              <b className="uc-grow">{soleTenant.name}</b>
            </div>
          </Form.Item>
        )}
        {showTenantInput && (
          <Form.Item name="tenant" label={t("common.organizationCode")} rules={[{ required: true, message: t("login.enterOrg") }]}>
            <Input size="large" autoComplete="organization" autoFocus placeholder={t("login.orgHint")} />
          </Form.Item>
        )}
        <Form.Item name="account" label={t("common.account")} rules={[{ required: true, message: t("login.enterAccount") }]}>
          <Input size="large" autoComplete="username" autoFocus={!showTenantInput} onKeyUp={onKey} />
        </Form.Item>
        <Form.Item
          name="password"
          label={t("common.password")}
          rules={[{ required: true, message: t("login.enterPassword") }]}
          extra={caps ? <span className={styles.caps}>{t("login.capsLock")}</span> : undefined}
        >
          <Input.Password size="large" autoComplete="current-password" onKeyUp={onKey} onKeyDown={onKey} />
        </Form.Item>
        <Button type="primary" htmlType="submit" size="large" block loading={loading}>
          {t("login.signIn")}
        </Button>
      </Form>
      <div className={styles.help}>
        <Popover
          trigger="click"
          content={<div style={{ maxWidth: 260 }}>{t("login.forgotHint")}</div>}
        >
          <a>{t("login.forgot")}</a>
        </Popover>
        {showTenantInput && <span className="uc-muted">{t("login.askOrgCode")}</span>}
      </div>
      {signup.data?.enabled && (
        <div className={styles.signup}>
          <Rich>{t.rich("login.noOrg", { a: (said) => <Link href={withNext("/signup")}>{said}</Link> })}</Rich>
        </div>
      )}
    </AuthCard>
  );
}
