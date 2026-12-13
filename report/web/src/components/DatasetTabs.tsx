"use client";

/**
 * 数据集详情的五个页签：字段、指标、数据预览、谁能看、使用情况。
 * 改动都带 version（乐观锁），接口返回改完的数据集，交给 onChange 放回缓存。
 */
import { useQuery } from "@tanstack/react-query";
import { App, Alert, Button, Empty, Input, Modal, Popconfirm, Radio, Select, Spin, Switch, Table } from "antd";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { TYPE_TEXT } from "@/lib/format";
import { useUsage } from "@/lib/hooks";
import type { Dataset, DatasetField, DatasetMetric, FieldKind, Impact, Failure } from "@/lib/types";

import { FailureView, FieldType, errorText } from "./common";
import { Icon } from "./Icon";
import { MetricEditor } from "./MetricEditor";

type OnChange = (d: Dataset) => void;

const KIND_TEXT: Record<FieldKind, string> = { time: "时间", dimension: "维度", number: "数值" };

// ── 字段

interface FieldDraft {
  fields: DatasetField[];
  time_field: string | null;
  time_grain: "day" | "month" | null;
}

const draftOf = (ds: Dataset): FieldDraft => ({ fields: ds.fields, time_field: ds.time_field, time_grain: ds.time_grain });

