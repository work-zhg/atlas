"use client";

/**
 * SSH 密钥（c4-model/agent/credentials/design-credentials.html）：「我的凭据」和智能体编辑器里
 * 「数字员工的 SSH 密钥」共用这一块，只是归属不同（scope）。
 *
 *   新建     两步：填主机 → 平台取回主机公钥，用户对照 GitLab 核对指纹 → 生成一对，给出公钥去贴
 *   停用     下一轮起不再写进沙箱；公钥还在 GitLab 上，随时可以再启用
 *   重新生成 换一对，旧的下一轮起删掉；要去 GitLab 把公钥换成新的
 *   重新核对 主机公钥变了（GitLab 重装、换机器）时
 *   删除     平台上删掉；可能已被读走，彻底作废要到 GitLab 删公钥（操作记录里留着指纹）
 *
 * ★ 私钥会进智能体的沙箱、智能体读得到：页面上反复提醒「专用钥匙 + 最小授权 + 以 GitLab 为准」。
 * ★ 没有下载私钥、导入私钥（平台生成的专用钥匙，作废了不影响别的）。
 */
import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Collapse,
  Dropdown,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Skeleton,
  Table,
  Tag,
  Typography,
} from "antd";
import { type ReactNode, useState } from "react";

import {
  type HostProbe,
  type SshKey,
  type SshKeyEvent,
  type SshKeyScope,
  endpointText,
  useProbeHost,
  useSshKeyActions,
  useSshKeyEvents,
  useSshKeys,
} from "@/api/ssh-keys";
import { Icon } from "@/components/Icon";
import { relativeTime } from "@/lib/format";

const EVENT_TEXT: Record<SshKeyEvent["kind"], string> = {
  created: "新建",
  disabled: "停用",
  enabled: "启用",
  rekeyed: "重新生成",
  host_trusted: "重新核对主机",
  deleted: "删除",
};

const mono = { fontFamily: "var(--font-mono, ui-monospace, Menlo, monospace)", fontSize: 12 };

export function SshKeysPanel({ scope, intro }: { scope: SshKeyScope; intro?: ReactNode }) {
  const { modal, message } = AntdApp.useApp();
  const keysQ = useSshKeys(scope);
  const actions = useSshKeyActions(scope);
  const [creating, setCreating] = useState(false);
  const [trusting, setTrusting] = useState<SshKey | null>(null);
  const [shown, setShown] = useState<{ key: SshKey; title: string } | null>(null);
  const keys = keysQ.data?.data ?? [];

  const fail = (e: Error) => void message.error(e.message);

  const toggle = (k: SshKey) =>
    actions.setEnabled.mutate(
      { id: k.id, enabled: !k.enabled },
      {
        onSuccess: () =>
          message.success(k.enabled ? "已停用：下一轮起不再放进沙箱" : "已启用：下一轮起放进沙箱"),
        onError: fail,
      },
    );

  const regenerate = (k: SshKey) =>
    modal.confirm({
      title: `重新生成「${k.name}」？`,
      content:
        "换一对新的钥匙，旧的下一轮起从沙箱里删掉。生成后要到 GitLab 把旧公钥换成新的，否则智能体拉代码会失败。",
      okText: "重新生成",
      cancelText: "取消",
      onOk: () =>
        actions.regenerate.mutateAsync(k.id).then(
          (key) => setShown({ key, title: "已重新生成，请到 GitLab 换上新公钥" }),
          fail,
        ),
    });

  const remove = (k: SshKey) =>
    modal.confirm({
      title: `删除「${k.name}」？`,
      content: (
        <div>
          <p style={{ margin: "0 0 8px" }}>平台上删除后，下一轮起不再放进沙箱。</p>
          <p style={{ margin: 0 }}>
            私钥可能已经被沙箱里的程序读到过：<b>要彻底作废，请到 GitLab 删除这把公钥</b>
            （指纹 <span style={mono}>{k.fingerprint}</span>）。
          </p>
        </div>
      ),
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: () => actions.remove.mutateAsync(k.id).then(() => message.success("已删除"), fail),
    });

  return (
    <div style={{ maxWidth: 820 }}>
      {intro}
      <Alert
        type="warning"
        showIcon
        style={{ marginBottom: 12 }}
        message="私钥会放进智能体的沙箱，智能体和它运行的程序都读得到"
        description={
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
            <li>这里的钥匙只给智能体用，不要再登记到别的地方。</li>
            <li>只拉代码时，把公钥加成项目的「部署密钥」，只加到需要的项目上；要推代码再给写权限。</li>
            <li>停用、删除只保证以后不再放进沙箱；要彻底作废，请到 GitLab 删除这把公钥。</li>
          </ul>
        }
      />
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", margin: "4px 0 10px" }}>
        <span style={{ color: "var(--fg-3)", fontSize: 12.5 }}>
          同一台主机只能配一把：要访问多个项目，把同一把公钥加到这些项目上。改动从下一轮对话起生效。
        </span>
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
          新建 SSH 密钥
        </Button>
      </div>

      {keysQ.isPending && <Skeleton active paragraph={{ rows: 3 }} />}
      {keysQ.error && <Alert type="error" showIcon message={keysQ.error.message} />}
      {keysQ.data && keys.length === 0 && (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有 SSH 密钥" style={{ margin: "24px 0" }} />
      )}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {keys.map((k) => (
          <KeyCard
            key={k.id}
            k={k}
            busy={actions.setEnabled.isPending}
            onToggle={() => toggle(k)}
            onShow={() => setShown({ key: k, title: `「${k.name}」的公钥` })}
            onRegenerate={() => regenerate(k)}
            onTrust={() => setTrusting(k)}
            onRemove={() => remove(k)}
          />
        ))}
      </div>

      <Events scope={scope} />

      {creating && (
        <CreateModal
          scope={scope}
          onClose={() => setCreating(false)}
          onCreated={(key) => {
            setCreating(false);
            setShown({ key, title: "已生成，请把公钥加到 GitLab" });
          }}
        />
      )}
      {trusting && <TrustHostModal scope={scope} sshKey={trusting} onClose={() => setTrusting(null)} />}
      {shown && <PublicKeyModal sshKey={shown.key} title={shown.title} onClose={() => setShown(null)} />}
    </div>
  );
}

