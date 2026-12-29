"use client";

import { errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, InputNumber, Modal, Radio, Select, Space, Tag } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import type { HostInfo, HostKind } from "@/lib/types";

import { Hint, KindLogo } from "./common";

interface Values {
  kind: HostKind;
  name?: string;
  base_url: string;
  secret: string;
  github_app_id?: number;
  github_installation_id?: number;
  human_username_rule: "same_as_account" | "email_prefix";
  agent_prefix: string;
  agent_mail_domain?: string;
}

const PLACEHOLDER: Record<HostKind, string> = {
  gitlab: "https://gitlab.company.com",
  github: "https://github.com/company-org",
  gitea: "https://git.company.com",
};

export function HostInfoView({ info }: { info: HostInfo }) {
  return (
    <div style={{ padding: "12px 14px", background: "var(--bg-2)", borderRadius: 8, marginTop: 4 }}>
      <dl className="cr-kv">
        <dt>{t("common.version")}</dt>
        <dd>{info.version}</dd>
        <dt>{t("connect.tokenOwner")}</dt>
        <dd>
          {info.holder}
          {info.is_admin ? <Tag color="success">{t("connect.admin")}</Tag> : <Tag color="error">{t("connect.notAdmin")}</Tag>}
        </dd>
        {info.scopes && (
          <>
            <dt>{t("common.permissions")}</dt>
            <dd>
              {info.scopes.map((s) => (
                <Tag key={s} className="cr-mono" style={{ margin: 0 }}>
                  {s}
                </Tag>
              ))}
            </dd>
          </>
        )}
        <dt>{t("connect.sshUrl")}</dt>
        <dd className="cr-mono">{info.ssh_endpoint ?? "—"}</dd>
        {info.expires_at && (
          <>
            <dt>{t("connect.tokenExpires")}</dt>
            <dd>{info.expires_at}</dd>
          </>
        )}
        <dt>{t("connect.abilities")}</dt>
        <dd>
          {info.capabilities
            .filter((c) => c.key !== "filter_by_user")
            .map((c) => (
              <Tag key={c.key} color={c.supported ? "success" : undefined} title={c.reason ?? undefined} style={{ margin: 0 }}>
                {c.supported ? "✓" : "✗"} {c.name}
              </Tag>
            ))}
        </dd>
      </dl>
      <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 4 }}>
        {info.problems.map((p) => (
          <Hint key={p} tone="bad">
            {p}
          </Hint>
        ))}
        {info.warnings.map((w) => (
          <Hint key={w} tone="warn">
            {w}
          </Hint>
        ))}
        {!info.problems.length && <Hint tone="ok">{t("connect.ready")}</Hint>}
      </div>
    </div>
  );
}

