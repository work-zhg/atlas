"use client";

/**
 * 当前实例设置：连接信息、测试连接（只读以上）；改名称和新账号规则、换令牌、断开（这个实例的 Owner）。
 * ★ 断开只删本系统里关于这个实例的数据（账号对应），实例上的账号、项目一样不动；重新接入后要重新确认对应。
 */
import { errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Divider, Form, Input, InputNumber, Modal, Select, Space, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { fmtDate, fmtTime } from "@/lib/format";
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
  const base = `/instances/${instance.instance_uuid}`;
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
    mutationFn: async () => api.patch<Instance>(base, await form.validateFields()),
    onSuccess: async () => {
      await refresh();
      message.success("已保存");
    },
  });
  const test = useMutation({ mutationFn: () => api.post<HostInfo>(`${base}/test`), onSuccess: setInfo });
  const replace = useMutation({
    mutationFn: () =>
      api.put<HostInfo>(`${base}/credential`, {
        secret,
        github_installation_id: isGithub ? installation : undefined,
      }),
    onSuccess: async (i) => {
      setInfo(i);
      setSecret("");
      await refresh();
      message.success("已换上新令牌，连接恢复正常");
    },
  });
  const disconnect = useMutation({
    mutationFn: () => api.delete<void>(base),
    onSuccess: async () => {
      await Promise.all([refresh(), qc.invalidateQueries({ queryKey: ["me"] })]);
      message.success(`已断开 ${instance.name}`);
      onClose();
      router.push("/");
    },
  });

  return (
    <Modal open={open} title="实例设置" width={640} onCancel={onClose} footer={null} destroyOnHidden>
      <dl className="cr-kv">
        <dt>类型</dt>
        <dd>
          <KindLogo kind={instance.kind} size={18} />
          {instance.kind_title}
        </dd>
        <dt>地址</dt>
        <dd>
          <a href={instance.base_url} target="_blank" rel="noopener noreferrer">
            {instance.base_url}
          </a>
        </dd>
        <dt>SSH 地址</dt>
        <dd className="cr-mono">{instance.ssh_endpoint ?? "—"}</dd>
        <dt>连接凭据</dt>
        <dd>
          <span className="cr-mono">{instance.credential_hint ?? "—"}</span>
          {instance.credential_expires_at && <Tag>{fmtDate(instance.credential_expires_at)} 到期</Tag>}
        </dd>
        <dt>连接状态</dt>
        <dd>
          <Tag color={instance.health === "ok" ? "success" : "error"}>{instance.health_text}</Tag>
          {instance.health_reason && <span className="cr-xs cr-muted">{instance.health_reason}</span>}
        </dd>
        <dt>接入时间</dt>
        <dd>{fmtTime(instance.created_at)}</dd>
      </dl>
      <div style={{ marginTop: 12 }}>
        <Button size="small" loading={test.isPending} onClick={() => test.mutate()}>
          测试连接
        </Button>
      </div>
      {test.error && <Alert type="error" showIcon message={errorText(test.error)} style={{ marginTop: 8 }} />}
      {info && <HostInfoView info={info} />}

      <Divider />
      <Form form={form} layout="vertical" requiredMark={false} disabled={owner.disabled}>
        <Form.Item name="name" label="显示名" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        {!isGithub && (
          <Space.Compact block>
            <Form.Item name="human_username_rule" label="人的用户名" style={{ flex: 1 }}>
              <Select
                options={[
                  { value: "same_as_account", label: "和平台账号相同" },
                  { value: "email_prefix", label: "邮箱前缀" },
                ]}
              />
            </Form.Item>
            <Form.Item name="agent_prefix" label="数字员工前缀" style={{ flex: 1, marginLeft: 12 }} rules={[{ required: true }]}>
              <Input />
            </Form.Item>
            <Form.Item name="agent_mail_domain" label="数字员工邮箱域名" style={{ flex: 1.4, marginLeft: 12 }}>
              <Input />
            </Form.Item>
          </Space.Compact>
        )}
      </Form>
      <Tip title={owner.disabled ? owner.title : undefined}>
        <Button type="primary" disabled={owner.disabled} loading={save.isPending} onClick={() => save.mutate()}>
          保存
        </Button>
      </Tip>
      {save.error && <Alert type="error" showIcon message={errorText(save.error)} style={{ marginTop: 8 }} />}

      <Divider />
      <div className="cr-label">{isGithub ? "换 App 私钥" : "换令牌"}</div>
      <Space.Compact block>
        {isGithub && (
          <InputNumber
            placeholder="安装号"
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
            placeholder="新的管理员令牌（先测试再保存）"
            value={secret}
            disabled={owner.disabled}
            onChange={(e) => setSecret(e.target.value)}
          />
        )}
        <Tip title={owner.disabled ? owner.title : undefined}>
          <Button disabled={owner.disabled || !secret.trim()} loading={replace.isPending} onClick={() => replace.mutate()}>
            换上
          </Button>
        </Tip>
      </Space.Compact>
      {replace.error && <Alert type="error" showIcon message={errorText(replace.error)} style={{ marginTop: 8 }} />}

      <Divider />
      <div className="cr-label" style={{ color: "var(--danger)" }}>
        断开
      </div>
      <div className="cr-sm cr-muted" style={{ marginBottom: 8 }}>
        只删本系统里关于这个实例的数据（账号对应），实例上的账号、项目、成员一样不动；重新接入后要重新确认对应关系。
        输入实例名 <b>{instance.name}</b> 确认。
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
            断开
          </Button>
        </Tip>
      </Space.Compact>
      {disconnect.error && <Alert type="error" showIcon message={errorText(disconnect.error)} style={{ marginTop: 8 }} />}
    </Modal>
  );
}
