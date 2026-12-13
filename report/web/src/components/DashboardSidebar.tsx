"use client";

/** 看板的左侧栏：新建看板、搜索、收藏、按分组列（分组只是归类，不管权限）；草稿只列自己的。 */
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Modal } from "antd";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { api } from "@/lib/api";
import { useDashboards } from "@/lib/hooks";
import type { Dashboard, DashboardBrief } from "@/lib/types";

import { errorText } from "./common";
import { Icon } from "./Icon";

export function DashboardSidebar() {
  const { data = [] } = useDashboards();
  const params = useParams<{ id?: string }>();
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const shown = data.filter((d) => !q || d.name.toLowerCase().includes(q.toLowerCase()));
  const groups = useMemo(() => {
    const m = new Map<string, DashboardBrief[]>();
    for (const d of shown) {
      const g = d.group || "未分组";
      m.set(g, [...(m.get(g) ?? []), d]);
    }
    return [...m.entries()];
  }, [shown]);
  const starred = shown.filter((d) => d.starred);
  const item = (d: DashboardBrief, key: string) => (
    <Link
      key={key}
      href={`/dashboards/${d.dashboard_uuid}`}
      className="rp-side-item"
      aria-current={params?.id === d.dashboard_uuid ? "page" : undefined}
    >
      <Icon name="board" size={15} />
      <span className="n">{d.name}</span>
      {d.status === "draft" && <span className="rp-pill" data-tone="warn">草稿</span>}
    </Link>
  );
  return (
    <aside className="rp-side" aria-label="看板">
      <div className="rp-side-head">
        <Button block icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
          新建看板
        </Button>
        <Input
          allowClear
          prefix={<Icon name="search" size={14} />}
          placeholder="搜索看板"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <nav className="rp-side-list">
        {starred.length > 0 && (
          <>
            <div className="rp-side-group">
              <Icon name="star" size={12} />
              收藏
            </div>
            {starred.map((d) => item(d, `s-${d.dashboard_uuid}`))}
          </>
        )}
        {groups.map(([g, list]) => (
          <div key={g}>
            <div className="rp-side-group">{g}</div>
            {list.map((d) => item(d, d.dashboard_uuid))}
          </div>
        ))}
        {data.length === 0 && <div className="rp-sm rp-muted" style={{ padding: 12 }}>还没有看板</div>}
      </nav>
      <NewDashboardModal open={creating} onClose={() => setCreating(false)} />
    </aside>
  );
}

export function NewDashboardModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [form] = Form.useForm<{ name: string; group?: string; description?: string }>();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const [saving, setSaving] = useState(false);
  const submit = async () => {
    const v = await form.validateFields();
    setSaving(true);
    try {
      const d = await api.post<Dashboard>("/dashboards", v);
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
      onClose();
      form.resetFields();
      router.push(`/dashboards/${d.dashboard_uuid}/edit`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal title="新建看板" open={open} onCancel={onClose} onOk={submit} okText="建好去排版" confirmLoading={saving} destroyOnHidden>
      <p className="rp-sm rp-muted" style={{ marginTop: 0 }}>
        新建的看板是草稿，只有你看得到；排好以后发布，企业里所有人都能打开。
      </p>
      <Form form={form} layout="vertical" requiredMark={false}>
        <Form.Item name="name" label="名称" rules={[{ required: true, message: "要有名称" }]}>
          <Input maxLength={100} placeholder="如：销售经营看板" />
        </Form.Item>
        <Form.Item name="group" label="分组" extra="只是归类（销售、生产……），不管权限">
          <Input maxLength={50} placeholder="可不填" />
        </Form.Item>
        <Form.Item name="description" label="说明">
          <Input.TextArea maxLength={500} rows={2} placeholder="给看的人一句话：这个看板看什么" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
