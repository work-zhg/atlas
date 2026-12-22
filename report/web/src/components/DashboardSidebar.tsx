"use client";

/** 看板里的左侧栏：快速切换看板（收藏在前，其余按分组），可以收起；新建看板的弹窗也在这里。 */
import { SearchInput, useDebounced } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, AutoComplete, Button, Form, Input, Modal, Tooltip } from "antd";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { api } from "@/lib/api";
import { useDashboardFeed, useDashboards, useDashboardSummary } from "@/lib/hooks";
import type { Dashboard, DashboardBrief } from "@/lib/types";

import { errorText } from "./common";
import { Icon } from "./Icon";

export function DashboardSidebar({ onCollapse }: { onCollapse: () => void }) {
  const params = useParams<{ id?: string }>();
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  // 收藏不会很多，取前 100 个就够；要找更多去「全部看板」
  const { data: stars } = useDashboards({ view: "starred", q, size: 100 });
  const feed = useDashboardFeed(q);
  const groups = useMemo(() => {
    const m = new Map<string, DashboardBrief[]>();
    for (const d of feed.data?.pages.flatMap((p) => p.items) ?? []) {
      const g = d.group || "未分组";
      m.set(g, [...(m.get(g) ?? []), d]);
    }
    return [...m.entries()];
  }, [feed.data]);
  const starred = stars?.items ?? [];
  const item = (d: DashboardBrief, key: string) => (
    <Link
      key={key}
      href={`/dashboards/${d.dashboard_uuid}`}
      prefetch={false}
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
        <div className="rp-row" style={{ justifyContent: "space-between" }}>
          <Link href="/dashboards" prefetch={false} className="rp-side-title">
            全部看板
          </Link>
          <Tooltip title="收起">
            <button type="button" className="rp-icon-btn" onClick={onCollapse} aria-label="收起侧栏">
              <Icon name="panelLeft" size={16} />
            </button>
          </Tooltip>
        </div>
        <SearchInput size="small" style={{ width: "100%" }} placeholder="搜索" value={typed} onChange={setTyped} />
      </div>
      <nav className="rp-side-list">
        {starred.length > 0 && (
          <>
            <div className="rp-side-group">收藏</div>
            {starred.map((d) => item(d, `s-${d.dashboard_uuid}`))}
          </>
        )}
        {groups.map(([g, list]) => (
          <div key={g}>
            <div className="rp-side-group">{g}</div>
            {list.map((d) => item(d, d.dashboard_uuid))}
          </div>
        ))}
        {feed.hasNextPage && (
          <Button type="text" size="small" block loading={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>
            显示更多
          </Button>
        )}
      </nav>
    </aside>
  );
}

export function NewDashboardModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [form] = Form.useForm<{ name: string; group?: string; description?: string }>();
  const { data: summary } = useDashboardSummary();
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
    <Modal title="新建看板" open={open} onCancel={onClose} onOk={submit} okText="创建" confirmLoading={saving} destroyOnHidden>
      <Form form={form} layout="vertical" requiredMark={false} style={{ marginTop: 12 }}>
        <Form.Item name="name" label="名称" rules={[{ required: true, message: "请输入名称" }]}>
          <Input maxLength={100} autoFocus />
        </Form.Item>
        <Form.Item name="group" label="分组">
          <AutoComplete
            options={summary?.groups.map((g) => ({ value: g.name }))}
            placeholder="可选"
            maxLength={50}
            filterOption={(input, o) => String(o?.value ?? "").includes(input)}
          />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <Input.TextArea maxLength={500} rows={2} placeholder="可选" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
