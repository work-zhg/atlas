"use client";

/**
 * 添加 / 编辑一条凭据（原型 credentials.html 的 credModal）。五种类型共用这一个弹窗：
 *
 *   SSH 密钥   粘贴已有私钥（当场认出类型、指纹、备注；设了密码要输一次）或平台生成；用于哪些网站；
 *              网站是代码仓库实例、主体在上面有账号时，可以同时登记公钥
 *   令牌       用于哪些网站；代码托管网站不用选带法，其他网站选 Bearer / 用户名 + 令牌 / 自定义请求头
 *   账号密码   一个网站、用户名、密码
 *   环境变量   变量名、值、机密（名字像机密的默认勾上）
 *   文件       ~/ 下的路径、内容、备注
 *
 * ★ 原文不回显：编辑时不填 = 不改。网站取自 /v1/credential-sites，「其他地址」现填（SSH 的第一次用时
 *   服务端连过去记住主机公钥，连不上当场报错）。
 */
import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Input, Modal, Segmented, Switch, Typography } from "antd";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import {
  type Credential,
  type CredentialKind,
  type CredentialSite,
  type OwnerRef,
  type RepoOverview,
  type SshInspect,
  siteKey,
  toSiteRef,
  useCredentialActions,
  useCredentialSites,
  useInspectSsh,
} from "@/api/credentials";

import styles from "./credentials.module.css";
import { FILE_SUGGESTIONS, KINDS, SECRET_NAME } from "./kinds";

export interface CredentialModalProps {
  owner: OwnerRef;
  ownerLabel: string;
  kind: CredentialKind;
  editing?: Credential;
  /** 这个主体已有的凭据：同一个网站已被占的置灰 */
  existing: Credential[];
  repo?: RepoOverview;
  onClose: () => void;
  /** 保存成功：平台生成的 SSH 密钥要接着给出公钥 */
  onSaved: (c: Credential) => void;
}

type KeyState =
  | { st: "none" }
  | { st: "checking" }
  | { st: "ok"; info: SshInspect }
  | { st: "locked" }
  | { st: "bad"; message: ReactNode };

/** 用户刚填的其他地址（还没保存过，接口里没有）。hostPort：「主机」或「主机:端口」 */
function customSite(hostPort: string, host: string): CredentialSite {
  return {
    source: "custom",
    ref: hostPort,
    name: hostPort,
    ssh: hostPort,
    hosts: [host],
    code_host: false,
    add_key_url: null,
    instance_id: null,
    can_manage_keys: false,
    healthy: true,
    changed: false,
    fingerprints: [],
    pending: [],
  };
}

