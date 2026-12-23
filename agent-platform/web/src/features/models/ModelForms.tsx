"use client";

/**
 * 添加、编辑模型，以及私有模型的授权。
 *
 *   基本信息   模型名（调用时传的 model，添加后不能改）、显示名称、支持的接口、谁能用、描述
 *   线路       哪个账号、上游叫什么（空 = 和模型名一样）、优先级（小的先用）、权重（同优先级分流）、
 *              参数写法（通用参数写成这家厂商的哪个字段；不选 = 供应商的默认写法）
 *   参数       登记了什么，调用方就能传什么（没登记的模型网关去掉）；默认值 = 调用方没给时补的
 *   能力与价格 能看图、工具调用、思考、上下文、最大输出；价格是对内统一价（元 / 百万 token），
 *              不填 = 不计费。★ 没有按模型名带出的预置：照供应商文档登记
 *
 * ★ 授权只给人和部门（可含下级）：智能体用客户端 Key，由管理员直接分配模型，不看授权。
 */
import { DataTable, errorText } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Select,
  Space,
  Tag,
  TreeSelect,
} from "antd";
import { INTERFACE_LABEL, ParamSpecsEditor } from "@atlas/model-params-ui";
import { useMemo, useState } from "react";

import {
  type MgCaps,
  type MgGrantIn,
  type MgModel,
  type MgVisibility,
  useMgAccounts,
  useMgGrantActions,
  useMgModelActions,
  useMgParamCatalog,
} from "@/api/model-gateway";
import { Icon } from "@/components/Icon";
import styles from "@/features/catalog/catalog.module.css";
import { type DirDept, directory } from "@/features/knowledge/api";
import { grantLabel } from "./shared";

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/;

interface RouteValues {
  account_id?: string;
  upstream_model?: string;
  priority?: number;
  weight?: number;
  param_style?: string;
}

interface FormValues {
  name: string;
  display_name: string;
  visibility: MgVisibility;
  description: string;
  routes: RouteValues[];
  caps: MgCaps;
  price: { input?: number | null; cache_hit?: number | null; output?: number | null };
}

type DraftGrant = MgGrantIn & { label: string };

const EMPTY_CAPS: MgCaps = {
  interfaces: ["chat"],
  vision: false,
  tools: true,
  thinking: "none",
  context_window: null,
  max_output: null,
  params: [],
  history_thinking: "strip",
  off_max_effort: null,
};
const EFFORTS = ["low", "medium", "high", "xhigh", "max"];