function KeyCard({
  k,
  busy,
  onToggle,
  onShow,
  onRegenerate,
  onTrust,
  onRemove,
}: {
  k: SshKey;
  busy: boolean;
  onToggle: () => void;
  onShow: () => void;
  onRegenerate: () => void;
  onTrust: () => void;
  onRemove: () => void;
}) {
  return (
    <div
      style={{
        border: "1px solid var(--border, #e5e6eb)",
        borderRadius: 10,
        padding: "12px 14px",
        opacity: k.enabled ? 1 : 0.75,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Icon name="key" size={16} />
        <b>{k.name}</b>
        <span style={{ color: "var(--fg-3)" }}>{endpointText(k)}</span>
        {k.enabled ? <Tag color="success">启用中</Tag> : <Tag>已停用</Tag>}
        <span style={{ flex: 1 }} />
        <Button size="small" onClick={onShow}>
          查看公钥
        </Button>
        <Button size="small" loading={busy} onClick={onToggle}>
          {k.enabled ? "停用" : "启用"}
        </Button>
        <Dropdown
          trigger={["click"]}
          placement="bottomRight"
          menu={{
            items: [
              { key: "regenerate", icon: <Icon name="retry" size={14} />, label: "重新生成" },
              { key: "trust", icon: <Icon name="shield" size={14} />, label: "重新核对主机" },
              { type: "divider" as const },
              { key: "remove", icon: <Icon name="trash" size={14} />, label: "删除", danger: true },
            ],
            onClick: ({ key }) => (key === "regenerate" ? onRegenerate() : key === "trust" ? onTrust() : onRemove()),
          }}
        >
          <Button size="small" type="text" icon={<Icon name="more" size={16} />} aria-label={`${k.name} 的更多操作`} />
        </Dropdown>
      </div>
      <dl style={{ margin: "10px 0 0", display: "grid", gridTemplateColumns: "84px 1fr", rowGap: 6, fontSize: 12.5 }}>
        <dt style={{ color: "var(--fg-3)" }}>公钥</dt>
        <dd style={{ margin: 0, minWidth: 0 }}>
          <Typography.Text copyable={{ text: k.public_key, tooltips: ["复制公钥", "已复制"] }} style={mono} ellipsis>
            {k.public_key}
          </Typography.Text>
        </dd>
        <dt style={{ color: "var(--fg-3)" }}>公钥指纹</dt>
        <dd style={{ margin: 0, ...mono }}>{k.fingerprint}</dd>
        <dt style={{ color: "var(--fg-3)" }}>主机指纹</dt>
        <dd style={{ margin: 0, ...mono }}>
          {k.host_keys.map((h) => (
            <div key={h.fingerprint}>
              {h.type} {h.fingerprint}
            </div>
          ))}
        </dd>
        <dt style={{ color: "var(--fg-3)" }}>最近使用</dt>
        <dd style={{ margin: 0 }}>
          {k.last_delivered_at ? `${relativeTime(k.last_delivered_at)}放进过沙箱` : "还没有放进过沙箱"}
          <span style={{ color: "var(--fg-3)" }}>
            {" "}
            · 创建于 {relativeTime(k.created_at)}
            {k.version > 1 ? ` · 第 ${k.version} 版` : ""}
          </span>
        </dd>
      </dl>
    </div>
  );
}

/** 主机公钥的指纹：用户对照 GitLab「帮助 → 实例配置」页核对 */
function HostKeysCheck({ probe, checked, onCheck }: { probe: HostProbe; checked: boolean; onCheck: (v: boolean) => void }) {
  return (
    <div>
      <p style={{ margin: "0 0 8px" }}>
        平台连到 <b>{endpointText(probe)}</b>，它给出的主机公钥指纹：
      </p>
      <Table
        size="small"
        rowKey="fingerprint"
        pagination={false}
        dataSource={probe.host_keys}
        columns={[
          { title: "类型", dataIndex: "type", width: 180 },
          { title: "指纹", dataIndex: "fingerprint", render: (v: string) => <span style={mono}>{v}</span> },
        ]}
      />
      <p style={{ margin: "10px 0 6px", color: "var(--fg-3)", fontSize: 12.5 }}>
        请对照 GitLab「帮助 → 实例配置」页上的 SSH 主机密钥指纹（或问 GitLab 管理员）。不一致说明连到的可能不是真的
        GitLab，不要确认。
      </p>
      <Checkbox checked={checked} onChange={(e) => onCheck(e.target.checked)}>
        我核对过，上面的指纹都和 GitLab 列出的一致
      </Checkbox>
    </div>
  );
}

function CreateModal({
  scope,
  onClose,
  onCreated,
}: {
  scope: SshKeyScope;
  onClose: () => void;
  onCreated: (key: SshKey) => void;
}) {
  const { message } = AntdApp.useApp();
  const [form] = Form.useForm<{ name: string; host: string; port: number }>();
  const probe = useProbeHost();
  const { create } = useSshKeyActions(scope);
  const [found, setFound] = useState<HostProbe | null>(null);
  const [checked, setChecked] = useState(false);

  const fetchHost = async () => {
    const v = await form.validateFields();
    probe.mutate(
      { host: v.host.trim(), port: v.port ?? 22 },
      {
        onSuccess: (p) => {
          setFound(p);
          setChecked(false);
        },
      },
    );
  };

  const submit = () => {
    if (!found) return;
    const v = form.getFieldsValue();
    create.mutate(
      {
        name: v.name.trim(),
        host: found.host,
        port: found.port,
        confirmed: found.host_keys.map((h) => h.fingerprint),
      },
      { onSuccess: onCreated, onError: (e) => void message.error(e.message) },
    );
  };

  return (
    <Modal
      open
      title="新建 SSH 密钥"
      width={640}
      onCancel={onClose}
      footer={
        found ? (
          <>
            <Button onClick={() => setFound(null)}>上一步</Button>
            <Button type="primary" disabled={!checked} loading={create.isPending} onClick={submit}>
              确认并生成
            </Button>
          </>
        ) : (
          <>
            <Button onClick={onClose}>取消</Button>
            <Button type="primary" loading={probe.isPending} onClick={() => void fetchHost()}>
              下一步：核对主机
            </Button>
          </>
        )
      }
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ port: 22 }}
        style={{ display: found ? "none" : undefined }}
        requiredMark={false}
      >
        <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "起个名字，如「公司 GitLab」" }]}>
          <Input maxLength={64} placeholder="公司 GitLab" />
        </Form.Item>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 120px", gap: 12 }}>
          <Form.Item
            name="host"
            label="主机"
            extra="只填主机名，如 gitlab.example.com（git@gitlab.example.com:组/项目.git 里 @ 和 : 之间的部分）"
            rules={[{ required: true, whitespace: true, message: "填 GitLab 的主机名" }]}
          >
            <Input placeholder="gitlab.example.com" />
          </Form.Item>
          <Form.Item name="port" label="SSH 端口">
            <InputNumber min={1} max={65535} style={{ width: "100%" }} />
          </Form.Item>
        </div>
        {probe.error && <Alert type="error" showIcon message={probe.error.message} />}
      </Form>
      {found && <HostKeysCheck probe={found} checked={checked} onCheck={setChecked} />}
    </Modal>
  );
}