/** 「其他地址」：去掉 ssh:// https:// git@ 和路径，只留主机（SSH 可以带端口） */
/** 用户填的地址 → address（「主机」或「主机:端口」，端口只对 SSH 有意义）和主机名 */
function normalizeAddress(raw: string, ssh: boolean): { address: string; host: string } | null {
  const v = raw.trim().replace(/^(ssh|https?):\/\//, "").replace(/^[^@/]+@/, "").replace(/\/.*$/, "").toLowerCase();
  const m = /^([a-z0-9.-]+)(?::(\d{1,5}))?$/.exec(v);
  if (!m) return null;
  const host = m[1]!;
  return { address: ssh && m[2] ? `${host}:${m[2]}` : host, host };
}

export function CredentialModal(props: CredentialModalProps) {
  const { owner, ownerLabel, kind, editing, existing, repo, onClose, onSaved } = props;
  const actions = useCredentialActions(owner);
  const sitesQ = useCredentialSites(kind !== "env" && kind !== "file");
  const inspect = useInspectSsh();
  const edit = !!editing;

  const [mode, setMode] = useState<"paste" | "generate">("paste");
  const [name, setName] = useState<string>(editing?.name ?? "");
  const [nameTouched, setNameTouched] = useState(edit);
  /** 选中的网站（siteKey） */
  const [sites, setSites] = useState<string[]>(editing?.sites.map(siteKey) ?? []);
  const [extraSites, setExtraSites] = useState<CredentialSite[]>(
    editing?.sites.filter((s) => s.source === "custom") ?? [],
  );
  const [custom, setCustom] = useState<{ open: boolean; value: string; error?: string }>({
    open: false,
    value: "",
  });
  const [secret, setSecret] = useState("");
  const [privateKey, setPrivateKey] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [keyState, setKeyState] = useState<KeyState>({ st: "none" });
  const [username, setUsername] = useState(editing?.username ?? "");
  const [how, setHow] = useState<"bearer" | "basic" | "header">(editing?.how ?? "bearer");
  const [header, setHeader] = useState(editing?.header ?? "");
  const [secretFlag, setSecretFlag] = useState<boolean>(editing?.secret ?? false);
  const [value, setValue] = useState(editing && editing.kind === "env" && !editing.secret ? editing.value ?? "" : "");
  const [note, setNote] = useState(editing?.note ?? "");
  const [register, setRegister] = useState<string[]>([]);
  const [error, setError] = useState<ReactNode>(null);

  // ── 网站
  const allSites = useMemo(() => {
    const list = [...(sitesQ.data?.data ?? [])];
    for (const s of [...(editing?.sites ?? []), ...extraSites]) {
      if (!list.some((x) => siteKey(x) === siteKey(s))) list.push(s);
    }
    return list.filter((s) => (kind === "ssh" ? !!s.ssh : s.hosts.length > 0));
  }, [sitesQ.data, editing, extraSites, kind]);

  /** 这个主体里同一个网站已经被别的凭据占了（SSH 按 SSH 地址，令牌和账号密码按网址） */
  const takenBy = useMemo(() => {
    const out: Record<string, string> = {};
    const http = kind === "token" || kind === "password";
    for (const c of existing) {
      if (c.id === editing?.id) continue;
      const sameFamily = kind === "ssh" ? c.kind === "ssh" : http && (c.kind === "token" || c.kind === "password");
      if (!sameFamily) continue;
      for (const s of c.sites) {
        for (const site of allSites) {
          const hit = kind === "ssh" ? site.ssh && site.ssh === s.ssh : site.hosts.some((h) => s.hosts.includes(h));
          if (hit) out[siteKey(site)] = c.name;
        }
      }
    }
    return out;
  }, [existing, editing, allSites, kind]);

  const single = kind === "password";
  const toggleSite = (site: CredentialSite) => {
    const key = siteKey(site);
    if (single) return setSites((cur) => (cur.includes(key) ? [] : [key]));
    setSites((cur) => (cur.includes(key) ? cur.filter((x) => x !== key) : [...cur, key]));
    if (site.instance_id) setRegister((cur) => cur.filter((x) => x !== site.instance_id));
  };

  const addCustom = () => {
    const v = normalizeAddress(custom.value, kind === "ssh");
    if (!v) return setCustom({ ...custom, error: kind === "ssh" ? "填主机名，例如 git.example.com 或 git.example.com:2222" : "填主机名，例如 api.example.com" });
    const site = customSite(v.address, v.host);
    const key = siteKey(site);
    setExtraSites((cur) => (cur.some((s) => siteKey(s) === key) ? cur : [...cur, site]));
    setSites((cur) => (single ? [key] : cur.includes(key) ? cur : [...cur, key]));
    setCustom({ open: false, value: "" });
  };

  // ── SSH：当场认私钥（不保存）
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (kind !== "ssh" || edit || mode !== "paste") return;
    const text = privateKey.trim();
    if (!text) return setKeyState({ st: "none" });
    if (timer.current) clearTimeout(timer.current);
    setKeyState({ st: "checking" });
    timer.current = setTimeout(() => {
      inspect.mutate(
        { private_key: text, passphrase: passphrase || undefined },
        {
          onSuccess: (info) => {
            setKeyState({ st: "ok", info });
            if (!nameTouched) setName(info.comment);
          },
          onError: (e) => {
            if (e instanceof ApiError && e.code === "PRIVATE_KEY_PASSPHRASE_REQUIRED") setKeyState({ st: "locked" });
            else setKeyState({ st: "bad", message: errorText(e) });
          },
        },
      );
    }, 400);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [privateKey, passphrase, kind, mode, edit]);

  // ── 登记到代码仓库账号：选了能代管公钥的实例、主体在上面有账号的
  const registrable = useMemo(() => {
    if (kind !== "ssh" || owner === "shared" || !repo?.enabled) return [];
    return sites
      .map((key) => allSites.find((s) => siteKey(s) === key))
      .filter((s): s is CredentialSite => !!s && s.source === "coderepo" && !!s.instance_id && s.can_manage_keys)
      .map((s) => ({ site: s, account: repo.accounts.find((a) => a.instance_id === s.instance_id) }));
  }, [kind, owner, repo, sites, allSites]);
  const registered = new Set(editing?.registrations.filter((r) => r.state === "registered").map((r) => r.instance_id));
  useEffect(() => {
    // 新选上、有账号的实例默认勾上登记
    setRegister((cur) => {
      const next = new Set(cur);
      for (const r of registrable) if (r.account && !registered.has(r.site.instance_id!)) next.add(r.site.instance_id!);
      return [...next].filter((id) => registrable.some((r) => r.site.instance_id === id && r.account));
    });
  }, [registrable.length]);

  // ── 环境变量：变量名大写，名字像机密的默认勾上
  const onEnvName = (v: string) => {
    const upper = v.toUpperCase();
    setName(upper);
    if (!edit && SECRET_NAME.test(upper)) setSecretFlag(true);
  };

  const needsHow = kind === "token" && sites.some((key) => !allSites.find((s) => siteKey(s) === key)?.code_host);
  /** 交给接口的网站 */
  const siteRefs = sites.flatMap((key) => {
    const site = allSites.find((s) => siteKey(s) === key);
    return site ? [toSiteRef(site)] : [];
  });
  const envNameOk = /^[A-Z_][A-Z0-9_]*$/.test(name);
  const filePathOk = /^~\/./.test(name.trim());

  const ok = (() => {
    switch (kind) {
      case "ssh":
        return sites.length > 0 && (edit || mode === "generate" || keyState.st === "ok");
      case "token":
        return (
          sites.length > 0 &&
          !!name.trim() &&
          (edit || !!secret.trim()) &&
          (!needsHow || how === "bearer" || (how === "basic" ? !!username.trim() : !!header.trim()))
        );
      case "password":
        return sites.length === 1 && !!name.trim() && !!username.trim() && (edit || !!secret.trim());
      case "env":
        return envNameOk && (edit || !!(secretFlag ? secret : value).trim());
      case "file":
        return filePathOk && (edit || !!secret.trim());
    }
  })();

  const saving = actions.add.isPending || actions.update.isPending || actions.register.isPending;

  async function save() {
    setError(null);
    try {
      let saved: Credential;
      if (edit && editing) {
        const patch: Record<string, unknown> = { id: editing.id };
        if (kind === "ssh") Object.assign(patch, { name, sites: siteRefs });
        if (kind === "token") Object.assign(patch, { name, sites: siteRefs, ...(secret ? { secret } : {}), ...(needsHow ? { how, username, header } : {}) });
        if (kind === "password") Object.assign(patch, { name, sites: siteRefs, username, ...(secret ? { secret } : {}) });
        if (kind === "env") {
          const v = secretFlag ? secret : value;
          Object.assign(patch, { name, secret_flag: secretFlag, ...(v ? { secret: v } : {}) });
        }
        if (kind === "file") Object.assign(patch, { name, note, ...(secret ? { secret } : {}) });
        saved = await actions.update.mutateAsync(patch as Parameters<typeof actions.update.mutateAsync>[0]);
        for (const instance_id of register) {
          if (!registered.has(instance_id)) await actions.register.mutateAsync({ id: saved.id, instance_id });
        }
      } else {
        const base = { kind, name: name.trim() || null };
        const body =
          kind === "ssh"
            ? {
                ...base,
                sites: siteRefs,
                register,
                ...(mode === "generate" ? { generate: true } : { private_key: privateKey, passphrase: passphrase || undefined }),
              }
            : kind === "token"
              ? { ...base, sites: siteRefs, secret, ...(needsHow ? { how, username, header } : {}) }
              : kind === "password"
                ? { ...base, sites: siteRefs, username, secret }
                : kind === "env"
                  ? { ...base, secret: secretFlag ? secret : value, secret_flag: secretFlag }
                  : { ...base, secret, note: note || undefined };
        saved = await actions.add.mutateAsync(body);
      }
      onSaved(saved);
    } catch (e) {
      setError(errorText(e));
    }
  }

  const T = KINDS[kind];
  const title = (
    <span>
      {edit ? "编辑" : "添加"}
      {/^[A-Za-z]/.test(T.title) ? " " : ""}
      {T.title}
      <span style={{ fontWeight: 500, color: "var(--fg-3)" }}>{ownerLabel ? ` · ${ownerLabel}` : ""}</span>
    </span>
  );

  // ── 网站选择
  const sitePicker = (
    <div className={styles.field}>
      <span className={styles.label}>{single ? "网站" : "用于哪些网站"}</span>
      <div className={styles.pick}>
        {allSites.map((s) => {
          const key = siteKey(s);
          const on = sites.includes(key);
          const taken = takenBy[key];
          const off = !s.healthy && s.source === "coderepo";
          const dis = (!!taken && !on) || (off && !on);
          return (
            <span
              key={key}
              className={`${styles.opt} ${on ? styles.optOn : ""} ${dis ? styles.optDis : ""}`}
              title={dis ? (off ? "实例暂时连不上" : `已在用「${taken}」`) : s.ssh ?? s.hosts.join("、")}
              onClick={() => !dis && toggleSite(s)}
            >
              <Icon name={on ? "check" : s.source === "coderepo" ? "book" : "globe"} size={13} />
              {s.name}
              {taken && !on && <span style={{ fontSize: 11, color: "var(--fg-4)" }}>已占用</span>}
            </span>
          );
        })}
        {!custom.open && (
          <span className={styles.opt} onClick={() => setCustom({ open: true, value: "" })}>
            <Icon name="plus" size={13} />
            其他地址
          </span>
        )}
      </div>
      {custom.open && (
        <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
          <Input
            autoFocus
            style={{ width: 320 }}
            value={custom.value}
            placeholder={kind === "ssh" ? "git.example.com 或 git.example.com:2222" : "api.example.com"}
            onChange={(e) => setCustom({ open: true, value: e.target.value })}
            onPressEnter={addCustom}
          />
          <Button onClick={addCustom}>添加</Button>
          <Button type="text" onClick={() => setCustom({ open: false, value: "" })}>
            取消
          </Button>
        </div>
      )}
      {custom.error && <div className={`${styles.recog} ${styles.recogErr}`}>{custom.error}</div>}
      {kind === "ssh" && (
        <div className={styles.help}>常见站点用官方公布的主机公钥；其他地址第一次用时平台连过去记住，之后变了会提示你核对</div>
      )}
      {sitesQ.data?.error && <div className={styles.help}>代码仓库暂时连不上：{sitesQ.data.error}</div>}
    </div>
  );

  const nameField = (placeholder: string) => (
    <div className={styles.field}>
      <span className={styles.label}>名称</span>
      <Input
        style={{ width: 320 }}
        value={name}
        placeholder={placeholder}
        maxLength={128}
        onChange={(e) => {
          setName(e.target.value);
          setNameTouched(true);
        }}
      />
    </div>
  );

  const hint = (() => {
    const shared = owner === "shared";
    if (kind === "token" || kind === "password")
      return <Alert type="info" showIcon message={`智能体看不到${kind === "token" ? "令牌" : "密码"}：访问这些网站时，平台在请求发出去的时候自动带上。`} />;
    if (kind === "env" && !secretFlag)
      return shared ? <Alert type="info" showIcon message="所有智能体运行的命令都能读到这个变量。" /> : null;
    if (kind === "env" || kind === "file")
      return (
        <Alert
          type="warning"
          showIcon
          message={
            <span>
              {shared ? <b>所有人的智能体</b> : "智能体"}和它运行的程序都能读到{kind === "env" ? "这个值" : "文件内容"}；出现在对话里时会打码。只想让它「用」而不「看到」，改用令牌。
            </span>
          }
        />
      );
    return null;
  })();

  let body: React.ReactNode;
  if (kind === "ssh") {
    const rec =
      keyState.st === "ok" ? (
        <div className={`${styles.recog} ${styles.recogOk}`}>
          <Icon name="check" size={13} />
          {keyState.info.key_type} · <span className={styles.mono}>{keyState.info.fingerprint}</span>
          {keyState.info.comment && ` · ${keyState.info.comment}`}
        </div>
      ) : keyState.st === "locked" ? (
        <div className={`${styles.recog} ${styles.recogWarn}`}>
          <Icon name="lock" size={13} />
          这把私钥设了密码{passphrase ? "，密码不对" : ""}
        </div>
      ) : keyState.st === "bad" ? (
        <div className={`${styles.recog} ${styles.recogErr}`}>
          <Icon name="alert" size={13} />
          {keyState.message}
        </div>
      ) : keyState.st === "checking" ? (
        <div className={styles.help}>正在识别…</div>
      ) : (
        <div className={styles.help}>一般在 ~/.ssh/id_ed25519 或 ~/.ssh/id_rsa（macOS 在文件选择框里按 ⌘⇧. 显示隐藏目录）</div>
      );
    body = (
      <>
        {!edit && (
          <Segmented
            style={{ marginBottom: 18 }}
            value={mode}
            onChange={(v) => setMode(v as "paste" | "generate")}
            options={[
              { value: "paste", label: "使用已有的密钥" },
              { value: "generate", label: "生成新密钥" },
            ]}
          />
        )}
        {!edit && mode === "paste" && (
          <>
            <div className={styles.field}>
              <span className={styles.label}>私钥</span>
              <Input.TextArea
                rows={5}
                className={styles.mono}
                value={privateKey}
                placeholder="粘贴私钥内容，或者把文件拖到这里"
                onChange={(e) => setPrivateKey(e.target.value)}
                onDrop={(e) => {
                  const file = e.dataTransfer.files?.[0];
                  if (!file) return;
                  e.preventDefault();
                  void file.text().then(setPrivateKey);
                }}
              />
              {rec}
            </div>
            {(keyState.st === "locked" || passphrase) && (
              <div className={styles.field}>
                <span className={styles.label}>私钥密码</span>
                <Input.Password style={{ width: 300 }} value={passphrase} placeholder="输入一次即可" onChange={(e) => setPassphrase(e.target.value)} />
                <div className={styles.help}>智能体用的时候没法输入密码，所以要在这里输入一次</div>
              </div>
            )}
          </>
        )}
        {!edit && mode === "generate" && (
          <p style={{ margin: "-4px 0 16px", color: "var(--fg-3)", fontSize: 13 }}>平台生成一把专用密钥，不影响任何人电脑上的密钥。</p>
        )}
        {sitePicker}
        {registrable.length > 0 && (
          <div className={styles.field}>
            <span className={styles.label}>登记公钥</span>
            {registrable.map(({ site, account }) => {
              const id = site.instance_id!;
              const done = registered.has(id);
              const on = done || register.includes(id);
              return (
                <label key={id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "4px 0", opacity: account ? 1 : 0.6 }}>
                  <input
                    type="checkbox"
                    disabled={!account || done}
                    checked={on}
                    onChange={() => setRegister((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]))}
                  />
                  {account ? (
                    <span>
                      {done ? "已登记到" : "同时登记到"} <b>@{account.username}</b>（{site.name}）
                      <span style={{ color: "var(--fg-3)", fontSize: 12, marginLeft: 6 }}>经代码仓库，不用自己贴</span>
                    </span>
                  ) : (
                    <span>
                      {owner === "me" ? "你" : "这个数字员工"}还没有 {site.name} 账号
                      <span style={{ color: "var(--fg-3)", fontSize: 12, marginLeft: 6 }}>
                        {owner === "me" ? "找代码仓库管理员" : "先在上方「代码仓库账号」创建"}
                      </span>
                    </span>
                  )}
                </label>
              );
            })}
          </div>
        )}
        {nameField(mode === "generate" ? "例如：Atlas 专用" : "例如：我的 MacBook")}
        {!edit && mode === "paste" && owner !== "shared" && (
          <Alert
            type="warning"
            showIcon
            message={`智能体能用这把密钥做${owner === "me" ? "你" : "这个账号"}在这些网站上能做的所有事。只想给部分权限，可以生成一把专用的。`}
          />
        )}
      </>
    );
  } else if (kind === "token") {
    body = (
      <>
        {nameField("例如：GitHub 令牌")}
        {sitePicker}
        <div className={styles.field}>
          <span className={styles.label}>令牌</span>
          <Input.Password style={{ width: 420 }} className={styles.mono} value={secret} placeholder={edit ? "已保存，不修改请留空" : "粘贴令牌"} onChange={(e) => setSecret(e.target.value)} />
        </div>
        {needsHow && (
          <div className={styles.field}>
            <span className={styles.label}>怎么带上</span>
            <Segmented
              value={how}
              onChange={(v) => setHow(v as typeof how)}
              options={[
                { value: "bearer", label: "Authorization: Bearer" },
                { value: "basic", label: "用户名 + 令牌" },
                { value: "header", label: "自定义请求头" },
              ]}
            />
            {how === "basic" && <Input style={{ width: 240, marginTop: 8, display: "block" }} placeholder="用户名" value={username} onChange={(e) => setUsername(e.target.value)} />}
            {how === "header" && <Input style={{ width: 240, marginTop: 8, display: "block" }} className={styles.mono} placeholder="例如 X-API-Key" value={header} onChange={(e) => setHeader(e.target.value)} />}
            <div className={styles.help}>GitHub、GitLab 这类代码托管网站不用选：接口和 git clone https 平台都知道怎么带</div>
          </div>
        )}
        {hint}
      </>
    );
  } else if (kind === "password") {
    body = (
      <>
        {nameField("例如：Nexus 私服")}
        {sitePicker}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 16 }}>
          <div>
            <span className={styles.label}>用户名</span>
            <Input value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div>
            <span className={styles.label}>密码</span>
            <Input.Password value={secret} placeholder={edit ? "已保存，不修改请留空" : ""} onChange={(e) => setSecret(e.target.value)} />
          </div>
        </div>
        {hint}
      </>
    );
  } else if (kind === "env") {
    body = (
      <>
        <div className={styles.field}>
          <span className={styles.label}>变量名</span>
          <Input style={{ width: 320 }} className={styles.mono} value={name} placeholder="例如 GIT_AUTHOR_NAME" onChange={(e) => onEnvName(e.target.value)} />
          {name && !envNameOk && <div className={`${styles.recog} ${styles.recogErr}`}>只能用大写字母、数字和下划线，且不以数字开头</div>}
        </div>
        <div className={styles.field}>
          <span className={styles.label}>值</span>
          {secretFlag ? (
            <Input.Password className={styles.mono} value={secret} placeholder={edit && editing?.secret ? "已保存，不修改请留空" : ""} onChange={(e) => setSecret(e.target.value)} />
          ) : (
            <Input value={value} onChange={(e) => setValue(e.target.value)} />
          )}
        </div>
        <div className={styles.field} style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Switch checked={secretFlag} onChange={setSecretFlag} />
          <div>
            <b style={{ fontSize: 13.5 }}>机密</b>
            <div className={styles.help} style={{ marginTop: 0 }}>页面上不显示值，出现在对话里时打码</div>
          </div>
        </div>
        {hint}
      </>
    );
  } else {
    body = (
      <>
        <div className={styles.field}>
          <span className={styles.label}>放在</span>
          <Input style={{ width: 360 }} className={styles.mono} value={name} placeholder="~/ 开头的路径" onChange={(e) => setName(e.target.value)} />
          <div className={styles.sug}>
            {FILE_SUGGESTIONS.map((s) => (
              <a key={s} onClick={() => setName(s)}>
                {s}
              </a>
            ))}
          </div>
        </div>
        <div className={styles.field}>
          <span className={styles.label}>内容</span>
          <Input.TextArea rows={6} className={styles.mono} value={secret} placeholder={edit ? "已保存，不修改请留空" : "粘贴文件内容，或者把文件拖到这里"} onChange={(e) => setSecret(e.target.value)} onDrop={(e) => {
            const file = e.dataTransfer.files?.[0];
            if (!file) return;
            e.preventDefault();
            void file.text().then(setSecret);
          }} />
        </div>
        <div className={styles.field}>
          <span className={styles.label}>备注</span>
          <Input style={{ width: 320 }} value={note} placeholder="例如：测试集群" onChange={(e) => setNote(e.target.value)} />
        </div>
        {hint}
      </>
    );
  }

  return (
    <Modal
      open
      title={title}
      width={640}
      onCancel={onClose}
      okText={edit ? "保存" : kind === "ssh" && mode === "generate" ? "生成" : "添加"}
      cancelText="取消"
      okButtonProps={{ disabled: !ok }}
      confirmLoading={saving}
      onOk={() => void save()}
    >
      {body}
      {error && <Alert style={{ marginTop: 12 }} type="error" showIcon message={error} />}
      <Typography.Paragraph type="secondary" style={{ margin: "12px 0 0", fontSize: 12 }}>
        修改立即生效：下一轮对话起使用
      </Typography.Paragraph>
    </Modal>
  );
}