export function ConnectModal({
  open,
  onClose,
  onConnected,
}: {
  open: boolean;
  onClose: () => void;
  onConnected: (instanceUuid: string) => void;
}) {
  const [form] = Form.useForm<Values>();
  const kind = Form.useWatch("kind", form) ?? "gitlab";
  const [info, setInfo] = useState<HostInfo | null>(null);
  const qc = useQueryClient();
  const { message } = App.useApp();

  useEffect(() => {
    if (open) {
      form.resetFields();
      setInfo(null);
    }
  }, [open, form]);

  const credentials = (v: Values) => ({
    kind: v.kind,
    base_url: v.base_url,
    secret: v.secret,
    github_app_id: v.kind === "github" ? v.github_app_id : undefined,
    github_installation_id: v.kind === "github" ? v.github_installation_id : undefined,
  });

  const test = useMutation({
    mutationFn: async () => {
      const v = await form.validateFields(["kind", "base_url", "secret", "github_app_id", "github_installation_id"]);
      return api.post("/instances/test", credentials(v as Values));
    },
    onSuccess: setInfo,
    onError: () => setInfo(null),
  });

  const connect = useMutation({
    mutationFn: async () => {
      const v = await form.validateFields();
      return api.post("/instances", {
        ...credentials(v),
        name: v.name ?? "",
        human_username_rule: v.human_username_rule,
        agent_prefix: v.agent_prefix,
        agent_mail_domain: v.agent_mail_domain ?? "",
      });
    },
    onSuccess: async (inst) => {
      await Promise.all([qc.invalidateQueries({ queryKey: ["instances"] }), qc.invalidateQueries({ queryKey: ["me"] })]);
      message.success(t("connect.done", { name: inst.name }));
      onConnected(inst.instance_uuid);
    },
  });

  return (
    <Modal
      open={open}
      title={t("instance.connect")}
      width={640}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <Space>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button loading={test.isPending} onClick={() => test.mutate()}>
            {t("common.testConnection")}
          </Button>
          <Button
            type="primary"
            loading={connect.isPending}
            disabled={!info || info.problems.length > 0}
            title={!info ? t("connect.testFirst") : undefined}
            onClick={() => connect.mutate()}
          >
            {t("connect.ok")}
          </Button>
        </Space>
      }
    >
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        initialValues={{ kind: "gitlab", human_username_rule: "same_as_account", agent_prefix: "atlas-" }}
        onValuesChange={(changed) => {
          if ("kind" in changed || "base_url" in changed || "secret" in changed) setInfo(null);
        }}
      >
        <Form.Item name="kind" label={t("common.type")}>
          <Radio.Group>
            {(["gitlab", "github", "gitea"] as HostKind[]).map((k) => (
              <Radio.Button key={k} value={k}>
                <span className="cr-row" style={{ display: "inline-flex" }}>
                  <KindLogo kind={k} size={16} />
                  {k === "gitlab" ? t("connect.gitlab") : k === "github" ? t("connect.githubOrg") : "Gitea"}
                </span>
              </Radio.Button>
            ))}
          </Radio.Group>
        </Form.Item>
        <Form.Item name="base_url" label={t("common.address")} rules={[{ required: true, message: t("connect.enterUrl") }]}>
          <Input placeholder={PLACEHOLDER[kind]} />
        </Form.Item>
        {kind === "github" ? (
          <>
            <Space.Compact block>
              <Form.Item name="github_app_id" label="App id" rules={[{ required: true }]} style={{ flex: 1 }}>
                <InputNumber style={{ width: "100%" }} controls={false} />
              </Form.Item>
              <Form.Item name="github_installation_id" label={t("connect.installationId")} rules={[{ required: true }]} style={{ flex: 1, marginLeft: 12 }}>
                <InputNumber style={{ width: "100%" }} controls={false} />
              </Form.Item>
            </Space.Compact>
            <Form.Item
              name="secret"
              label={t("connect.appKey")}
              extra={t("connect.appKeyNote")}
              rules={[{ required: true, message: t("connect.enterAppKey") }]}
            >
              <Input.TextArea rows={4} className="cr-mono" placeholder="-----BEGIN RSA PRIVATE KEY-----" />
            </Form.Item>
          </>
        ) : (
          <Form.Item
            name="secret"
            label={t("connect.adminToken")}
            extra={kind === "gitlab" ? t("connect.gitlabTokenNote") : t("connect.tokenNote")}
            rules={[{ required: true, message: t("connect.enterToken") }]}
          >
            <Input.Password autoComplete="off" />
          </Form.Item>
        )}
        {test.error && <Alert type="error" showIcon message={errorText(test.error)} style={{ marginBottom: 12 }} />}
        {info && <HostInfoView info={info} />}
        {info && !info.problems.length && (
          <div style={{ marginTop: 16 }}>
            <Form.Item name="name" label={t("connect.displayName")} extra={t("connect.displayNameNote")}>
              <Input placeholder={kind === "github" ? t("connect.githubNameExample") : t("connect.nameExample", { kind: kind === "gitlab" ? "GitLab" : "Gitea" })} />
            </Form.Item>
            {kind !== "github" && (
              <>
                <div className="cr-label">{t("connect.newAccounts")}</div>
                <Space.Compact block>
                  <Form.Item name="human_username_rule" label={t("connect.usernameRule")} style={{ flex: 1 }}>
                    <Select
                      options={[
                        { value: "same_as_account", label: t("connect.sameAsPlatform") },
                        { value: "email_prefix", label: t("connect.emailPrefix") },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item name="agent_prefix" label={t("connect.agentPrefix")} style={{ flex: 1, marginLeft: 12 }} rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                </Space.Compact>
                <Form.Item
                  name="agent_mail_domain"
                  label={t("connect.agentDomain")}
                  extra={t("connect.agentDomainNote")}
                  rules={[{ required: true, message: t("connect.enterAgentDomain") }]}
                >
                  <Input placeholder="noreply.company.com" />
                </Form.Item>
              </>
            )}
          </div>
        )}
        {connect.error && <Alert type="error" showIcon message={errorText(connect.error)} />}
      </Form>
    </Modal>
  );
}
