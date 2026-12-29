"use client";

import { bytes, dateTime, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Form, Input, Modal, Select, Tag, Upload } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { skill, SYSTEM } from "@/lib/api";
import type { MarketSkill, MarketVersion } from "@/lib/types";

const KEY = ["market"];

const latestOf = (s: MarketSkill) => s.versions.find((v) => v.version === (s.latest ?? s.versions[0]?.version));

const Status = ({ on }: { on: boolean }) => (on ? <Tag color="success">{t("skill.published")}</Tag> : <Tag>{t("skill.unpublished")}</Tag>);

export default function SkillsPage() {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(SYSTEM));
  const hint = admin ? undefined : NO_WRITE;
  const q = useQuery({ queryKey: KEY, queryFn: () => skill.get("/market/skills") });
  const [keyword, setKeyword] = useState("");
  const [status, setStatus] = useState<"on" | "off">();
  const [publishing, setPublishing] = useState<{ slug?: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<MarketVersion | null>(null);

  const kw = keyword.trim().toLowerCase();
  const rows = q.data?.filter(
    (s) => (!kw || s.slug.toLowerCase().includes(kw) || (s.description ?? "").toLowerCase().includes(kw)) && (!status || (s.latest !== null) === (status === "on")),
  );
  const shown = q.data?.find((s) => s.slug === open);

  return (
    <>
      <PageHead
        title={t("skill.market")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setPublishing({})}>
            {t("skill.publish")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("skill.search")} value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label={t("common.status")}
          placeholder={t("common.allStatuses")}
          style={{ width: 130 }}
          value={status}
          onChange={setStatus}
          options={[
            { value: "on", label: t("skill.published") },
            { value: "off", label: t("skill.unpublished") },
          ]}
        />
      </ListToolbar>
      <DataTable<MarketSkill>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="slug"
        loading={q.isLoading}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw || status ? t("skill.noMatch") : t("skill.none")}
        onOpen={(s) => setOpen(s.slug)}
        columns={[
          { title: t("common.skill"), minWidth: 280, render: (_, s) => <NameCell name={s.slug} sub={s.description} /> },
          {
            title: t("skill.latest"),
            width: 150,
            render: (_, s) => {
              const v = latestOf(s);
              return v ? (
                <span className="ops-tags">
                  v{v.version}
                  {v.has_scripts && <Tag color="warning">{t("skill.hasScripts")}</Tag>}
                </span>
              ) : (
                "—"
              );
            },
          },
          { title: t("skill.publishedBy"), width: 140, render: (_, s) => latestOf(s)?.published_by ?? "—" },
          { title: t("skill.publishedAt"), width: 180, render: (_, s) => dateTime(latestOf(s)?.published_at) },
          { title: t("common.status"), width: 100, render: (_, s) => <Status on={s.latest !== null} /> },
          {
            title: t("common.actions"),
            width: 140,
            render: (_, s) => (
              <RowActions
                items={[
                  { key: "publish", label: t("skill.publishNew"), primary: true, disabled: !admin, hint, onClick: () => setPublishing({ slug: s.slug }) },
                  { key: "versions", label: t("skill.versions"), onClick: () => setOpen(s.slug) },
                ]}
              />
            ),
          },
        ]}
      />
      {shown && (
        <Drawer open width={760} title={shown.slug} onClose={() => setOpen(null)}>
          <DataTable<MarketVersion>
            inset
            rowKey="version"
            dataSource={shown.versions}
            pagination={LOCAL_PAGING}
            columns={[
              { title: t("common.version"), width: 80, render: (_, v) => `v${v.version}` },
              {
                title: t("common.status"),
                minWidth: 140,
                render: (_, v) => (
                  <>
                    <Status on={v.status === "published"} />
                    {v.status_reason && <div className="ops-sub">{v.status_reason}</div>}
                  </>
                ),
              },
              { title: t("common.size"), width: 100, render: (_, v) => bytes(v.size_bytes) },
              { title: t("skill.publishedBy"), width: 120, dataIndex: "published_by" },
              { title: t("skill.publishedAt"), width: 180, render: (_, v) => dateTime(v.published_at) },
              {
                title: t("common.actions"),
                width: 80,
                render: (_, v) =>
                  v.status === "published" && (
                    <RowActions items={[{ key: "revoke", label: t("skill.unpublish"), danger: true, disabled: !admin, hint, onClick: () => setRevoking(v) }]} />
                  ),
              },
            ]}
          />
        </Drawer>
      )}
      {publishing && <PublishModal slug={publishing.slug} onClose={() => setPublishing(null)} />}
      {revoking && <RevokeModal version={revoking} onClose={() => setRevoking(null)} />}
    </>
  );
}

function RevokeModal({ version: v, onClose }: { version: MarketVersion; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<{ reason: string }>();
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={t("skill.confirmUnpublish", { slug: v.slug, version: v.version })}
      okText={t("skill.unpublish")}
      okButtonProps={{ danger: true }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      <p>{t("skill.unpublishEffect")}</p>
      <Form
        form={form}
        layout="vertical"
        onFinish={async ({ reason }) => {
          setBusy(true);
          try {
            await skill.post(`/market/skills/${v.slug}/versions/${v.version}/revoke`, { reason: reason.trim() });
            await qc.invalidateQueries({ queryKey: KEY });
            message.success(t("skill.unpublished"));
            onClose();
          } catch (e) {
            message.error(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <Form.Item name="reason" label={t("skill.unpublishReason")} tooltip={t("skill.reasonVisible")} rules={[{ required: true, whitespace: true, message: t("skill.enterReason") }]}>
          <Input.TextArea rows={3} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function PublishModal({ slug, onClose }: { slug?: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const done = await skill.post("/market/skills", form);
      await qc.invalidateQueries({ queryKey: KEY });
      message.success(t("skill.publishDone", { slug: done.slug, version: done.version }));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={slug ? t("skill.publishNewOf", { slug }) : t("skill.publish")}
      okText={t("common.publish")}
      onCancel={onClose}
      onOk={() => void submit()}
      okButtonProps={{ disabled: !file }}
      confirmLoading={busy}
    >
      <ErrorBox error={error} />
      <Upload.Dragger
        accept=".zip"
        maxCount={1}
        beforeUpload={(f) => {
          setFile(f);
          return false;
        }}
        onRemove={() => setFile(null)}
      >
        <p>{t("skill.upload")}</p>
        <p className="ops-sub">{t("skill.uploadRule")}</p>
      </Upload.Dragger>
    </Modal>
  );
}
