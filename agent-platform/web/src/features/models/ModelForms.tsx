"use client";

import { DataTable, errorText, Icon } from "@atlas/ui";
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
  Tooltip,
  TreeSelect,
} from "antd";
import { effortOptions, INTERFACE_LABEL, ParamSpecsEditor, THINKING_OPTIONS } from "@atlas/model-params-ui";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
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
  inline_notes: false,
  inline_tools: false,
};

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
        message.success(isNew ? t("model.added", { name: v.name.trim() }) : t("common.saved"));
        onClose();
      },
      onError: (e) => message.error(errorText(e)),
    });
  };

  return (
    <Modal
      open
      width={760}
      title={isNew ? t("model.add") : t("model.editTitle", { name: m.name })}
      okText={isNew ? t("common.add") : t("common.save")}
      okButtonProps={{ loading: save.isPending }}
      onCancel={onClose}
      onOk={submit}
      destroyOnHidden
    >
      {!accountsQ.isPending && !accounts.length && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("model.noAccounts")} />
      )}
      <Form
        form={form}
        layout="vertical"
        initialValues={initial}
        requiredMark
      >
        <div className={styles.secTitle}>{t("common.basicInfo")}</div>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item
            name="name"
            label={t("model.name")}
            style={{ flex: 1 }}
            extra={isNew ? t("model.nameHint") : undefined}
            rules={[
              { required: true, whitespace: true, message: t("model.nameRequired") },
              { pattern: NAME_RE, message: t("model.nameRule") },
              {
                validator: (_, value: string) =>
                  isNew && models.some((x) => x.name === value?.trim())
                    ? Promise.reject(new Error(t("model.nameTaken")))
                    : Promise.resolve(),
              },
            ]}
          >
            <Input disabled={!isNew} placeholder={t("model.nameExample")} />
          </Form.Item>
          <Form.Item name="display_name" label={t("common.displayName")} style={{ flex: 1 }}>
            <Input placeholder={t("model.displayNameHint")} maxLength={100} />
          </Form.Item>
        </Space.Compact>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item
            name={["caps", "interfaces"]}
            label={t("model.interfaces")}
            style={{ flex: 1 }}
            rules={[{ type: "array", min: 1, message: t("model.interfacesRequired") }]}
          >
            <Checkbox.Group options={(["chat", "embedding", "rerank"] as const).map((i) => ({ value: i, label: INTERFACE_LABEL[i] }))} />
          </Form.Item>
          <Form.Item
            name="visibility"
            label={t("mcp.whoCanUse")}
            style={{ flex: 1 }}
            extra={
              !isNew && visibility !== m.visibility
                ? visibility === "public"
                  ? t("model.toPublicNote")
                  : t("model.toPrivateNote")
                : undefined
            }
          >
            <Radio.Group>
              <Radio value="private">{t("model.privateOption")}</Radio>
              <Radio value="public">{t("model.publicOption")}</Radio>
            </Radio.Group>
          </Form.Item>
        </Space.Compact>
        <Form.Item name="description" label={t("common.description")}>
          <Input.TextArea rows={2} maxLength={2000} placeholder={t("model.descriptionHint")} />
        </Form.Item>

        <div className={styles.secTitle}>{t("account.routes")}</div>
        <p className={styles.muted} style={{ marginTop: -4, marginBottom: 8 }}>
          {t("model.routesHint")}
        </p>
        <Form.List
          name="routes"
          rules={[
            {
              validator: (_, routes: RouteValues[]) =>
                routes?.length ? Promise.resolve() : Promise.reject(new Error(t("model.needRoute"))),
            },
          ]}
        >
          {(fields, { add, remove }, { errors }) => (
            <>
              {fields.map((field) => (
                <div key={field.key} style={{ display: "flex", alignItems: "flex-start", gap: 8, marginBottom: 4 }}>
                  <Form.Item
                    name={[field.name, "account_id"]}
                    rules={[{ required: true, message: t("model.chooseAccount") }]}
                    style={{ flex: "1 1 0", minWidth: 0, marginBottom: 8 }}
                  >
                    <Select
                      placeholder={t("common.account")}
                      loading={accountsQ.isPending}
                      options={accounts.map((a) => ({
                        value: a.id,
                        label: t("model.accountOption", { name: a.name, vendor: a.provider_name, note: a.enabled ? "" : t("model.disabledMark") }),
                      }))}
                    />
                  </Form.Item>
                  <Form.Item name={[field.name, "upstream_model"]} style={{ flex: "1 1 0", minWidth: 0, marginBottom: 8 }}>
                    <Input placeholder={t("model.upstreamModelHint")} />
                  </Form.Item>
                  <Form.Item name={[field.name, "priority"]} style={{ width: 90, marginBottom: 8 }}>
                    <InputNumber min={0} max={100} prefix={<span className={styles.muted}>{t("model.prioritize")}</span>} style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "weight"]} style={{ width: 100, marginBottom: 8 }}>
                    <InputNumber min={1} max={1000} prefix={<span className={styles.muted}>{t("model.weight")}</span>} style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name={[field.name, "param_style"]} style={{ width: 130, marginBottom: 8 }}>
                    <Select
                      allowClear
                      placeholder={t("model.paramMapping")}
                      title={t("model.paramMappingHint")}
                      loading={catalogQ.isPending}
                      options={(catalogQ.data?.styles ?? []).map((st) => ({ value: st.code, label: st.name }))}
                    />
                  </Form.Item>
                  <Button type="text" danger disabled={fields.length <= 1} icon={<Icon name="x" size={14} />} onClick={() => remove(field.name)} />
                </div>
              ))}
              <Button size="small" icon={<Icon name="plus" size={14} />} onClick={() => add({ priority: 2, weight: 1 })}>
                {t("model.addRoute")}
              </Button>
              <Form.ErrorList errors={errors} />
            </>
          )}
        </Form.List>

        {chat && (
          <>
            <div className={styles.secTitle}>{t("common.parameters")}</div>
            <p className={styles.muted} style={{ marginTop: -4, marginBottom: 8 }}>
              {t("model.paramsHint")}
            </p>
            <Form.Item name={["caps", "params"]} style={{ marginBottom: 12 }}>
              <ParamSpecsEditor generic={catalogQ.data?.generic ?? []} accountOptions={routeAccounts} />
            </Form.Item>
            <Space.Compact block style={{ gap: 12 }}>
              <Form.Item
                name={["caps", "history_thinking"]}
                label={t("model.pastThinking")}
                style={{ flex: 1 }}
                extra={t("model.pastThinkingHint")}
              >
                <Radio.Group size="small">
                  <Radio.Button value="keep">{t("model.sendBack")}</Radio.Button>
                  <Radio.Button value="strip">{t("model.strip")}</Radio.Button>
                </Radio.Group>
              </Form.Item>
              <Form.Item name={["caps", "off_max_effort"]} label={t("model.effortWhenOff")} style={{ flex: 1 }}>
                <Select allowClear placeholder={t("common.unlimited")} options={effortOptions(catalogQ.data?.generic)} />
              </Form.Item>
            </Space.Compact>
          </>
        )}

        <div className={styles.secTitle}>{t("model.capsAndPrice")}</div>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name={["caps", "context_window"]} label={t("model.contextWindow")} style={{ flex: 1 }}>
            <InputNumber min={1} style={{ width: "100%" }} placeholder={t("model.contextExample")} />
          </Form.Item>
          <Form.Item name={["caps", "max_output"]} label={t("model.maxOutput")} style={{ flex: 1 }}>
            <InputNumber min={1} style={{ width: "100%" }} placeholder={t("model.maxOutputExample")} />
          </Form.Item>
        </Space.Compact>
        {chat && (
          <Space size={24} wrap style={{ marginBottom: 12 }}>
            <Form.Item name={["caps", "vision"]} valuePropName="checked" noStyle>
              <Checkbox>{t("model.canSeeImages")}</Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "tools"]} valuePropName="checked" noStyle>
              <Checkbox>{t("model.toolCalling")}</Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "inline_notes"]} valuePropName="checked" noStyle>
              <Checkbox>
                <Tooltip title={t("model.inlineNotesHint")}>{t("model.inlineNotes")}</Tooltip>
              </Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "inline_tools"]} valuePropName="checked" noStyle>
              <Checkbox>
                <Tooltip title={t("model.inlineToolsHint")}>{t("model.inlineTools")}</Tooltip>
              </Checkbox>
            </Form.Item>
            <Form.Item name={["caps", "thinking"]} label={t("model.thinking")} style={{ marginBottom: 0 }}>
              <Radio.Group size="small" optionType="button" options={THINKING_OPTIONS} />
            </Form.Item>
          </Space>
        )}
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name={["price", "input"]} label={t("model.inputPrice")} style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} placeholder={t("model.blankFree")} />
          </Form.Item>
          <Form.Item name={["price", "cache_hit"]} label={t("model.cacheHit")} style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} placeholder={t("model.blankZero")} />
          </Form.Item>
          <Form.Item name={["price", "output"]} label={t("model.output")} style={{ flex: 1 }}>
            <InputNumber min={0} step={0.1} style={{ width: "100%" }} />
          </Form.Item>
        </Space.Compact>
      </Form>

      {isNew && visibility === "private" && (
        <>
          <div className={styles.secTitle}>{t("model.accessSection")}</div>
          <div style={{ marginBottom: 8 }}>
            {grants.length ? (
              grants.map((g) => (
                <Tag key={`${g.subject_type}:${g.subject_id}`} closable onClose={() => setGrants((gs) => gs.filter((x) => x !== g))}>
                  {g.label}
                </Tag>
              ))
            ) : (
              <span className={styles.muted}>{t("model.noAccessNote")}</span>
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
    <Modal open width={640} title={t("model.accessTitle", { name: m.display_name })} footer={null} onCancel={onClose}>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={t("model.accessHint")}
      />
      <DataTable
        inset
        rowKey="id"
        dataSource={grants}
        empty={t("model.noAccessNote")}
        columns={[
          { title: t("model.accessSubject"), render: (_, g) => grantLabel(g) },
          { title: t("common.type"), width: 80, render: (_, g) => (g.subject_type === "dept" ? t("common.department") : t("common.user")) },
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
                    onSuccess: () => message.success(t("model.withdrawn")),
                    onError: (e) => message.error(errorText(e)),
                  })
                }
              >
                {t("grant.revoke")}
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
              onSuccess: () => message.success(t("grant.authorized")),
              onError: (e) => message.error(errorText(e)),
            })
          }
        />
      </div>
    </Modal>
  );
}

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
  const people = (users.data ?? []).filter((u) => u.user_type !== "digital");

  const add = () => {
    if (!target) return;
    if (kind === "dept") {
      const name = depts.data?.find((d) => d.id === target)?.name ?? target;
      onAdd({ subject_type: "dept", subject_id: target, include_sub: includeSub, label: `${name}${includeSub ? t("model.includesSub") : ""}` });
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
        <Radio.Button value="dept">{t("common.department")}</Radio.Button>
        <Radio.Button value="user">{t("common.user")}</Radio.Button>
      </Radio.Group>
      {kind === "dept" ? (
        <>
          <TreeSelect
            style={{ width: 240 }}
            treeData={tree}
            value={target}
            onChange={setTarget}
            placeholder={t("share.chooseDepartment")}
            treeDefaultExpandAll
            showSearch
            treeNodeFilterProp="title"
          />
          <Checkbox checked={includeSub} onChange={(e) => setIncludeSub(e.target.checked)}>
            {t("model.includeSub")}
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
          placeholder={t("model.searchPerson")}
          options={people.map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) }))}
        />
      )}
      <Button size="small" type="primary" disabled={!target} loading={loading} onClick={add}>
        {t("common.add")}
      </Button>
    </Space>
  );
}