export function ModelFormModal({ model: m, models, onClose }: { model?: MgModel; models: MgModel[]; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const [form] = Form.useForm<FormValues>();
  const { save } = useMgModelActions();
  const accountsQ = useMgAccounts();
  const catalogQ = useMgParamCatalog();
  const [grants, setGrants] = useState<DraftGrant[]>([]);
  const isNew = !m;
  const visibility = Form.useWatch("visibility", form);
  const interfaces = (Form.useWatch(["caps", "interfaces"], form) as MgCaps["interfaces"] | undefined) ?? m?.caps.interfaces ?? ["chat"];
  const routeValues = (Form.useWatch("routes", form) as RouteValues[] | undefined) ?? [];
  const accounts = accountsQ.data ?? [];
  const chat = interfaces.includes("chat");
  // 定制参数只能限定到这个模型线路上的账号
  const routeAccounts = accounts
    .filter((a) => routeValues.some((r) => r?.account_id === a.id))
    .map((a) => ({ value: a.id, label: a.name }));

  const initial: Partial<FormValues> = {
    name: m?.name ?? "",
    display_name: m?.display_name ?? "",
    visibility: m?.visibility ?? "private",
    description: m?.description ?? "",
    routes: m?.routes.length
      ? m.routes.map((r) => ({
          account_id: r.account_id,
          upstream_model: r.upstream_model,
          priority: r.priority,
          weight: r.weight,
          param_style: r.param_style,
        }))
      : [{ priority: 1, weight: 1 }],
    caps: m?.caps ?? EMPTY_CAPS,
    price: m
      ? { input: Number(m.price.input), cache_hit: Number(m.price.cache_hit), output: Number(m.price.output) }
      : { input: null, cache_hit: null, output: null },
  };

  const submit = async () => {
    const v = await form.validateFields();
    const body = {
      display_name: v.display_name.trim(),
      visibility: v.visibility,
      description: v.description?.trim() ?? "",
      caps: v.caps,
      price: { input: v.price?.input ?? 0, cache_hit: v.price?.cache_hit ?? 0, output: v.price?.output ?? 0 },
      enabled: m?.enabled ?? true,
      routes: v.routes.map((r) => ({
        account_id: r.account_id!,
        upstream_model: r.upstream_model?.trim() ?? "",
        priority: r.priority ?? 1,
        weight: r.weight ?? 1,
        param_style: r.param_style ?? "",
      })),
    };
    const input = isNew
      ? {
          kind: "new" as const,
          body: {
            ...body,
            name: v.name.trim(),
            grants: v.visibility === "private" ? grants.map(({ label: _, ...g }) => g) : [],
          },
        }
      : { kind: "edit" as const, id: m.id, body };
    save.mutate(input, {
      onSuccess: () => {
        message.success(isNew ? `已添加 ${v.name.trim()}` : "已保存");
        onClose();
      },
      onError: (e) => message.error(errorText(e)),
    });
  };

  return (
    <Modal
      open
      width={760}
      title={isNew ? "添加模型" : `编辑模型 · ${m.name}`}
      okText={isNew ? "添加" : "保存"}
      okButtonProps={{ loading: save.isPending }}
      onCancel={onClose}
      onOk={submit}
      destroyOnHidden
    >
      {!accountsQ.isPending && !accounts.length && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message="还没有账号：先在「账号」里登记供应商账号，模型的线路要指向账号。" />
      )}
      <Form
        form={form}
        layout="vertical"
        initialValues={initial}
        requiredMark
      >
        <div className={styles.secTitle}>基本信息</div>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item
            name="name"
            label="模型名"
            style={{ flex: 1 }}
            extra={isNew ? "调用时传的 model；添加后不能改" : undefined}
            rules={[
              { required: true, whitespace: true, message: "请填写模型名" },
              { pattern: NAME_RE, message: "只能包含字母、数字和 . _ : / -，最长 128 个字符" },
              {
                validator: (_, value: string) =>
                  isNew && models.some((x) => x.name === value?.trim())
                    ? Promise.reject(new Error("已有同名模型；模型名就是调用名，不能重复"))
                    : Promise.resolve(),
              },
            ]}
          >
            <Input disabled={!isNew} placeholder="如 deepseek-v4-pro" />
          </Form.Item>
          <Form.Item name="display_name" label="显示名称" style={{ flex: 1 }}>
            <Input placeholder="不填用模型名" maxLength={100} />
          </Form.Item>
        </Space.Compact>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item
            name={["caps", "interfaces"]}
            label="支持的接口"
            style={{ flex: 1 }}
            rules={[{ type: "array", min: 1, message: "至少勾一个" }]}
          >
            <Checkbox.Group options={(["chat", "embedding", "rerank"] as const).map((i) => ({ value: i, label: INTERFACE_LABEL[i] }))} />
          </Form.Item>
          <Form.Item
            name="visibility"
            label="谁能用"
            style={{ flex: 1 }}
            extra={
              !isNew && visibility !== m.visibility
                ? visibility === "public"
                  ? "改成公有后所有人都能用，已有的授权保留但不再起作用。"
                  : "改成私有后，没被授权的人的 Key 里它会失效；客户端 Key 不受影响。"
                : undefined
            }
          >
            <Radio.Group>
              <Radio value="private">私有（授权后才能用）</Radio>
              <Radio value="public">公有（所有人）</Radio>
            </Radio.Group>
          </Form.Item>
        </Space.Compact>
        <Form.Item name="description" label="描述">
          <Input.TextArea rows={2} maxLength={2000} placeholder="用途、特点，给使用的人看" />
        </Form.Item>

        <div className={styles.secTitle}>线路</div>
        <p className={styles.muted} style={{ marginTop: -4, marginBottom: 8 }}>
          优先级数字小的先用，出错（限流、过载、欠费）自动换下一条；同一优先级按权重分流。
        </p>
        <Form.List
          name="routes"
          rules={[
            {
              validator: (_, routes: RouteValues[]) =>
                routes?.length ? Promise.resolve() : Promise.reject(new Error("至少要有一条线路")),
            },
          ]}
        >
          {(fields, { add, remove }, { errors }) => (
            <>
              {fields.map((field) => (
                <div key={field.key} style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 4 }}>
                  <Form.Item
                    name={[field.name, "account_id"]}
                    rules={[{ required: true, message: "选账号" }]}
                    style={{ flex: "1 1 0", minWidth: 0, marginBottom: 8 }}
                  >
                    <Select
                      placeholder="账号"
                      loading={accountsQ.isPending}
                      options={accounts.map((a) => ({
                        value: a.id,
                        label: `${a.name}（${a.provider_name}）${a.enabled ? "" : " · 已停用"}`,
                      }))}
                    />
                  </Form.Item>
                  <Form.Item name={[field.name, "upstream_model"]} style={{ flex: "1 1 0", minWidth: 0, marginBottom: 8 }}>
                    <Input placeholder="上游模型（空 = 同模型名）" />
                  </Form.Item>
                  <Form.Item name={[field.name, "priority"]} style={{ width: 90, marginBottom: 8 }}>
                    <InputNumber min={0} max={100} prefix={<span className={styles.muted}>优先</span>} style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "weight"]} style={{ width: 100, marginBottom: 8 }}>
                    <InputNumber min={1} max={1000} prefix={<span className={styles.muted}>权重</span>} style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "param_style"]} style={{ width: 130, marginBottom: 8 }}>
                    <Select
                      allowClear
                      placeholder="参数写法"
                      title="通用参数写成这家厂商的哪个字段；不选 = 供应商的默认写法"
                      loading={catalogQ.isPending}
                      options={(catalogQ.data?.styles ?? []).map((st) => ({ value: st.code, label: st.name }))}
                    />
                  </Form.Item>
                  <Button type="text" danger disabled={fields.length <= 1} icon={<Icon name="x" size={14} />} onClick={() => remove(field.name)} />
                </div>
              ))}
              <Button size="small" icon={<Icon name="plus" size={14} />} onClick={() => add({ priority: 2, weight: 1 })}>
                加一条线路
              </Button>
              <Form.ErrorList errors={errors} />
            </>
          )}
        </Form.List>

        {chat && (
          <>
            <div className={styles.secTitle}>参数</div>
            <p className={styles.muted} style={{ marginTop: -4, marginBottom: 8 }}>
              登记了什么，调用方就能传什么；没登记的网关去掉。照供应商文档登记（比如有的模型不收温度、思考关不掉）。
            </p>
            <Form.Item name={["caps", "params"]} style={{ marginBottom: 12 }}>
              <ParamSpecsEditor generic={catalogQ.data?.generic ?? []} accountOptions={routeAccounts} />
            </Form.Item>
            <Space.Compact block style={{ gap: 12 }}>
              <Form.Item
                name={["caps", "history_thinking"]}
                label="历史里的思考块"
                style={{ flex: 1 }}
                extra="同一个上游模型产生的思考块：有的上游要原样带回，有的不收"
              >
                <Radio.Group size="small">
                  <Radio.Button value="keep">带回</Radio.Button>
                  <Radio.Button value="strip">去掉</Radio.Button>
                </Radio.Group>
              </Form.Item>
              <Form.Item name={["caps", "off_max_effort"]} label="关闭思考时力度最高" style={{ flex: 1 }}>
                <Select allowClear placeholder="不限" options={EFFORTS.map((e) => ({ value: e, label: e }))} />
              </Form.Item>
            </Space.Compact>
          </>
        )}

        <div className={styles.secTitle}>能力与价格</div>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name={["caps", "context_window"]} label="上下文窗口（token）" style={{ flex: 1 }}>
            <InputNumber min={1} style={{ width: "100%" }} placeholder="如 131072" />
          </Form.Item>
          <Form.Item name={["caps", "max_output"]} label="最大输出（token）" style={{ flex: 1 }}>
            <InputNumber min={1} style={{ width: "100%" }} placeholder="如 8192" />
          </Form.Item>
        </Space.Compact>
        {chat && (
          <Space size={24} wrap style={{ marginBottom: 12 }}>
            <Form.Item name={["caps", "vision"]} valuePropName="checked" noStyle>
              <Checkbox>能看图</Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "tools"]} valuePropName="checked" noStyle>
              <Checkbox>工具调用</Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "thinking"]} label="思考" style={{ marginBottom: 0 }}>
              <Radio.Group size="small">
                <Radio.Button value="none">不支持</Radio.Button>
                <Radio.Button value="optional">可开可关</Radio.Button>
                <Radio.Button value="always_on">一直开着</Radio.Button>
              </Radio.Group>
            </Form.Item>
          </Space>
        )}
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name={["price", "input"]} label="输入（元 / 百万 token）" style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} placeholder="不填 = 不计费" />
          </Form.Item>
          <Form.Item name={["price", "cache_hit"]} label="缓存命中" style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} placeholder="不填 = 0" />
          </Form.Item>
          <Form.Item name={["price", "output"]} label="输出" style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} />
          </Form.Item>
        </Space.Compact>
      </Form>

      {isNew && visibility === "private" && (
        <>
          <div className={styles.secTitle}>授权（添加后也可以改）</div>
          <div style={{ marginBottom: 8 }}>
            {grants.length ? (
              grants.map((g) => (
                <Tag key={`${g.subject_type}:${g.subject_id}`} closable onClose={() => setGrants((gs) => gs.filter((x) => x !== g))}>
                  {g.label}
                </Tag>
              ))
            ) : (
              <span className={styles.muted}>还没有授权：除管理员外没人能用这个模型</span>
            )}
          </div>
          <GrantPicker
            onAdd={(g) =>
              setGrants((gs) => [...gs.filter((x) => !(x.subject_type === g.subject_type && x.subject_id === g.subject_id)), g])
            }
          />
        </>
      )}
    </Modal>
  );
}