export function FieldsTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message } = App.useApp();
  const [draft, setDraft] = useState<FieldDraft>(() => draftOf(ds));
  const [saving, setSaving] = useState(false);
  const [dropping, setDropping] = useState<string | null>(null);
  useEffect(() => setDraft(draftOf(ds)), [ds]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftOf(ds));
  const comments = useMemo(() => Object.fromEntries(ds.schema.snapshot.map((c) => [c.name, c.comment])), [ds.schema.snapshot]);
  const editable = manager;

  const setField = (code: string, patch: Partial<DatasetField>) =>
    setDraft((d) => {
      const fields = d.fields.map((f) => (f.code === code ? { ...f, ...patch } : f));
      // 时间字段改成别的类型，就不再是看板的时间筛选字段
      const tf = d.time_field && fields.find((f) => f.code === d.time_field)?.kind !== "time" ? null : d.time_field;
      return { ...d, fields, time_field: tf, time_grain: tf ? d.time_grain : null };
    });

  const save = async () => {
    setSaving(true);
    try {
      const out = await api.put<Dataset>(`/datasets/${ds.dataset_uuid}`, {
        name: ds.name,
        description: ds.description,
        time_field: draft.time_field,
        time_grain: draft.time_grain,
        fields: draft.fields
          .filter((f) => !f.missing)
          .map((f) => ({ code: f.code, label: f.label, kind: f.kind, hidden: f.hidden, order_by: f.order_by })),
        version: ds.version,
      });
      onChange(out);
      message.success("字段已保存");
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const column = async (col: string, act: "accept" | "ignore") => {
    try {
      onChange(await api.post<Dataset>(`/datasets/${ds.dataset_uuid}/columns/${encodeURIComponent(col)}/${act}`, { version: ds.version }));
      message.success(act === "accept" ? `已加入 ${col}` : `已忽略 ${col}：以后不再提示`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const others = (code: string) => draft.fields.filter((f) => f.code !== code && !f.missing).map((f) => ({ value: f.code, label: f.label }));

  return (
    <>
      <div className="rp-row rp-xs rp-muted" style={{ marginBottom: 10, gap: 14 }}>
        <span className="rp-row" style={{ gap: 4 }}>
          <FieldType kind="time" /> 时间：看板时间筛选、趋势横轴
        </span>
        <span className="rp-row" style={{ gap: 4 }}>
          <FieldType kind="dimension" /> 维度：分组、筛选
        </span>
        <span className="rp-row" style={{ gap: 4 }}>
          <FieldType kind="number" /> 数值：只能经指标聚合
        </span>
        <span className="rp-grow" />
        <span>显示名默认取表的字段注释</span>
      </div>
      <Table<DatasetField>
        size="middle"
        rowKey="code"
        pagination={false}
        dataSource={draft.fields}
        rowClassName={(f) => (f.missing ? "rp-row-bad" : "")}
        columns={[
          { title: "字段", dataIndex: "code", width: 150, render: (v: string) => <span className="rp-mono rp-sm">{v}</span> },
          {
            title: "显示名",
            width: 170,
            render: (_, f) =>
              editable && !f.missing ? (
                <Input size="small" value={f.label} maxLength={100} onChange={(e) => setField(f.code, { label: e.target.value })} />
              ) : (
                f.label
              ),
          },
          {
            title: "类型",
            width: 130,
            render: (_, f) =>
              f.missing ? (
                <span className="rp-pill" data-tone="bad">找不到了</span>
              ) : editable ? (
                <Select
                  size="small"
                  style={{ width: 100 }}
                  value={f.kind}
                  onChange={(k) => setField(f.code, { kind: k })}
                  options={(["time", "dimension", "number"] as FieldKind[]).map((k) => ({ value: k, label: KIND_TEXT[k] }))}
                />
              ) : (
                <span className="rp-row" style={{ gap: 4 }}>
                  <FieldType kind={f.kind} /> {KIND_TEXT[f.kind]}
                </span>
              ),
          },
          { title: "库里的类型", width: 110, render: (_, f) => <span className="rp-mono rp-xs">{f.missing ? "—" : f.db_type}</span> },
          {
            title: "字段注释",
            render: (_, f) => <span className="rp-xs rp-muted">{f.missing ? "库里已经没有了" : comments[f.code] || ""}</span>,
          },
          {
            title: "排序依据",
            width: 140,
            render: (_, f) =>
              f.kind === "dimension" && !f.missing ? (
                editable ? (
                  <Select
                    size="small"
                    allowClear
                    placeholder="按值"
                    style={{ width: 120 }}
                    value={f.order_by ?? undefined}
                    onChange={(v) => setField(f.code, { order_by: v ?? null })}
                    options={others(f.code)}
                  />
                ) : (
                  <span className="rp-xs">{f.order_by ? draft.fields.find((x) => x.code === f.order_by)?.label : ""}</span>
                )
              ) : null,
          },
          {
            title: "",
            width: 250,
            render: (_, f) => {
              if (f.missing)
                return editable ? (
                  <Button size="small" danger onClick={() => setDropping(f.code)}>
                    删掉字段…
                  </Button>
                ) : null;
              if (f.kind === "time")
                return (
                  <span className="rp-row" style={{ gap: 6 }}>
                    <Radio
                      checked={draft.time_field === f.code}
                      disabled={!editable}
                      onChange={() => setDraft((d) => ({ ...d, time_field: f.code, time_grain: d.time_grain ?? "month" }))}
                    >
                      <span className="rp-xs">看板时间筛选用它</span>
                    </Radio>
                    {draft.time_field === f.code && (
                      <Select
                        size="small"
                        disabled={!editable}
                        value={draft.time_grain ?? "month"}
                        onChange={(g) => setDraft((d) => ({ ...d, time_grain: g }))}
                        options={[
                          { value: "month", label: "按月" },
                          { value: "day", label: "按日" },
                        ]}
                      />
                    )}
                  </span>
                );
              return (
                <span className="rp-row" style={{ gap: 6 }}>
                  <Switch size="small" disabled={!editable} checked={!f.hidden} onChange={(v) => setField(f.code, { hidden: !v })} />
                  <span className="rp-xs rp-muted">{f.hidden ? "隐藏" : "显示"}</span>
                </span>
              );
            },
          },
        ]}
      />
      {draft.time_field == null && draft.fields.some((f) => f.kind === "time") && (
        <Alert style={{ marginTop: 10 }} type="info" showIcon message="还没选看板时间筛选用哪个时间字段：看板的时间筛选对这个数据集不起作用。" />
      )}
      {ds.schema.added.length > 0 && (
        <div className="rp-panel" style={{ marginTop: 14, padding: 12 }}>
          <div className="rp-sm" style={{ marginBottom: 8 }}>
            <b>库里新出现的列</b>
            <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>加入后按库里的类型和注释预填；忽略后不再提示</span>
          </div>
          {ds.schema.added.map((col) => {
            const c = ds.schema.snapshot.find((x) => x.name === col);
            return (
              <div key={col} className="rp-row" style={{ padding: "4px 0" }}>
                <span className="rp-mono rp-sm" style={{ width: 160 }}>{col}</span>
                <span className="rp-mono rp-xs rp-muted" style={{ width: 110 }}>{c?.db_type}</span>
                <span className="rp-xs rp-muted rp-grow">{c?.comment}</span>
                {manager && (
                  <>
                    <Button size="small" onClick={() => column(col, "accept")}>
                      加入数据集
                    </Button>
                    <Button size="small" type="text" onClick={() => column(col, "ignore")}>
                      忽略
                    </Button>
                  </>
                )}
              </div>
            );
          })}
        </div>
      )}
      {editable && dirty && (
        <div className="rp-savebar">
          <span className="rp-sm">字段有改动还没保存</span>
          <span className="rp-grow" />
          <Button onClick={() => setDraft(draftOf(ds))}>放弃</Button>
          <Button type="primary" loading={saving} onClick={save}>
            保存
          </Button>
        </div>
      )}
      <DropFieldModal ds={ds} code={dropping} onClose={() => setDropping(null)} onChange={onChange} />
    </>
  );
}

/** 删字段前列出影响面：连带删的指标、用到它们的图（图不自动改，显示「字段已变」由图的主人改） */
function DropFieldModal({ ds, code, onClose, onChange }: { ds: Dataset; code: string | null; onClose: () => void; onChange: OnChange }) {
  const { message } = App.useApp();
  const [busy, setBusy] = useState(false);
  const { data, isLoading } = useQuery({
    queryKey: ["impact", ds.dataset_uuid, code],
    queryFn: () => api.get<Impact>(`/datasets/${ds.dataset_uuid}/fields/${encodeURIComponent(code!)}/impact`),
    enabled: !!code,
  });
  const field = ds.fields.find((f) => f.code === code);
  const drop = async () => {
    setBusy(true);
    try {
      onChange(await api.delete<Dataset>(`/datasets/${ds.dataset_uuid}/fields/${encodeURIComponent(code!)}`, { version: ds.version }));
      message.success(`已删掉字段 ${field?.label ?? code}`);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={`删掉字段「${field?.label ?? code}」`}
      open={!!code}
      onCancel={onClose}
      onOk={drop}
      okText="删掉字段"
      okButtonProps={{ danger: true, loading: busy, disabled: isLoading }}
      destroyOnHidden
    >
      {isLoading || !data ? (
        <Spin />
      ) : (
        <>
          <p className="rp-sm">
            分析库里已经没有 <span className="rp-mono">{code}</span>。恢复不了就删掉它：
          </p>
          <p className="rp-sm">
            <b>连带删的指标（{data.metrics.length}）</b>：{data.metrics.length ? data.metrics.map((m) => m.name).join("、") : "没有"}
          </p>
          <div className="rp-sm">
            <b>受影响的图（{data.charts.length}）</b>
            {data.charts.length === 0 ? (
              "：没有"
            ) : (
              <ul style={{ margin: "6px 0", paddingLeft: 18 }}>
                {data.charts.map((c) => (
                  <li key={c.chart_uuid}>
                    {c.dashboard_name} · {c.title} <span className="rp-xs rp-muted">（{c.owner_name}，{c.status === "published" ? "已发布" : "草稿"}）</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {data.charts.length > 0 && (
            <Alert type="warning" showIcon message="图不会自动改：会一直显示「字段已变」，由图的主人改掉。" />
          )}
        </>
      )}
    </Modal>
  );
}

// ── 指标

export function MetricsTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message } = App.useApp();
  const [editing, setEditing] = useState<DatasetMetric | "new" | null>(null);
  const remove = async (m: DatasetMetric) => {
    try {
      onChange(await api.delete<Dataset>(`/datasets/${ds.dataset_uuid}/metrics/${m.metric_uuid}`, { version: ds.version }));
      message.success(`已删掉指标 ${m.name}`);
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <>
      <div className="rp-row" style={{ marginBottom: 10 }}>
        <span className="rp-xs rp-muted rp-grow">指标 = 名称 + 数据类型 + 表达式。改了口径，用到它的图下次取数就按新的算。</span>
        {manager && (
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
            新建指标
          </Button>
        )}
      </div>
      {ds.metrics.length === 0 ? (
        <div className="rp-panel" style={{ padding: 30 }}>
          <Empty description="还没有指标：图表的数值都来自指标" />
        </div>
      ) : (
        <Table<DatasetMetric>
          size="middle"
          rowKey="metric_uuid"
          pagination={false}
          dataSource={ds.metrics}
          columns={[
            {
              title: "指标",
              width: 180,
              render: (_, m) => (
                <span className="rp-row" style={{ gap: 6 }}>
                  <FieldType kind="metric" />
                  <b>{m.name}</b>
                </span>
              ),
            },
            { title: "数据类型", width: 90, render: (_, m) => <span className="rp-sm">{TYPE_TEXT[m.data_type]}</span> },
            {
              title: "表达式",
              render: (_, m) => (
                <>
                  <span className="rp-mono rp-sm">{m.display}</span>
                  {m.error && (
                    <div className="rp-xs rp-warn-text">
                      <Icon name="warn" size={12} /> 算不出来：{m.error}
                    </div>
                  )}
                  {m.warnings.map((w) => (
                    <div key={w} className="rp-xs rp-muted">
                      <span className="rp-pill" data-tone="warn" style={{ fontSize: 11 }}>
                        提醒
                      </span>{" "}
                      {w}
                    </div>
                  ))}
                </>
              ),
            },
            { title: "说明", render: (_, m) => <span className="rp-xs rp-muted">{m.description}</span> },
            {
              title: "",
              width: 120,
              render: (_, m) =>
                manager ? (
                  <span className="rp-row" style={{ gap: 0 }}>
                    <Button size="small" type="link" onClick={() => setEditing(m)}>
                      改
                    </Button>
                    <Popconfirm
                      title={`删掉指标「${m.name}」？`}
                      description="用到它的图会显示「用到的指标已删除」，由图的主人改。"
                      okText="删掉"
                      okButtonProps={{ danger: true }}
                      onConfirm={() => remove(m)}
                    >
                      <Button size="small" type="link" danger>
                        删
                      </Button>
                    </Popconfirm>
                  </span>
                ) : null,
            },
          ]}
        />
      )}
      {manager && editing !== null && (
        <MetricEditor
          open
          ds={ds}
          metric={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={onChange}
        />
      )}
    </>
  );
}

// ── 数据预览

interface Preview {
  ok: boolean;
  columns?: { key: string; label: string }[];
  rows?: (string | number | null)[][];
  failure?: Failure;
}

export function PreviewTab({ ds }: { ds: Dataset }) {
  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["ds-preview", ds.dataset_uuid, ds.version],
    queryFn: () => api.post<Preview>("/query/preview", { dataset: ds.dataset_uuid }),
    enabled: ds.readable,
    retry: false,
  });
  if (!ds.readable)
    return (
      <div className="rp-panel" style={{ padding: 30 }}>
        <FailureView
          failure={{
            code: "NO_PERMISSION",
            message: `「${ds.name}」是私有数据集，你还没有查看权限，请在用户中心申请`,
            details: {},
          }}
        />
      </div>
    );
  if (isLoading) return <Spin />;
  if (data && !data.ok && data.failure)
    return (
      <div className="rp-panel" style={{ padding: 30 }}>
        <FailureView failure={data.failure} />
      </div>
    );
  const cols = data?.columns ?? [];
  return (
    <>
      <div className="rp-row" style={{ marginBottom: 10 }}>
        <span className="rp-xs rp-muted rp-grow">前 50 行明细（不聚合）{ds.time_field ? "，按时间倒序" : ""}；隐藏的字段也列出来。</span>
        <Button size="small" icon={<Icon name="refresh" size={13} />} loading={isFetching} onClick={() => refetch()}>
          刷新
        </Button>
      </div>
      <Table
        size="small"
        bordered
        pagination={false}
        scroll={{ x: "max-content", y: 520 }}
        rowKey="__row"
        dataSource={(data?.rows ?? []).map((r, n) => ({ __row: n, ...Object.fromEntries(cols.map((c, i) => [c.key, r[i]])) }))}
        columns={cols.map((c) => ({
          title: (
            <span>
              {c.label}
              <div className="rp-xs rp-muted rp-mono" style={{ fontWeight: 400 }}>{c.key}</div>
            </span>
          ),
          dataIndex: c.key,
          render: (v: unknown) => (v == null ? <span className="rp-muted">—</span> : String(v)),
        }))}
      />
    </>
  );
}

// ── 谁能看

export function AccessTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message, modal } = App.useApp();
  const switchTo = (v: "public" | "private") =>
    modal.confirm({
      title: v === "public" ? "改成公开？" : "改成私有？",
      content:
        v === "public"
          ? "企业里所有人都能看这个数据集的数据；用户中心里的登记和授权会一起删掉。"
          : "只有在用户中心被授权的人能看数据：会在用户中心登记成「报表数据集」，你是所有者。已发布看板上用到它的图，对没授权的人显示「没有查看权限」。",
      okText: v === "public" ? "改成公开" : "改成私有",
      onOk: async () => {
        try {
          onChange(await api.put<Dataset>(`/datasets/${ds.dataset_uuid}/visibility`, { visibility: v, version: ds.version }));
          message.success(v === "public" ? "已改成公开" : "已改成私有：去用户中心授权给要看的人");
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  return (
    <div style={{ maxWidth: 760 }}>
      <Radio.Group
        value={ds.visibility}
        disabled={!manager}
        onChange={(e) => switchTo(e.target.value)}
        style={{ display: "flex", flexDirection: "column", gap: 12 }}
      >
        <Radio value="public">
          <b>公开</b>
          <div className="rp-xs rp-muted">企业里所有人都能看数据</div>
        </Radio>
        <Radio value="private">
          <b>私有</b>
          <div className="rp-xs rp-muted">在用户中心授权给谁，谁能看数据；报表管理员也一样要授权</div>
        </Radio>
      </Radio.Group>
      <div className="rp-panel" style={{ padding: 14, marginTop: 18 }}>
        <dl className="rp-kv">
          <dt>我能不能看</dt>
          <dd>
            {ds.readable ? (
              <span className="rp-ok">能看数据</span>
            ) : (
              <span className="rp-warn-text">
                <Icon name="lock" size={12} /> 看不了数据：找{ds.owner_name ?? "数据集负责人"}或企业管理员在用户中心授权
              </span>
            )}
          </dd>
          {ds.visibility === "private" && (
            <>
              <dt>在哪授权</dt>
              <dd>用户中心 → 数据权限 → 数据类型「报表数据集」→「{ds.name}」</dd>
            </>
          )}
          <dt>谁能改</dt>
          <dd>报表管理员（用户中心角色）建、改数据集；看数据按上面的规则，和能不能改无关</dd>
        </dl>
      </div>
    </div>
  );
}

// ── 使用情况

export function UsageTab({ ds }: { ds: Dataset }) {
  const { data = [], isLoading } = useUsage(ds.dataset_uuid);
  if (isLoading) return <Spin />;
  if (!data.length)
    return (
      <div className="rp-panel" style={{ padding: 30 }}>
        <Empty description="还没有图用到这个数据集" />
      </div>
    );
  return (
    <Table
      size="middle"
      rowKey="chart_uuid"
      pagination={false}
      dataSource={data}
      columns={[
        { title: "图", dataIndex: "title" },
        {
          title: "看板",
          render: (_, u) =>
            u.dashboard_uuid ? <Link href={`/dashboards/${u.dashboard_uuid}`}>{u.dashboard_name}</Link> : <span className="rp-muted">{u.dashboard_name}</span>,
        },
        { title: "主人", dataIndex: "owner_name", width: 120 },
        {
          title: "状态",
          width: 90,
          render: (_, u) => (
            <span className="rp-pill" data-tone={u.status === "published" ? "ok" : undefined}>
              {u.status === "published" ? "已发布" : "草稿"}
            </span>
          ),
        },
      ]}
    />
  );
}
