"use client";

/**
 * 数据集详情：头部（名称、谁能看、字段已变、来源）、表结构变了的提示，下面五个页签。
 * 报表管理员打开时和分析库核对一次表结构（第二个核对时机；连不上时结果不变）。
 */
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Dropdown, Empty, Input, Modal, Result, Select, Spin, Tabs } from "antd";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorBox, errorText } from "@/components/common";
import { AccessTab, FieldsTab, MetricsTab, PreviewTab, UsageTab } from "@/components/DatasetTabs";
import { Icon } from "@/components/Icon";
import { api, ApiError } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboards, useDataset, useMe, useUsage } from "@/lib/hooks";
import type { Dataset } from "@/lib/types";

export default function DatasetPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const { data: ds, error, isLoading } = useDataset(id);
  const { data: usage = [] } = useUsage(id);
  const qc = useQueryClient();
  const router = useRouter();
  const { message, modal } = App.useApp();
  const [tab, setTab] = useState("fields");
  const [using, setUsing] = useState(false);
  const [editing, setEditing] = useState(false);
  const checked = useRef<string | null>(null);
  const manager = !!me?.manager;

  const apply = (d: Dataset) => {
    qc.setQueryData(["dataset", id], d);
    void qc.invalidateQueries({ queryKey: ["datasets"] });
  };

  useEffect(() => {
    if (!manager || !ds || checked.current === id) return;
    checked.current = id;
    api
      .post<Dataset>(`/datasets/${id}/check`)
      .then(apply)
      .catch(() => undefined);
  }, [manager, ds, id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <Spin style={{ margin: 40 }} />;
  if (error instanceof ApiError && error.status === 404)
    return <Result status="404" title="数据集不存在" extra={<Link href="/datasets">返回数据集</Link>} />;
  if (!ds) return <ErrorBox error={error} />;

  const missing = ds.schema.missing;
  const added = ds.schema.added;
  const affected = ds.metrics.filter((m) => m.cols.some((c) => missing.includes(c)) || m.error);

  const remove = () =>
    modal.confirm({
      title: `删除「${ds.name}」？`,
      content: "删除后无法恢复，相关授权一并删除。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.delete(`/datasets/${id}`);
          await qc.invalidateQueries({ queryKey: ["datasets"] });
          message.success("已删掉");
          router.push("/datasets");
        } catch (e) {
          message.error(errorText(e));
          if (e instanceof ApiError && e.code === "DATASET_IN_USE") setTab("usage");
        }
      },
    });

  return (
    <div className="rp-page">
      <div className="rp-crumbs">
        <Link href="/datasets">数据集</Link>
        <Icon name="right" size={12} />
        <span>{ds.name}</span>
      </div>
      <div className="rp-page-head" style={{ alignItems: "flex-start" }}>
        <span className="rp-logo" style={{ width: 40, height: 40, background: "var(--primary-soft)", color: "var(--primary)" }}>
          <Icon name="table" size={20} />
        </span>
        <div className="rp-grow">
          <div className="rp-row">
            <h1 style={{ margin: 0 }}>{ds.name}</h1>
            <span className="rp-pill" data-tone={ds.visibility === "public" ? "ok" : undefined}>
              {ds.visibility === "public" ? "公开" : "私有"}
            </span>
            {ds.drifted && (
              <span className="rp-pill" data-tone="warn">
                <Icon name="warn" size={11} />
                字段已变
              </span>
            )}
            {!ds.readable && (
              <span className="rp-pill">
                <Icon name="lock" size={11} />
                无查看权限
              </span>
            )}
          </div>
          {ds.description && <div className="sub">{ds.description}</div>}
          <div className="rp-xs rp-muted rp-row" style={{ marginTop: 4, gap: 6 }}>
            <Icon name="db" size={12} />
            {manager ? <Link href={`/connections?conn=${ds.conn_uuid}`}>{ds.conn_name}</Link> : ds.conn_name}
            <span>/</span>
            <span className="rp-mono">{ds.table}</span>
            {ds.owner_name && <>· {ds.owner_name}</>}
            <span>· 更新于 {relTime(ds.updated_at)}</span>
          </div>
        </div>
        {ds.readable && (
          <Button icon={<Icon name="plus" size={14} />} onClick={() => setUsing(true)}>
            新建图表
          </Button>
        )}
        {manager && (
          <Dropdown
            trigger={["click"]}
            menu={{
              items: [
                { key: "edit", label: "编辑名称和描述", onClick: () => setEditing(true) },
                { key: "del", label: "删除", danger: true, onClick: remove },
              ],
            }}
          >
            <Button type="text" icon={<Icon name="more" size={16} />} aria-label="更多" />
          </Dropdown>
        )}
      </div>
      {(missing.length > 0 || (manager && added.length > 0)) && (
        <div className="rp-banner" role="alert">
          <Icon name="warn" size={16} style={{ marginTop: 2 }} />
          <div className="rp-grow">
            <b>表结构有变化</b>
            {missing.length > 0 && (
              <>
                ：{missing.map((c) => ds.fields.find((f) => f.code === c)?.label ?? c).join("、")} 已不存在
                {affected.length > 0 && <>，影响 {affected.length} 个指标</>}
              </>
            )}
            {added.length > 0 && <>{missing.length > 0 ? "；" : "："}新增 {added.join("、")}</>}
          </div>
          {manager && tab !== "fields" && (
            <Button size="small" onClick={() => setTab("fields")}>
              去处理
            </Button>
          )}
        </div>
      )}
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: "fields", label: "字段", children: <FieldsTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "metrics", label: `指标 · ${ds.metrics.length}`, children: <MetricsTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "preview", label: "数据预览", children: tab === "preview" ? <PreviewTab ds={ds} /> : null },
          { key: "access", label: "权限", children: <AccessTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "usage", label: `使用情况 · ${usage.length}`, children: <UsageTab ds={ds} /> },
        ]}
      />
      <UseItModal open={using} dataset={ds} onClose={() => setUsing(false)} />
      <EditInfoModal open={editing} ds={ds} onClose={() => setEditing(false)} onChange={apply} />
    </div>
  );
}