export function GrantsModal({ model: m, onClose }: { model: MgModel; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { add, revoke } = useMgGrantActions(m.id);
  const grants = (m.grants ?? []).filter((g) => g.permission === "READ");

  return (
    <Modal open width={640} title={`授权 · ${m.display_name}`} footer={null} onCancel={onClose}>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="授权给人或部门后，他们才能在自己的 Key 里选这个模型；收回后随之失效。"
      />
      <DataTable
        inset
        rowKey="id"
        dataSource={grants}
        empty="还没有授权：除管理员外没人能用这个模型"
        columns={[
          { title: "授权对象", render: (_, g) => grantLabel(g) },
          { title: "类型", width: 80, render: (_, g) => (g.subject_type === "dept" ? "部门" : "用户") },
          {
            title: "",
            width: 70,
            render: (_, g) => (
              <Button
                size="small"
                type="link"
                danger
                loading={revoke.isPending && revoke.variables === g.id}
                onClick={() =>
                  revoke.mutate(g.id, {
                    onSuccess: () => message.success("已收回"),
                    onError: (e) => message.error(errorText(e)),
                  })
                }
              >
                收回
              </Button>
            ),
          },
        ]}
      />
      <div style={{ marginTop: 12 }}>
        <GrantPicker
          loading={add.isPending}
          onAdd={({ label: _, ...g }) =>
            add.mutate([g], {
              onSuccess: () => message.success("已授权"),
              onError: (e) => message.error(errorText(e)),
            })
          }
        />
      </div>
    </Modal>
  );
}

// ═══════════════════════════════════════════════ 选人、选部门

interface DeptNode {
  title: string;
  value: string;
  children: DeptNode[];
}

function deptTree(rows: DirDept[]): DeptNode[] {
  const byParent = new Map<string | null, DirDept[]>();
  for (const d of rows) byParent.set(d.parent_id, [...(byParent.get(d.parent_id) ?? []), d]);
  const build = (parent: string | null): DeptNode[] =>
    (byParent.get(parent) ?? []).map((d) => ({ title: d.name, value: d.id, children: build(d.id) }));
  return build(null);
}

function GrantPicker({ onAdd, loading }: { onAdd: (g: DraftGrant) => void; loading?: boolean }) {
  const [kind, setKind] = useState<"dept" | "user">("dept");
  const [q, setQ] = useState("");
  const [target, setTarget] = useState<string>();
  const [includeSub, setIncludeSub] = useState(true);
  const users = useQuery({
    queryKey: ["directory", "users", q],
    queryFn: () => directory.users(q),
    staleTime: 30_000,
    enabled: kind === "user",
  });
  const depts = useQuery({ queryKey: ["directory", "depts"], queryFn: directory.depts, staleTime: 60_000 });
  const tree = useMemo(() => deptTree(depts.data ?? []), [depts.data]);
  // 授权只给人：数字员工用的是客户端 Key
  const people = (users.data ?? []).filter((u) => u.user_type !== "digital");

  const add = () => {
    if (!target) return;
    if (kind === "dept") {
      const name = depts.data?.find((d) => d.id === target)?.name ?? target;
      onAdd({ subject_type: "dept", subject_id: target, include_sub: includeSub, label: `${name}${includeSub ? "（含下级）" : ""}` });
    } else {
      const u = people.find((x) => x.id === target);
      onAdd({ subject_type: "user", subject_id: target, include_sub: false, label: u?.name ?? target });
    }
    setTarget(undefined);
  };

  return (
    <Space wrap>
      <Radio.Group
        size="small"
        value={kind}
        onChange={(e) => {
          setKind(e.target.value);
          setTarget(undefined);
        }}
      >
        <Radio.Button value="dept">部门</Radio.Button>
        <Radio.Button value="user">用户</Radio.Button>
      </Radio.Group>
      {kind === "dept" ? (
        <>
          <TreeSelect
            style={{ width: 240 }}
            treeData={tree}
            value={target}
            onChange={setTarget}
            placeholder="选择部门"
            treeDefaultExpandAll
            showSearch
            treeNodeFilterProp="title"
          />
          <Checkbox checked={includeSub} onChange={(e) => setIncludeSub(e.target.checked)}>
            含下级部门
          </Checkbox>
        </>
      ) : (
        <Select
          style={{ width: 240 }}
          showSearch
          filterOption={false}
          onSearch={setQ}
          value={target}
          onChange={setTarget}
          placeholder="输入名字或账号搜索"
          options={people.map((u) => ({ value: u.id, label: `${u.name}（${u.account}）` }))}
        />
      )}
      <Button size="small" type="primary" disabled={!target} loading={loading} onClick={add}>
        添加
      </Button>
    </Space>
  );
}
