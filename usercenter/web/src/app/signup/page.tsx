"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Checkbox, Form, Input, Spin } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorBox, Icon, Rich } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";

import { t } from "@/i18n";
import { AuthCard, AuthError, ruleList } from "@/components/auth/AuthCard";
import styles from "@/components/auth/auth.module.css";
import { api, authApi } from "@/lib/api";
import { goNext, nextTarget, rememberTenant, withNext } from "@/lib/session";
import { signupApi, type SignupForm } from "@/lib/signup";
import type { AppInfo } from "@/lib/types";

const CODE_RE = /^[a-z][a-z0-9-]{1,31}$/;
const FIELDS = ["company_name", "code", "admin_name", "account", "password", "accept_terms"] as const;

interface Values extends SignupForm {
  password2: string;
}

interface Done {
  tenantName: string;
  code: string;
  account: string;
  loggedIn: boolean;
  atlas: string | null;
}

export default function SignupPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const [form] = Form.useForm<Values>();
  const status = useQuery({ queryKey: ["signup-status"], queryFn: signupApi.status });
  const policy = useQuery({
    queryKey: ["password-policy"],
    queryFn: () => api.get("/auth/password-policy"),
  });
  const [err, setErr] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState<{ code: string; ok: boolean; reason: string | null } | null>(null);
  const [waiting, setWaiting] = useState<{ receipt: string; values: Values } | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [pw, setPw] = useState("");
  const [hasNext, setHasNext] = useState(false);
  const checking = useRef<string | null>(null);
  useEffect(() => setHasNext(!!nextTarget()), []);

  async function checkCode() {
    const raw = (form.getFieldValue("code") as string | undefined)?.trim().toLowerCase() ?? "";
    if (!CODE_RE.test(raw) || checking.current === raw) return;
    checking.current = raw;
    try {
      const r = await signupApi.checkCode(raw);
      setCode({ code: raw, ok: r.available, reason: r.reason });
      form.setFields([{ name: "code", errors: r.available ? [] : [r.reason ?? t("signup.unusable")] }]);
    } catch (e) {
      setCode(null);
      if (e instanceof ApiError && e.status === 429) form.setFields([{ name: "code", errors: [e.message] }]);
    } finally {
      checking.current = null;
    }
  }

  async function enter(v: Values, tenantCode: string) {
    let loggedIn = false;
    let atlas: string | null = null;
    try {
      await authApi.post("/auth/login", { account: v.account.trim(), password: v.password, tenant: tenantCode });
      rememberTenant(tenantCode, v.company_name.trim());
      qc.removeQueries({ queryKey: ["me"] });
      loggedIn = true;
      const apps = await api.get("/me/apps").catch(() => [] as AppInfo[]);
      atlas = apps.find((a) => a.code === "atlas")?.home_url ?? apps.find((a) => a.home_url)?.home_url ?? null;
    } catch {
    }
    form.resetFields();
    setPw("");
    setDone({ tenantName: v.company_name.trim(), code: tenantCode, account: v.account.trim(), loggedIn, atlas });
  }

  async function submit(v: Values) {
    setBusy(true);
    setErr(undefined);
    try {
      const out = await signupApi.submit({
        company_name: v.company_name,
        code: v.code.trim().toLowerCase(),
        admin_name: v.admin_name,
        account: v.account,
        password: v.password,
        accept_terms: !!v.accept_terms,
      });
      if (out.status === "OPENING") setWaiting({ receipt: out.receipt, values: v });
      else await enter(v, out.tenant_code);
    } catch (e) {
      const field = e instanceof ApiError ? FIELDS.find((f) => f === e.details.field) : undefined;
      if (field) form.setFields([{ name: field, errors: [(e as ApiError).message] }]);
      else setErr(e);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!waiting) return;
    let stop = false;
    const tick = async () => {
      try {
        const r = await signupApi.result(waiting.receipt);
        if (stop) return;
        if (r.status === "READY" || r.status === "DONE") {
          setWaiting(null);
          await enter(waiting.values, r.tenant_code);
          return;
        }
        if (r.status === "VOID") {
          setWaiting(null);
          setErr(new Error(t("signup.notCreated")));
          return;
        }
      } catch {
      }
      if (!stop) timer = setTimeout(() => void tick(), 3000);
    };
    let timer = setTimeout(() => void tick(), 3000);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting]);

  if (status.isLoading || policy.isLoading)
    return (
      <AuthCard>
        <div style={{ textAlign: "center", padding: 24 }}>
          <Spin />
        </div>
      </AuthCard>
    );

  if (done)
    return (
      <AuthCard>
        <div className={styles.done}>
          <div className={styles.doneIcon}>
            <Icon name="check" size={24} />
          </div>
          <h1 className={styles.title}>{t("signup.done")}</h1>
          <p className={styles.sub} style={{ marginBottom: 0 }}>
            {t("signup.created", { name: done.tenantName })}
          </p>
          <div className={styles.codeBox}>
            <div className="uc-sub">{t("signup.rememberCode")}</div>
            <div className={styles.codeBig}>{done.code}</div>
          </div>
          <p className="uc-sub" style={{ marginTop: 0 }}>
            <Rich>{t.rich("signup.youAreAdmin", { account: <b className="uc-mono">{done.account}</b> })}</Rich>
          </p>
        </div>
        <div className={styles.next}>
          <b>{t("signup.ready")}</b>
          <div style={{ marginTop: 4 }}>{t("signup.readyNote")}</div>
        </div>
        {done.loggedIn ? (
          <>
            <Button type="primary" size="large" block onClick={() => (goNext() ? undefined : window.location.assign(done.atlas ?? "/"))}>
              {t("signup.enter")}
            </Button>
            <div className={styles.signup}>
              <Rich>{t.rich("signup.addPeople", { a: (said) => <Link href="/users">{said}</Link> })}</Rich>
            </div>
          </>
        ) : (
          <Button type="primary" size="large" block onClick={() => router.replace(withNext("/login"))}>
            {t("login.go")}
          </Button>
        )}
      </AuthCard>
    );

  if (!status.data)
    return (
      <AuthCard>
        <h1 className={styles.title}>{t("signup.title")}</h1>
        <ErrorBox error={status.error} onRetry={() => void status.refetch()} />
      </AuthCard>
    );

  if (!status.data.enabled)
    return (
      <AuthCard>
        <h1 className={styles.title}>{t("signup.title")}</h1>
        <p className={styles.sub}>{t("signup.closed")}</p>
        <Button size="large" block onClick={() => router.replace(withNext("/login"))}>
          {t("login.back")}
        </Button>
      </AuthCard>
    );

  if (waiting)
    return (
      <AuthCard>
        <div className={styles.done}>
          <Spin size="large" />
          <h1 className={styles.title} style={{ marginTop: 16 }}>
            {t("signup.confirming")}
          </h1>
          <p className={styles.sub}>{t("signup.confirmingNote")}</p>
        </div>
      </AuthCard>
    );

  const rules = policy.data ? ruleList(policy.data.password_rules, undefined) : [];
  const terms = status.data.terms_url;
  return (
    <AuthCard>
      {hasNext && (
        <div className={styles.from}>
          <Icon name="arrowRight" size={14} />
          {t("signup.backAfter")}
        </div>
      )}
      <h1 className={styles.title}>{t("signup.title")}</h1>
      <p className={styles.sub}>{t("signup.about")}</p>
      {err !== undefined && <AuthError error={err} />}
      <Form<Values> form={form} layout="vertical" requiredMark={false} onFinish={(v) => void submit(v)}>
        <Form.Item name="company_name" label={t("signup.orgName")} rules={[{ required: true, whitespace: true, message: t("signup.enterOrgName") }, { max: 64, message: t("signup.max64") }]}>
          <Input size="large" autoComplete="organization" autoFocus placeholder={t("signup.orgNameExample")} />
        </Form.Item>
        <Form.Item
          name="code"
          label={t("signup.orgCode")}
          validateTrigger={["onBlur", "onSubmit"]}
          rules={[{ required: true, message: t("signup.enterOrgCode") }, { pattern: CODE_RE, message: t("signup.orgCodeRule") }]}
          extra={code?.ok && code.code === form.getFieldValue("code")?.trim().toLowerCase() ? <span className={styles.codeOk}>{t("signup.available")}</span> : t("signup.orgCodeHint")}
          normalize={(v: string) => v.toLowerCase()}
        >
          <Input size="large" className="uc-mono" placeholder={t("signup.orgCodeExample")} onBlur={() => void checkCode()}
            onChange={() => {
              setCode(null);
              form.setFields([{ name: "code", errors: [] }]);
            }}
          />
        </Form.Item>
        <Form.Item name="admin_name" label={t("signup.yourName")} rules={[{ required: true, whitespace: true, message: t("signup.enterYourName") }, { max: 32, message: t("signup.max32") }]}>
          <Input size="large" autoComplete="name" />
        </Form.Item>
        <Form.Item name="account" label={t("common.account")} rules={[{ required: true, message: t("signup.enterAccount") }]} extra={t("signup.accountRule")}>
          <Input size="large" autoComplete="username" />
        </Form.Item>
        <Form.Item
          name="password"
          label={t("common.password")}
          style={{ marginBottom: 14 }}
          rules={[{ required: true, message: t("signup.setPassword") }, { validator: (_, v: string) => (rules.every((r) => r.ok(v ?? "")) ? Promise.resolve() : Promise.reject(new Error(t("signup.weakPassword")))) }]}
        >
          <Input.Password size="large" autoComplete="new-password" onChange={(e) => setPw(e.target.value)} />
        </Form.Item>
        <div className={styles.rules} style={{ margin: "-6px 0 14px" }} aria-live="polite">
          {rules.map((r) => (
            <span key={r.label} className={`${styles.rule} ${r.ok(pw) ? styles.ok : ""}`}>
              <span className={styles.dot}>{r.ok(pw) && <Icon name="check" size={10} />}</span>
              {r.label}
            </span>
          ))}
        </div>
        <Form.Item
          name="password2"
          label={t("signup.repeatPassword")}
          dependencies={["password"]}
          rules={[
            { required: true, message: t("signup.enterAgain") },
            ({ getFieldValue }) => ({
              validator: (_, v: string) => (!v || v === getFieldValue("password") ? Promise.resolve() : Promise.reject(new Error(t("password.mismatch")))),
            }),
          ]}
        >
          <Input.Password size="large" autoComplete="new-password" />
        </Form.Item>
        {terms && (
          <Form.Item
            name="accept_terms"
            valuePropName="checked"
            rules={[{ validator: (_, v: boolean) => (v ? Promise.resolve() : Promise.reject(new Error(t("signup.acceptTerms")))) }]}
          >
            <Checkbox>
              <Rich>{t.rich("signup.agree", { a: (said) => <a href={terms} target="_blank" rel="noreferrer">{said}</a> })}</Rich>
            </Checkbox>
          </Form.Item>
        )}
        <Button type="primary" htmlType="submit" size="large" block loading={busy}>
          {t("signup.create")}
        </Button>
      </Form>
      <div className={styles.signup}>
        <Rich>{t.rich("signup.haveOrg", { a: (said) => <Link href={withNext("/login")}>{said}</Link> })}</Rich>
      </div>
    </AuthCard>
  );
}