/** 用它出图：选一个自己能改的看板，去图表编辑器新建一张图，数据集预先选好 */
function UseItModal({ open, dataset, onClose }: { open: boolean; dataset: Dataset; onClose: () => void }) {
  const { data = [] } = useDashboards();
  const router = useRouter();
  const editable = data.filter((d) => d.editable);
  const [board, setBoard] = useState<string>();
  useEffect(() => {
    if (open) setBoard(editable.find((d) => d.mine)?.dashboard_uuid ?? editable[0]?.dashboard_uuid);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal
      title="新建图表"
      open={open}
      onCancel={onClose}
      okText="下一步"
      okButtonProps={{ disabled: !board }}
      onOk={() => router.push(`/editor/${board}/new?dataset=${dataset.dataset_uuid}`)}
      destroyOnHidden
    >
      {editable.length === 0 ? (
        <Empty description="没有可编辑的看板">
          <Link href="/dashboards">去新建看板</Link>
        </Empty>
      ) : (
        <>
          <div className="rp-sm" style={{ marginBottom: 8 }}>添加到看板</div>
          <Select
            style={{ width: "100%" }}
            value={board}
            onChange={setBoard}
            showSearch
            optionFilterProp="label"
            options={editable.map((d) => ({ value: d.dashboard_uuid, label: `${d.name}${d.status === "draft" ? "（草稿）" : ""}` }))}
          />
        </>
      )}
    </Modal>
  );
}

function EditInfoModal({ open, ds, onClose, onChange }: { open: boolean; ds: Dataset; onClose: () => void; onChange: (d: Dataset) => void }) {
  const { message } = App.useApp();
  const [name, setName] = useState(ds.name);
  const [desc, setDesc] = useState(ds.description ?? "");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) {
      setName(ds.name);
      setDesc(ds.description ?? "");
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    setBusy(true);
    try {
      onChange(
        await api.put<Dataset>(`/datasets/${ds.dataset_uuid}`, {
          name,
          description: desc || null,
          time_field: ds.time_field,
          time_grain: ds.time_grain,
          version: ds.version,
        }),
      );
      message.success("已保存");
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="编辑名称和描述" open={open} onCancel={onClose} onOk={save} okButtonProps={{ loading: busy, disabled: !name.trim() }} destroyOnHidden>
      <div className="rp-sm" style={{ marginBottom: 4 }}>名称</div>
      <Input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} style={{ marginBottom: 12 }} />
      <div className="rp-sm" style={{ marginBottom: 4 }}>描述</div>
      <Input.TextArea rows={3} value={desc} maxLength={1000} onChange={(e) => setDesc(e.target.value)} />
    </Modal>
  );
}
