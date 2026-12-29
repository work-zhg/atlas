"use client";

import { date, dateTime, errorText, Rich } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Divider, Form, Input, InputNumber, Modal, Select, Space, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { guard } from "@/lib/session";
import type { HostInfo, Instance } from "@/lib/types";

import { KindLogo, Tip } from "./common";
import { HostInfoView } from "./ConnectModal";

interface RuleValues {
  name: string;
  human_username_rule: "same_as_account" | "email_prefix";
  agent_prefix: string;
  agent_mail_domain: string;
}

export function SettingsModal({ open, instance, onClose }: { open: boolean; instance: Instance; onClose: () => void }) {
  const [form] = Form.useForm<RuleValues>();
  const [secret, setSecret] = useState("");
  const [installation, setInstallation] = useState<number | null>(null);
  const [confirmName, setConfirmName] = useState("");
  const [info, setInfo] = useState<HostInfo | null>(null);
  const qc = useQueryClient();
  const router = useRouter();
  const { message } = App.useApp();
  const owner = guard(instance.level, "OWNER");
  const base = `/instances/${instance.instance_uuid}` as const;
  const isGithub = instance.kind === "github";

  useEffect(() => {
    if (open) {
      form.setFieldsValue({
        name: instance.name,
        human_username_rule: instance.human_username_rule ?? "same_as_account",
        agent_prefix: instance.agent_prefix ?? "atlas-",
        agent_mail_domain: instance.agent_mail_domain ?? "",
      });
      setSecret("");
      setInstallation(instance.github_installation_id);
      setConfirmName("");
      setInfo(null);
    }
  }, [open, instance, form]);

  const refresh = () => qc.invalidateQueries({ queryKey: ["instances"] });

  const save = useMutation({
    mutationFn: async () => api.patch(base, await form.validateFields()),
    onSuccess: async () => {
      await refresh();
      message.success(t("common.saved"));
    },
  });
  const test = useMutation({ mutationFn: () => api.post(`${base}/test`), onSuccess: setInfo });
  const replace = useMutation({
    mutationFn: () =>
      api.put(`${base}/credential`, {
        secret,
        github_installation_id: isGithub ? installation : undefined,
      }),
    onSuccess: async (i) => {
      setInfo(i);
      setSecret("");
      await refresh();
      message.success(t("settings.tokenReplaced"));
    },
  });
  const disconnect = useMutation({
    mutationFn: () => api.del(base),
    onSuccess: async () => {
      await Promise.all([refresh(), qc.invalidateQueries({ queryKey: ["me"] })]);
      message.success(t("settings.disconnected", { name: instance.name }));
      onClose();
      router.push("/");
    },
  });

  return (
    <Modal open={open} title={t("settings.title")} width={640} onCancel={onClose} footer={null} destroyOnHidden>
      <dl className="cr-kv">
        <dt>{t("common.type")}</dt>
        <dd>
          <KindLogo kind={instance.kind} size={18} />
          {instance.kind_title}
        </dd>
        <dt>{t("common.address")}</dt>
        <dd>
          <a href={instance.base_url} target="_blank" rel="noopener noreferrer">
            {instance.base_url}
          </a>
        </dd>
        <dt>{t("connect.sshUrl")}</dt>
        <dd className="cr-mono">{instance.ssh_endpoint ?? "—"}</dd>
        <dt>{t("settings.credential")}</dt>
        <dd>
          <span className="cr-mono">{instance.credential_hint ?? "—"}</span>
          {instance.credential_expires_at && <Tag>{t("settings.expires", { time: date(instance.credential_expires_at) })}</Tag>}
        </dd>
        <dt>{t("settings.connection")}</dt>
        <dd>
          <Tag color={instance.health === "ok" ? "success" : "error"}>{instance.health_text}</Tag>
          {instance.health_reason && <span className="cr-xs cr-muted">{instance.health_reason}</span>}
        </dd>
        <dt>{t("settings.connectedAt")}</dt>
        <dd>{dateTime(instance.created_at)}</dd>
      </dl>
      <div style={{ marginTop: 12 }}>
        <Button size="small" loading={test.isPending} onClick={() => test.mutate()}>
          {t("common.testConnection")}
        </Button>
      </div>
      {test.error && <Alert type="error" showIcon message={errorText(test.error)} style={{ marginTop: 8 }} />}
      {info && <HostInfoView info={info} />}

      <Divider />
      <Form form={form} layout="vertical" requiredMark={false} disabled={owner.disabled}>
        <Form.Item name="name" label={t("connect.displayName")} rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        {!isGithub && (
          <Space.Compact block>
            <Form.Item name="human_username_rule" label={t("connect.usernameRule")} style={{ flex: 1 }}>
              <Select
                options={[
                  { value: "same_as_account", label: t("connect.sameAsPlatform") },
                  { value: "email_prefix", label: t("connect.emailPrefix") },
                ]}
              />
            </Form.Item>
            <Form.Item name="agent_prefix" label={t("settings.agentPrefix")} style={{ flex: 1, marginLeft: 12 }} rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="agent_mail_domain" label={t("connect.agentDomain")} style={{ flex: 1.4, marginLeft: 12 }}>
              <Input />
            </Form.Item>
          </Space.Compact>
        )}
      </Form>
      <Tip title={owner.disabled ? owner.title : undefined}>
        <Button type="primary" disabled={owner.disabled} loading={save.isPending} onClick={() => save.mutate()}>
          {t("common.save")}
        </Button>
      </Tip>
      {save.error && <Alert type="error" showIcon message={errorText(save.error)} style={{ marginTop: 8 }} />}

      <Divider />
      <div className="cr-label">{isGithub ? t("settings.replaceKey") : t("settings.replaceToken")}</div>
      <Space.Compact block>
        {isGithub && (
          <InputNumber
            placeholder={t("connect.installationId")}
            value={installation}
            onChange={(v) => setInstallation(v)}
            disabled={owner.disabled}
            controls={false}
            style={{ width: 140 }}
          />
        )}
        {isGithub ? (
          <Input.TextArea
            rows={2}
            className="cr-mono"
            placeholder="-----BEGIN RSA PRIVATE KEY-----"
            value={secret}
            disabled={owner.disabled}
            onChange={(e) => setSecret(e.target.value)}
          />
        ) : (
          <Input.Password
            autoComplete="off"
            placeholder={t("settings.newToken")}
            value={secret}
            disabled={owner.disabled}
            onChange={(e) => setSecret(e.target.value)}
          />
        )}
        <Tip title={owner.disabled ? owner.title : undefined}>
          <Button disabled={owner.disabled || !secret.trim()} loading={replace.isPending} onClick={() => replace.mutate()}>
            {t("settings.replaceOk")}
          </Button>
        </Tip>
      </Space.Compact>
      {replace.error && <Alert type="error" showIcon message={errorText(replace.error)} style={{ marginTop: 8 }} />}

      <Divider />
      <div className="cr-label" style={{ color: "var(--danger)" }}>
        {t("settings.disconnect")}
      </div>
      <div className="cr-sm cr-muted" style={{ marginBottom: 8 }}>
        <Rich>{t.rich("settings.disconnectEffect", { name: <b>{instance.name}</b> })}</Rich>
      </div>
      <Space.Compact block>
        <Input value={confirmName} onChange={(e) => setConfirmName(e.target.value)} placeholder={instance.name} disabled={owner.disabled} />
        <Tip title={owner.disabled ? owner.title : undefined}>
          <Button
            danger
            disabled={owner.disabled || confirmName !== instance.name}
            loading={disconnect.isPending}
            onClick={() => disconnect.mutate()}
          >
            {t("settings.disconnect")}
          </Button>
        </Tip>
      </Space.Compact>
      {disconnect.error && <Alert type="error" showIcon message={errorText(disconnect.error)} style={{ marginTop: 8 }} />}
    </Modal>
  );
}
