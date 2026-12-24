"use client";

/**
 * 注册新企业（c4-model/opscenter/design-tenant-signup.html）：一张表单 + 一张注册成功卡片，和登录页同一张卡片。
 *
 * - 办注册的是运营中心（lib/signup.ts，不用登录）：按运营人员定好的注册方案开通，提交即开通，不做验证。
 *   注册人就是这个企业的管理员。
 * - 企业代码离开输入框就问能不能用；密码按用户中心的规则逐条打勾（不用登录也能取规则）。
 * - 成功后用刚填的账号密码登录（和平时登录一样），记住这个企业；第一步没等到确认时凭回执隔几秒查一次结果。
 * ★ 密码只在内存里：登录用完就丢，不写进 localStorage、地址栏。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Checkbox, Form, Input, Spin } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorBox, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";

import { AuthCard, AuthError, ruleList } from "@/components/auth/AuthCard";
import styles from "@/components/auth/auth.module.css";
import { api, authApi } from "@/lib/api";
import { goNext, nextTarget, rememberTenant, withNext } from "@/lib/session";
import { signupApi, type SignupForm } from "@/lib/signup";
import type { AppInfo } from "@/lib/types";

/** 和用户中心的企业代码规则一致 */
const CODE_RE = /^[a-z][a-z0-9-]{1,31}$/;
/** 表单字段（后端按这些名字标出错的地方） */
const FIELDS = ["company_name", "code", "admin_name", "account", "password", "accept_terms"] as const;

interface Values extends SignupForm {
  password2: string;
}

