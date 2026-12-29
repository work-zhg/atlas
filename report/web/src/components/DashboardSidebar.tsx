"use client";

import { usePathParams } from "@atlas/site";
import { errorText, Icon, SearchInput, useDebounced } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, AutoComplete, Button, Form, Input, Modal, Tooltip } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useDashboardFeed, useDashboards, useDashboardSummary } from "@/lib/hooks";
import type { DashboardBrief } from "@/lib/types";


export function DashboardSidebar({ onCollapse }: { onCollapse: () => void }) {
  const { id } = usePathParams("/dashboards/[id]");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { data: stars } = useDashboards({ view: "starred", q, size: 100 });
  const feed = useDashboardFeed(q);
  const groups = useMemo(() => {
    const m = new Map<string, DashboardBrief[]>();
    for (const d of feed.data?.pages.flatMap((p) => p.items) ?? []) {
      const g = d.group_title || t("sidebar.ungrouped");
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
      aria-current={id === d.dashboard_uuid ? "page" : undefined}
    >
      <Icon name="board" size={15} />
      <span className="n">{d.name}</span>
      {d.status === "draft" && <span className="rp-pill" data-tone="warn">{t("common.draft")}</span>}
    </Link>
  );
  return (
    <aside className="rp-side" aria-label={t("dashboard.title")}>
      <div className="rp-side-head">
        <div className="rp-row" style={{ justifyContent: "space-between" }}>
          <Link href="/dashboards" prefetch={false} className="rp-side-title">
            {t("sidebar.all")}
          </Link>
          <Tooltip title={t("common.collapse")}>
            <button type="button" className="rp-icon-btn" onClick={onCollapse} aria-label={t("sidebar.collapse")}>
              <Icon name="panelLeft" size={16} />
            </button>
          </Tooltip>
        </div>
        <SearchInput size="small" style={{ width: "100%" }} placeholder={t("common.search")} value={typed} onChange={setTyped} />
      </div>
      <nav className="rp-side-list">
        {starred.length > 0 && (
          <>
            <div className="rp-side-group">{t("dashboard.favorites")}</div>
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
            {t("sidebar.showMore")}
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
      const d = await api.post("/dashboards", v);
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
    <Modal title={t("dashboard.new")} open={open} onCancel={onClose} onOk={submit} okText={t("common.create")} confirmLoading={saving} destroyOnHidden>
      <Form form={form} layout="vertical" requiredMark={false} style={{ marginTop: 12 }}>
        <Form.Item name="name" label={t("common.name")} rules={[{ required: true, message: t("common.enterName") }]}>
          <Input maxLength={100} autoFocus />
        </Form.Item>
        <Form.Item name="group" label={t("dashboard.group")}>
          <AutoComplete
            options={summary?.groups.map((g) => ({ value: g.name, label: g.title }))}
            placeholder={t("text.optional")}
            maxLength={50}
            filterOption={(input, o) => String(o?.value ?? "").includes(input)}
          />
        </Form.Item>
        <Form.Item name="description" label={t("common.description")}>
          <Input.TextArea maxLength={500} rows={2} placeholder={t("text.optional")} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
