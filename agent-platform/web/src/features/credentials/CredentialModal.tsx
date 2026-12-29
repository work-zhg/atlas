"use client";

import { errorText, Icon, Rich } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Input, Modal, Segmented, Switch, Typography } from "antd";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";

import { t } from "@/i18n";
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
  existing: Credential[];
  repo?: RepoOverview;
  onClose: () => void;
  onSaved: (c: Credential) => void;
}

type KeyState =
  | { st: "none" }
  | { st: "checking" }
  | { st: "ok"; info: SshInspect }
  | { st: "locked" }
  | { st: "bad"; message: ReactNode };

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

  const allSites = useMemo(() => {
    const list = [...(sitesQ.data?.data ?? [])];
    for (const s of [...(editing?.sites ?? []), ...extraSites]) {
      if (!list.some((x) => siteKey(x) === siteKey(s))) list.push(s);
    }
    return list.filter((s) => (kind === "ssh" ? !!s.ssh : s.hosts.length > 0));
  }, [sitesQ.data, editing, extraSites, kind]);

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
    if (!v) return setCustom({ ...custom, error: kind === "ssh" ? t("credential.sshHostHint") : t("credential.hostHint") });
    const site = customSite(v.address, v.host);
    const key = siteKey(site);
    setExtraSites((cur) => (cur.some((s) => siteKey(s) === key) ? cur : [...cur, site]));
    setSites((cur) => (single ? [key] : cur.includes(key) ? cur : [...cur, key]));
    setCustom({ open: false, value: "" });
  };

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

  const registrable = useMemo(() => {
    if (kind !== "ssh" || owner === "shared" || !repo?.enabled) return [];
    return sites
      .map((key) => allSites.find((s) => siteKey(s) === key))
      .filter((s): s is CredentialSite => !!s && s.source === "coderepo" && !!s.instance_id && s.can_manage_keys)
      .map((s) => ({ site: s, account: repo.accounts.find((a) => a.instance_id === s.instance_id) }));
  }, [kind, owner, repo, sites, allSites]);
  const registered = new Set(editing?.registrations.filter((r) => r.state === "registered").map((r) => r.instance_id));
  useEffect(() => {
    setRegister((cur) => {
      const next = new Set(cur);
      for (const r of registrable) if (r.account && !registered.has(r.site.instance_id!)) next.add(r.site.instance_id!);
      return [...next].filter((id) => registrable.some((r) => r.site.instance_id === id && r.account));
    });
  }, [registrable.length]);

  const onEnvName = (v: string) => {
    const upper = v.toUpperCase();
    setName(upper);
    if (!edit && SECRET_NAME.test(upper)) setSecretFlag(true);
  };

  const needsHow = kind === "token" && sites.some((key) => !allSites.find((s) => siteKey(s) === key)?.code_host);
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
      {edit ? t("common.edit") : t("common.add")}
      {/^[A-Za-z]/.test(T.title) ? " " : ""}
      {T.title}
      <span style={{ fontWeight: 500, color: "var(--fg-3)" }}>{ownerLabel ? ` · ${ownerLabel}` : ""}</span>
    </span>
  );

  const sitePicker = (
    <div className={styles.field}>
      <span className={styles.label}>{single ? t("credential.sites") : t("credential.whichSites")}</span>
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
              title={dis ? (off ? t("credential.instanceDown") : t("credential.usedBy", { name: taken })) : s.ssh ?? s.hosts.join(t("common.listSeparator"))}
              onClick={() => !dis && toggleSite(s)}
            >
              <Icon name={on ? "check" : s.source === "coderepo" ? "book" : "globe"} size={13} />
              {s.name}
              {taken && !on && <span style={{ fontSize: 11, color: "var(--fg-4)" }}>{t("credential.taken")}</span>}
            </span>
          );
        })}
        {!custom.open && (
          <span className={styles.opt} onClick={() => setCustom({ open: true, value: "" })}>
            <Icon name="plus" size={13} />
            {t("credential.otherAddress")}
          </span>
        )}
      </div>
      {custom.open && (
        <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
          <Input
            autoFocus
            style={{ width: 320 }}
            value={custom.value}
            placeholder={kind === "ssh" ? t("credential.sshHostExample") : "api.example.com"}
            onChange={(e) => setCustom({ open: true, value: e.target.value })}
            onPressEnter={addCustom}
          />
          <Button onClick={addCustom}>{t("common.add")}</Button>
          <Button type="text" onClick={() => setCustom({ open: false, value: "" })}>
            {t("common.cancel")}
          </Button>
        </div>
      )}
      {custom.error && <div className={`${styles.recog} ${styles.recogErr}`}>{custom.error}</div>}
      {kind === "ssh" && (
        <div className={styles.help}>{t("credential.hostKeyNote")}</div>
      )}
      {sitesQ.data?.error && <div className={styles.help}>{t("credential.repoDown", { error: sitesQ.data.error })}</div>}
    </div>
  );

  const nameField = (placeholder: string) => (
    <div className={styles.field}>
      <span className={styles.label}>{t("common.name")}</span>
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
      return <Alert type="info" showIcon message={t("credential.hiddenNote", { what: kind === "token" ? t("credential.token") : t("common.password") })} />;
    if (kind === "env" && !secretFlag)
      return shared ? <Alert type="info" showIcon message={t("credential.sharedEnvNote")} /> : null;
    if (kind === "env" || kind === "file")
      return (
        <Alert
          type="warning"
          showIcon
          message={
            <span>
              {shared ? <b>{t("credential.sharedVisible")}</b> : null}
              {t("credential.visibleNote", { what: kind === "env" ? t("credential.thisValue") : t("credential.fileContent") })}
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
          {t("credential.keyHasPassphrase", { note: passphrase ? t("credential.wrongPassphrase") : "" })}
        </div>
      ) : keyState.st === "bad" ? (
        <div className={`${styles.recog} ${styles.recogErr}`}>
          <Icon name="alert" size={13} />
          {keyState.message}
        </div>
      ) : keyState.st === "checking" ? (
        <div className={styles.help}>{t("credential.recognizing")}</div>
      ) : (
        <div className={styles.help}>{t("credential.keyLocation")}</div>
      );
    body = (
      <>
        {!edit && (
          <Segmented
            style={{ marginBottom: 18 }}
            value={mode}
            onChange={(v) => setMode(v as "paste" | "generate")}
            options={[
              { value: "paste", label: t("credential.useExistingKey") },
              { value: "generate", label: t("credential.generateKey") },
            ]}
          />
        )}
        {!edit && mode === "paste" && (
          <>
            <div className={styles.field}>
              <span className={styles.label}>{t("credential.privateKey")}</span>
              <Input.TextArea
                rows={5}
                className={styles.mono}
                value={privateKey}
                placeholder={t("credential.privateKeyPlaceholder")}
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
                <span className={styles.label}>{t("credential.passphrase")}</span>
                <Input.Password style={{ width: 300 }} value={passphrase} placeholder={t("credential.passphraseOnce")} onChange={(e) => setPassphrase(e.target.value)} />
                <div className={styles.help}>{t("credential.passphraseHint")}</div>
              </div>
            )}
          </>
        )}
        {!edit && mode === "generate" && (
          <p style={{ margin: "-4px 0 16px", color: "var(--fg-3)", fontSize: 13 }}>{t("credential.generateNote")}</p>
        )}
        {sitePicker}
        {registrable.length > 0 && (
          <div className={styles.field}>
            <span className={styles.label}>{t("credential.registerKey")}</span>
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
                      <Rich>{t.rich("credential.registeredTo", { state: done ? t("credential.registeredState") : t("credential.alsoRegister"), account: <b>@{account.username}</b>, name: site.name, span: (said) => <span style={{ color: "var(--fg-3)", fontSize: 12, marginLeft: 6 }}>{said}</span> })}</Rich>
                    </span>
                  ) : (
                    <span>
                      <Rich>{t.rich("credential.noAccount", { who: owner === "me" ? t("credential.you") : t("credential.thisEmployee"), name: site.name, hint: <span style={{ color: "var(--fg-3)", fontSize: 12, marginLeft: 6 }}>
                        {owner === "me" ? t("credential.askRepoAdminShort") : t("credential.createAboveFirst")}
                      </span> })}</Rich>
                    </span>
                  )}
                </label>
              );
            })}
          </div>
        )}
        {nameField(mode === "generate" ? t("credential.generatedNameExample") : t("credential.ownNameExample"))}
        {!edit && mode === "paste" && owner !== "shared" && (
          <Alert
            type="warning"
            showIcon
            message={t("credential.keyPowerNote", { who: owner === "me" ? t("credential.you") : t("credential.thisAccount") })}
          />
        )}
      </>
    );
  } else if (kind === "token") {
    body = (
      <>
        {nameField(t("credential.tokenNameExample"))}
        {sitePicker}
        <div className={styles.field}>
          <span className={styles.label}>{t("credential.token")}</span>
          <Input.Password style={{ width: 420 }} className={styles.mono} value={secret} placeholder={edit ? t("credential.keepSaved") : t("credential.pasteToken")} onChange={(e) => setSecret(e.target.value)} />
        </div>
        {needsHow && (
          <div className={styles.field}>
            <span className={styles.label}>{t("credential.howToSend")}</span>
            <Segmented
              value={how}
              onChange={(v) => setHow(v as typeof how)}
              options={[
                { value: "bearer", label: "Authorization: Bearer" },
                { value: "basic", label: t("credential.userAndToken") },
                { value: "header", label: t("credential.customHeader") },
              ]}
            />
            {how === "basic" && <Input style={{ width: 240, marginTop: 8, display: "block" }} placeholder={t("common.username")} value={username} onChange={(e) => setUsername(e.target.value)} />}
            {how === "header" && <Input style={{ width: 240, marginTop: 8, display: "block" }} className={styles.mono} placeholder={t("credential.headerExample")} value={header} onChange={(e) => setHeader(e.target.value)} />}
            <div className={styles.help}>{t("credential.gitHostNote")}</div>
          </div>
        )}
        {hint}
      </>
    );
  } else if (kind === "password") {
    body = (
      <>
        {nameField(t("credential.passwordNameExample"))}
        {sitePicker}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 16 }}>
          <div>
            <span className={styles.label}>{t("common.username")}</span>
            <Input value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div>
            <span className={styles.label}>{t("common.password")}</span>
            <Input.Password value={secret} placeholder={edit ? t("credential.keepSaved") : ""} onChange={(e) => setSecret(e.target.value)} />
          </div>
        </div>
        {hint}
      </>
    );
  } else if (kind === "env") {
    body = (
      <>
        <div className={styles.field}>
          <span className={styles.label}>{t("credential.variableName")}</span>
          <Input style={{ width: 320 }} className={styles.mono} value={name} placeholder={t("credential.variableExample")} onChange={(e) => onEnvName(e.target.value)} />
          {name && !envNameOk && <div className={`${styles.recog} ${styles.recogErr}`}>{t("credential.variableRule")}</div>}
        </div>
        <div className={styles.field}>
          <span className={styles.label}>{t("credential.value")}</span>
          {secretFlag ? (
            <Input.Password className={styles.mono} value={secret} placeholder={edit && editing?.secret ? t("credential.keepSaved") : ""} onChange={(e) => setSecret(e.target.value)} />
          ) : (
            <Input value={value} onChange={(e) => setValue(e.target.value)} />
          )}
        </div>
        <div className={styles.field} style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Switch checked={secretFlag} onChange={setSecretFlag} />
          <div>
            <b style={{ fontSize: 13.5 }}>{t("credential.secret")}</b>
            <div className={styles.help} style={{ marginTop: 0 }}>{t("credential.secretHint")}</div>
          </div>
        </div>
        {hint}
      </>
    );
  } else {
    body = (
      <>
        <div className={styles.field}>
          <span className={styles.label}>{t("credential.placedAt")}</span>
          <Input style={{ width: 360 }} className={styles.mono} value={name} placeholder={t("credential.pathHint")} onChange={(e) => setName(e.target.value)} />
          <div className={styles.sug}>
            {FILE_SUGGESTIONS.map((s) => (
              <a key={s} onClick={() => setName(s)}>
                {s}
              </a>
            ))}
          </div>
        </div>
        <div className={styles.field}>
          <span className={styles.label}>{t("common.content")}</span>
          <Input.TextArea rows={6} className={styles.mono} value={secret} placeholder={edit ? t("credential.keepSaved") : t("credential.filePlaceholder")} onChange={(e) => setSecret(e.target.value)} onDrop={(e) => {
            const file = e.dataTransfer.files?.[0];
            if (!file) return;
            e.preventDefault();
            void file.text().then(setSecret);
          }} />
        </div>
        <div className={styles.field}>
          <span className={styles.label}>{t("common.remark")}</span>
          <Input style={{ width: 320 }} value={note} placeholder={t("credential.fileNameExample")} onChange={(e) => setNote(e.target.value)} />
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
      okText={edit ? t("common.save") : kind === "ssh" && mode === "generate" ? t("credential.generate") : t("common.add")}
      cancelText={t("common.cancel")}
      okButtonProps={{ disabled: !ok }}
      confirmLoading={saving}
      onOk={() => void save()}
    >
      {body}
      {error && <Alert style={{ marginTop: 12 }} type="error" showIcon message={error} />}
      <Typography.Paragraph type="secondary" style={{ margin: "12px 0 0", fontSize: 12 }}>
        {t("credential.immediate")}
      </Typography.Paragraph>
    </Modal>
  );
}
