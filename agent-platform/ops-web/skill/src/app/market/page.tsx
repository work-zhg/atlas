"use client";

import { bytes, dateTime, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Form, Input, Modal, Select, Tag, Upload } from "antd";
import { useState } from "react";

import { skill, SYSTEM } from "@/lib/api";
import type { MarketSkill, MarketVersion } from "@/lib/types";

const KEY = ["market"];

const latestOf = (s: MarketSkill) => s.versions.find((v) => v.version === (s.latest ?? s.versions[0]?.version));

const Status = ({ on }: { on: boolean }) => (on ? <Tag color="success">已上架</Tag> : <Tag>已下架</Tag>);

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
        title="技能市场"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setPublishing({})}>
            发布技能
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput placeholder="搜索技能" value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label="状态"
          placeholder="全部状态"
          style={{ width: 130 }}
          value={status}
          onChange={setStatus}
          options={[
            { value: "on", label: "已上架" },
            { value: "off", label: "已下架" },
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
        empty={kw || status ? "没有符合条件的技能" : "暂无技能"}
        onOpen={(s) => setOpen(s.slug)}
        columns={[
          { title: "技能", minWidth: 280, render: (_, s) => <NameCell name={s.slug} sub={s.description} /> },
          {
            title: "最新版本",
            width: 150,
            render: (_, s) => {
              const v = latestOf(s);
              return v ? (
                <span className="ops-tags">
                  v{v.version}
                  {v.has_scripts && <Tag color="warning">含脚本</Tag>}
                </span>
              ) : (
                "—"
              );
            },
          },
          { title: "发布人", width: 140, render: (_, s) => latestOf(s)?.published_by ?? "—" },
          { title: "发布时间", width: 180, render: (_, s) => dateTime(latestOf(s)?.published_at) },
          { title: "状态", width: 100, render: (_, s) => <Status on={s.latest !== null} /> },
          {
            title: "操作",
            width: 140,
            render: (_, s) => (
              <RowActions
                items={[
                  { key: "publish", label: "发布新版本", primary: true, disabled: !admin, hint, onClick: () => setPublishing({ slug: s.slug }) },
                  { key: "versions", label: "版本记录", onClick: () => setOpen(s.slug) },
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
              { title: "版本", width: 80, render: (_, v) => `v${v.version}` },
              {
                title: "状态",
                minWidth: 140,
                render: (_, v) => (
                  <>
                    <Status on={v.status === "published"} />
                    {v.status_reason && <div className="ops-sub">{v.status_reason}</div>}
                  </>
                ),
              },
              { title: "大小", width: 100, render: (_, v) => bytes(v.size_bytes) },
              { title: "发布人", width: 120, dataIndex: "published_by" },
              { title: "发布时间", width: 180, render: (_, v) => dateTime(v.published_at) },
              {
                title: "操作",
                width: 80,
                render: (_, v) =>
                  v.status === "published" && (
                    <RowActions items={[{ key: "revoke", label: "下架", danger: true, disabled: !admin, hint, onClick: () => setRevoking(v) }]} />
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
      title={`下架「${v.slug}」v${v.version}？`}
      okText="下架"
      okButtonProps={{ danger: true }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      <p>下架后，企业无法再安装该版本，已安装的不受影响。</p>
      <Form
        form={form}
        layout="vertical"
        onFinish={async ({ reason }) => {
          setBusy(true);
          try {
            await skill.post(`/market/skills/${v.slug}/versions/${v.version}/revoke`, { reason: reason.trim() });
            await qc.invalidateQueries({ queryKey: KEY });
            message.success("已下架");
            onClose();
          } catch (e) {
            message.error(errorText(e));
          } finally {
            setBusy(false);
          }
        }}
      >
        <Form.Item name="reason" label="下架原因" tooltip="企业管理员可见" rules={[{ required: true, whitespace: true, message: "请输入下架原因" }]}>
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
      message.success(`已发布「${done.slug}」v${done.version}`);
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
      title={slug ? `发布「${slug}」新版本` : "发布技能"}
      okText="发布"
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
        <p>点击或拖拽上传技能包</p>
        <p className="ops-sub">.zip 格式，需包含 SKILL.md</p>
      </Upload.Dragger>
    </Modal>
  );
}