function TrustHostModal({ scope, sshKey: k, onClose }: { scope: SshKeyScope; sshKey: SshKey; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const probe = useProbeHost();
  const { trustHost } = useSshKeyActions(scope);
  const [found, setFound] = useState<HostProbe | null>(null);
  const [checked, setChecked] = useState(false);
  return (
    <Modal
      open
      title={`重新核对主机：${endpointText(k)}`}
      width={640}
      onCancel={onClose}
      okText={found ? "确认" : "取回主机公钥"}
      cancelText="取消"
      okButtonProps={{ disabled: !!found && !checked }}
      confirmLoading={probe.isPending || trustHost.isPending}
      onOk={() => {
        if (!found) {
          probe.mutate(
            { host: k.host, port: k.port },
            {
              onSuccess: (p) => {
                setFound(p);
                setChecked(false);
              },
            },
          );
          return;
        }
        trustHost.mutate(
          { id: k.id, confirmed: found.host_keys.map((h) => h.fingerprint) },
          {
            onSuccess: () => {
              message.success("已更新主机公钥：下一轮起生效");
              onClose();
            },
            onError: (e) => void message.error(e.message),
          },
        );
      }}
    >
      {!found && (
        <p style={{ margin: 0 }}>
          GitLab 重装或换了机器后，沙箱里的 ssh 会因为主机公钥变了而拒绝连接（这是该有的表现：它也可能是冒充的主机）。
          确认主机确实换过钥匙后，在这里重新取回、核对一次。
        </p>
      )}
      {probe.error && <Alert type="error" showIcon message={probe.error.message} />}
      {found && <HostKeysCheck probe={found} checked={checked} onCheck={setChecked} />}
    </Modal>
  );
}

function PublicKeyModal({ sshKey: k, title, onClose }: { sshKey: SshKey; title: string; onClose: () => void }) {
  return (
    <Modal open title={title} width={680} onCancel={onClose} footer={<Button type="primary" onClick={onClose}>完成</Button>}>
      <Typography.Paragraph
        copyable={{ text: k.public_key, tooltips: ["复制公钥", "已复制"] }}
        style={{ ...mono, background: "var(--bg-2, #f7f8fa)", padding: "10px 12px", borderRadius: 8, wordBreak: "break-all" }}
      >
        {k.public_key}
      </Typography.Paragraph>
      <p style={{ margin: "0 0 8px" }}>
        公钥末尾的 <span style={mono}>{k.public_key.split(" ").pop()}</span> 是它在平台的编号，GitLab 上一眼就能认出这一把。放哪里：
      </p>
      <Table
        size="small"
        pagination={false}
        rowKey="where"
        dataSource={[
          {
            where: "项目的部署密钥（推荐）",
            how: "项目 → 设置 → 仓库 → 部署密钥（要维护者权限）；同一把可以加到多个项目",
            scope: "只有加了它的项目；默认只读，勾选才能写",
          },
          {
            where: "个人 SSH Keys",
            how: "GitLab 个人设置 → SSH Keys",
            scope: "这个人能访问的所有项目，能读能写",
          },
        ]}
        columns={[
          { title: "放在", dataIndex: "where", width: 170 },
          { title: "在哪加", dataIndex: "how" },
          { title: "能访问", dataIndex: "scope", width: 200 },
        ]}
      />
      <p style={{ margin: "10px 0 0", color: "var(--fg-3)", fontSize: 12.5 }}>
        加好后，从下一轮对话起，智能体在沙箱里就能直接 <span style={mono}>git clone git@{endpointText(k)}:组/项目.git</span>。
      </p>
    </Modal>
  );
}

function Events({ scope }: { scope: SshKeyScope }) {
  const [open, setOpen] = useState(false);
  const eventsQ = useSshKeyEvents(scope, open);
  return (
    <Collapse
      ghost
      style={{ marginTop: 16 }}
      onChange={(keys) => setOpen((keys as string[]).includes("events"))}
      items={[
        {
          key: "events",
          label: "操作记录（删了的密钥也在，出事时按指纹到 GitLab 找该删的那把公钥）",
          children: (
            <Table<SshKeyEvent>
              size="small"
              rowKey="id"
              loading={eventsQ.isLoading}
              dataSource={eventsQ.data?.data ?? []}
              pagination={{ pageSize: 10, hideOnSinglePage: true }}
              columns={[
                { title: "时间", dataIndex: "at", width: 120, render: (v: string) => relativeTime(v) },
                { title: "操作", dataIndex: "kind", width: 110, render: (v: SshKeyEvent["kind"]) => EVENT_TEXT[v] ?? v },
                { title: "密钥", render: (_: unknown, e) => `${e.key_name}（${e.endpoint}）` },
                { title: "公钥指纹", dataIndex: "fingerprint", render: (v: string) => <span style={mono}>{v}</span> },
                { title: "操作人", dataIndex: "actor_name", width: 100, render: (v: string) => v || "—" },
              ]}
            />
          ),
        },
      ]}
    />
  );
}