interface Done {
  tenantName: string;
  code: string;
  account: string;
  /** 登录没成功（极少见）：让他自己去登录页 */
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
      form.setFields([{ name: "code", errors: r.available ? [] : [r.reason ?? "不能用"] }]);
    } catch (e) {
      // 查不了（限频等）不挡提交：提交时还会再查一次
      setCode(null);
      if (e instanceof ApiError && e.status === 429) form.setFields([{ name: "code", errors: [e.message] }]);
    } finally {
      checking.current = null;
    }
  }

  /** 企业建好了：用刚填的账号密码登录，像登录成功时一样记住这个企业 */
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
      /* 登录没成功：成功卡片上让他去登录页 */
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

  // 第一步没等到用户中心回答：后台在确认，隔几秒查一次结果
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
          setErr(new Error("企业没有建成，请再提交一次"));
          return;
        }
      } catch {
        /* 暂时查不到：接着等 */
      }
      if (!stop) timer = setTimeout(() => void tick(), 3000);
    };
    let timer = setTimeout(() => void tick(), 3000);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
    // enter 每次渲染都是新的，只按 waiting 起停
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
          <h1 className={styles.title}>注册成功</h1>
          <p className={styles.sub} style={{ marginBottom: 0 }}>
            「{done.tenantName}」已创建
          </p>
          <div className={styles.codeBox}>
            <div className="uc-sub">你的企业代码，登录时要填，请记下来：</div>
            <div className={styles.codeBig}>{done.code}</div>
          </div>
          <p className="uc-sub" style={{ marginTop: 0 }}>
            你是这个企业的管理员，账号 <b className="uc-mono">{done.account}</b>
          </p>
        </div>
        <div className={styles.next}>
          <b>进去后第一件事</b>
          <div style={{ marginTop: 4 }}>登记一个模型，需要你自己准备一个模型的 API Key；然后就能一键建好通用助手</div>
        </div>
        {done.loggedIn ? (
          <>
            <Button type="primary" size="large" block onClick={() => (goNext() ? undefined : window.location.assign(done.atlas ?? "/"))}>
              进入 Atlas
            </Button>
            <div className={styles.signup}>
              也可以先去<Link href="/users">用户中心添加同事</Link>
            </div>
          </>
        ) : (
          <Button type="primary" size="large" block onClick={() => router.replace(withNext("/login"))}>
            去登录
          </Button>
        )}
      </AuthCard>
    );

  if (!status.data)
    return (
      <AuthCard>
        <h1 className={styles.title}>注册新企业</h1>
        <ErrorBox error={status.error} onRetry={() => void status.refetch()} />
      </AuthCard>
    );

  if (!status.data.enabled)
    return (
      <AuthCard>
        <h1 className={styles.title}>注册新企业</h1>
        <p className={styles.sub}>暂未开放注册新企业。要开通企业请联系平台运营人员</p>
        <Button size="large" block onClick={() => router.replace(withNext("/login"))}>
          返回登录
        </Button>
      </AuthCard>
    );

  if (waiting)
    return (
      <AuthCard>
        <div className={styles.done}>
          <Spin size="large" />
          <h1 className={styles.title} style={{ marginTop: 16 }}>
            正在确认企业有没有建好
          </h1>
          <p className={styles.sub}>注册服务暂时没回答，后台在确认，可能要几分钟。不用重新提交，留在这个页面就好</p>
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
          注册后回到刚才的页面
        </div>
      )}
      <h1 className={styles.title}>注册新企业</h1>
      <p className={styles.sub}>你会成为这个企业的管理员</p>
      {err !== undefined && <AuthError error={err} />}
      <Form<Values> form={form} layout="vertical" requiredMark={false} onFinish={(v) => void submit(v)}>
        <Form.Item name="company_name" label="企业名称" rules={[{ required: true, whitespace: true, message: "请填写企业名称" }, { max: 64, message: "最多 64 个字" }]}>
          <Input size="large" autoComplete="organization" autoFocus placeholder="如 星河科技" />
        </Form.Item>
        <Form.Item
          name="code"
          label="企业代码（登录时要填）"
          validateTrigger={["onBlur", "onSubmit"]}
          rules={[{ required: true, message: "请填写企业代码" }, { pattern: CODE_RE, message: "小写字母开头，可以用小写字母、数字和 -，2–32 位" }]}
          extra={code?.ok && code.code === form.getFieldValue("code")?.trim().toLowerCase() ? <span className={styles.codeOk}>✓ 可以使用</span> : "小写字母开头，可以用小写字母、数字和 -，2–32 位；建好不能改"}
          normalize={(v: string) => v.toLowerCase()}
        >
          <Input size="large" className="uc-mono" placeholder="如 xinghe" onBlur={() => void checkCode()}
            onChange={() => {
              // 改了就作废上一次的结论，离开输入框时再查
              setCode(null);
              form.setFields([{ name: "code", errors: [] }]);
            }}
          />
        </Form.Item>
        <Form.Item name="admin_name" label="你的姓名" rules={[{ required: true, whitespace: true, message: "请填写姓名" }, { max: 32, message: "最多 32 个字" }]}>
          <Input size="large" autoComplete="name" />
        </Form.Item>
        <Form.Item name="account" label="账号" rules={[{ required: true, message: "请填写账号" }]} extra="小写字母、数字、点、下划线，3–32 位">
          <Input size="large" autoComplete="username" />
        </Form.Item>
        <Form.Item
          name="password"
          label="密码"
          style={{ marginBottom: 14 }}
          rules={[{ required: true, message: "请设置密码" }, { validator: (_, v: string) => (rules.every((r) => r.ok(v ?? "")) ? Promise.resolve() : Promise.reject(new Error("密码不符合要求"))) }]}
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
          label="再输一次"
          dependencies={["password"]}
          rules={[
            { required: true, message: "请再输一次密码" },
            ({ getFieldValue }) => ({
              validator: (_, v: string) => (!v || v === getFieldValue("password") ? Promise.resolve() : Promise.reject(new Error("两次输入不一致"))),
            }),
          ]}
        >
          <Input.Password size="large" autoComplete="new-password" />
        </Form.Item>
        {terms && (
          <Form.Item
            name="accept_terms"
            valuePropName="checked"
            rules={[{ validator: (_, v: boolean) => (v ? Promise.resolve() : Promise.reject(new Error("请先阅读并同意服务条款"))) }]}
          >
            <Checkbox>
              我已阅读并同意
              <a href={terms} target="_blank" rel="noreferrer">
                服务条款
              </a>
            </Checkbox>
          </Form.Item>
        )}
        <Button type="primary" htmlType="submit" size="large" block loading={busy}>
          创建企业
        </Button>
      </Form>
      <div className={styles.signup}>
        已经有企业了？<Link href={withNext("/login")}>去登录</Link>
      </div>
    </AuthCard>
  );
}
