"use client";

/**
 * 接入实例（c4-model/coderepo/dynamic/dynamic-onboard.html）：填类型、地址、凭据 → 测试连接（版本、令牌持有人、
 * 能做什么、有什么问题）→ 填新账号规则 → 接入。令牌只在这次请求里，服务端交 KMS 加密后只存密文。
 */
import { errorText } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, InputNumber, Modal, Radio, Select, Space, Tag } from "antd";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { HostInfo, HostKind, Instance } from "@/lib/types";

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
        <dt>版本</dt>
        <dd>{info.version}</dd>
        <dt>令牌持有人</dt>
        <dd>
          {info.holder}
          {info.is_admin ? <Tag color="success">管理员</Tag> : <Tag color="error">不是管理员</Tag>}
        </dd>
        {info.scopes && (
          <>
            <dt>权限</dt>
            <dd>
              {info.scopes.map((s) => (
                <Tag key={s} className="cr-mono" style={{ margin: 0 }}>
                  {s}
                </Tag>
              ))}
            </dd>
          </>
        )}
        <dt>SSH 地址</dt>
        <dd className="cr-mono">{info.ssh_endpoint ?? "—"}</dd>
        {info.expires_at && (
          <>
            <dt>令牌到期</dt>
            <dd>{info.expires_at}</dd>
          </>
        )}
        <dt>能做什么</dt>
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
        {!info.problems.length && <Hint tone="ok">可以接入</Hint>}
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
      return api.post<HostInfo>("/instances/test", credentials(v as Values));
    },
    onSuccess: setInfo,
    onError: () => setInfo(null),
  });

  const connect = useMutation({
    mutationFn: async () => {
      const v = await form.validateFields();
      return api.post<Instance>("/instances", {
        ...credentials(v),
        name: v.name ?? "",
        human_username_rule: v.human_username_rule,
        agent_prefix: v.agent_prefix,
        agent_mail_domain: v.agent_mail_domain ?? "",
      });
    },
    onSuccess: async (inst) => {
      await Promise.all([qc.invalidateQueries({ queryKey: ["instances"] }), qc.invalidateQueries({ queryKey: ["me"] })]);
      message.success(`已接入 ${inst.name}`);
      onConnected(inst.instance_uuid);
    },
  });

  return (
    <Modal
      open={open}
      title="接入实例"
      width={640}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <Space>
          <Button onClick={onClose}>取消</Button>
          <Button loading={test.isPending} onClick={() => test.mutate()}>
            测试连接
          </Button>
          <Button
            type="primary"
            loading={connect.isPending}
            disabled={!info || info.problems.length > 0}
            title={!info ? "先测试连接" : undefined}
            onClick={() => connect.mutate()}
          >
            接入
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
        <Form.Item name="kind" label="类型">
          <Radio.Group>
            {(["gitlab", "github", "gitea"] as HostKind[]).map((k) => (
              <Radio.Button key={k} value={k}>
                <span className="cr-row" style={{ display: "inline-flex" }}>
                  <KindLogo kind={k} size={16} />
                  {k === "gitlab" ? "GitLab（自建）" : k === "github" ? "GitHub 组织" : "Gitea"}
                </span>
              </Radio.Button>
            ))}
          </Radio.Group>
        </Form.Item>
        <Form.Item name="base_url" label="地址" rules={[{ required: true, message: "要填实例地址" }]}>
          <Input placeholder={PLACEHOLDER[kind]} />
        </Form.Item>
        {kind === "github" ? (
          <>
            <Space.Compact block>
              <Form.Item name="github_app_id" label="App id" rules={[{ required: true }]} style={{ flex: 1 }}>
                <InputNumber style={{ width: "100%" }} controls={false} />
              </Form.Item>
              <Form.Item name="github_installation_id" label="安装号" rules={[{ required: true }]} style={{ flex: 1, marginLeft: 12 }}>
                <InputNumber style={{ width: "100%" }} controls={false} />
              </Form.Item>
            </Space.Compact>
            <Form.Item
              name="secret"
              label="App 私钥（PEM）"
              extra="组织安装的 GitHub App：权限要 Members 读写、Administration 读写。私钥只交 KMS 加密保存"
              rules={[{ required: true, message: "要贴 App 私钥" }]}
            >
              <Input.TextArea rows={4} className="cr-mono" placeholder="-----BEGIN RSA PRIVATE KEY-----" />
            </Form.Item>
          </>
        ) : (
          <Form.Item
            name="secret"
            label="管理员令牌"
            extra={kind === "gitlab" ? "管理员的个人访问令牌，scope 要 api 和 sudo；只交 KMS 加密保存" : "管理员的访问令牌；只交 KMS 加密保存"}
            rules={[{ required: true, message: "要填管理员令牌" }]}
          >
            <Input.Password autoComplete="off" />
          </Form.Item>
        )}
        {test.error && <Alert type="error" showIcon message={errorText(test.error)} style={{ marginBottom: 12 }} />}
        {info && <HostInfoView info={info} />}
        {info && !info.problems.length && (
          <div style={{ marginTop: 16 }}>
            <Form.Item name="name" label="显示名" extra="顶栏切换器里显示的名字，如「公司 GitLab」">
              <Input placeholder={kind === "github" ? "GitHub · 组织名" : `${kind === "gitlab" ? "GitLab" : "Gitea"} · 主机名`} />
            </Form.Item>
            {kind !== "github" && (
              <>
                <div className="cr-label">新建账号</div>
                <Space.Compact block>
                  <Form.Item name="human_username_rule" label="人的用户名" style={{ flex: 1 }}>
                    <Select
                      options={[
                        { value: "same_as_account", label: "和平台账号相同" },
                        { value: "email_prefix", label: "邮箱前缀" },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item name="agent_prefix" label="数字员工用户名前缀" style={{ flex: 1, marginLeft: 12 }} rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                </Space.Compact>
                <Form.Item
                  name="agent_mail_domain"
                  label="数字员工邮箱域名"
                  extra="数字员工没有邮箱：建账号时用 用户名@这个域名，一律建成外部用户"
                  rules={[{ required: true, message: "要填数字员工的邮箱域名" }]}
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
