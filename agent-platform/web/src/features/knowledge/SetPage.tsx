"use client";

import { DataTable, errorText, Icon, PageHead, Rich, useDebounced, useLeaveGuard } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Select,
  Space,
  Tabs,
  Tag,
  Typography,
} from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { useCatalogPreview } from "@/api/meta";
import { PageFrame } from "@/components/PageFrame";
import { relativeTime } from "@/lib/format";
import { can, useMe } from "@/lib/session";

import {
  type Dataset,
  type DocForm,
  type KnowledgeSet,
  type Visibility,
  DOC_FORM_LABEL,
  directory,
  kbApi,
  pathLabel,
  useDatasets,
  useKbMutation,
  useKnowledgeSet,
} from "./api";
import { DESCRIPTION_HELP, DescriptionLabel, NO_DESCRIPTION, maintainerLine } from "./KnowledgeListPage";

export function SetPage({ setId }: { setId: string }) {
  const { data: set, error } = useKnowledgeSet(setId);
  const { data: me } = useMe();
  const datasets = useDatasets(setId);
  const [tab, setTab] = useState("datasets");
  const [creating, setCreating] = useState(false);

  if (error) return <Alert type="error" showIcon message={errorText(error)} style={{ margin: 24 }} />;
  if (!set) return null;
  const rows = datasets.data?.data ?? [];
  return (
    <PageFrame
      head={
        <PageHead
          back="/knowledge"
          icon={<span style={ICON_BOX}>{set.icon}</span>}
          title={set.name}
          tags={<Tag color={set.can_manage ? "blue" : undefined}>{set.can_manage ? t("knowledgeSet.iMaintain") : t("knowledgeSet.available")}</Tag>}
          sub={
            <>
              <div style={{ color: set.description ? "var(--fg-2)" : "var(--warning)" }}>{set.description || NO_DESCRIPTION}</div>
              <div>
                {t("knowledgeSet.header", { maintainers: maintainerLine(set), bases: set.dataset_count, docs: set.document_count, time: relativeTime(set.updated_at) })}
              </div>
            </>
          }
          extra={
            set.can_manage &&
            can(me, "kb:create") && (
              <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
                {t("knowledgeSet.newDataset")}
              </Button>
            )
          }
        />
      }
    >
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: "datasets",
            label: t("knowledgeSet.datasets", { count: rows.length }),
            children: <DatasetsTab rows={rows} query={datasets} />,
          },
          { key: "hit", label: t("dataset.searchTest"), children: <SetHitTab set={set} rows={rows} /> },
          ...(set.can_manage
            ? [{ key: "settings", label: t("common.settings"), children: <SetSettingsTab set={set} rows={rows} /> }]
            : []),
        ]}
      />
      {creating && <CreateDatasetModal set={set} onClose={() => setCreating(false)} />}
    </PageFrame>
  );
}

export const ICON_BOX: React.CSSProperties = {
  width: 44,
  height: 44,
  borderRadius: 10,
  background: "var(--primary-soft)",
  display: "grid",
  placeItems: "center",
  fontSize: 22,
  flex: "none",
};

export function VisibilityTag({ v }: { v: Visibility }) {
  return v === "public" ? <Tag color="success">{t("key.public")}</Tag> : <Tag color="warning">{t("key.private")}</Tag>;
}

function DatasetsTab({ rows, query }: { rows: Dataset[]; query: ReturnType<typeof useDatasets> }) {
  const router = useRouter();
  return (
    <>
      <DataTable<Dataset>
        rowKey="id"
        loading={query.isPending}
        error={query.error}
        onRetry={() => void query.refetch()}
        dataSource={rows}
        empty={t("knowledgeSet.noneReadable")}
        onOpen={(d) => router.push(`/knowledge/${d.id}`)}
        columns={[
          {
            title: t("common.knowledgeBase"),
            render: (_, d) => (
              <Space>
                <span style={{ fontSize: 18 }}>{d.icon}</span>
                <div>
                  <b>{d.name}</b>
                  <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{d.description}</div>
                </div>
              </Space>
            ),
          },
          { title: t("dataset.documents"), width: 80, render: (_, d) => d.document_count },
          { title: t("service.visibility"), width: 90, render: (_, d) => <VisibilityTag v={d.visibility} /> },
          { title: t("market.update"), width: 110, render: (_, d) => relativeTime(d.updated_at ?? d.created_at) },
        ]}
      />
      <Typography.Text type="secondary" style={{ fontSize: 12, display: "block", marginTop: 8 }}>
        {t("knowledgeSet.scopeNote")}
      </Typography.Text>
    </>
  );
}

function SetHitTab({ set, rows }: { set: KnowledgeSet; rows: Dataset[] }) {
  const { message } = App.useApp();
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<Awaited<ReturnType<typeof kbApi.retrieve>>>();
  const hit = useKbMutation(() =>
    kbApi.retrieve(picked.length ? picked : rows.map((d) => d.id), query.trim(), set.top_k),
  );
  const names = rows.filter((d) => picked.includes(d.id)).map((d) => `"${d.name}"`);

  async function run() {
    if (!query.trim() || !rows.length) return;
    try {
      setResult(await hit.mutateAsync(undefined));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <div style={{ display: "flex", gap: 24 }}>
      <div style={{ width: 380, flex: "none" }}>
        <Input.TextArea
          rows={3}
          placeholder={t("knowledgeSet.tryQuestion")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={2000}
        />
        <div style={{ fontSize: 12.5, color: "var(--fg-2)", margin: "12px 0 6px" }}>{t("knowledgeSet.onlyThese")}</div>
        <Checkbox.Group value={picked} onChange={(v) => setPicked(v as string[])} style={{ display: "grid", gap: 4 }}>
          {rows.map((d) => (
            <Checkbox key={d.id} value={d.id}>
              {d.icon} {d.name}
            </Checkbox>
          ))}
        </Checkbox.Group>
        <Button type="primary" block style={{ marginTop: 12 }} onClick={run} loading={hit.isPending} disabled={!rows.length}>
          {t("dataset.test")}
        </Button>
        <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 10 }}>
          <Rich>{t.rich("knowledgeSet.equivalentCall", { code: <code>
            knowledge_search(knowledge_set=&quot;{set.name}&quot;, query=…{names.length ? `, knowledge_bases=[${names.join(", ")}]` : ""})
          </code>, topK: set.top_k })}</Rich>
        </div>
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        {!result ? (
          <Empty description={t("dataset.resultsHere")} style={{ marginTop: 60 }} />
        ) : !result.records.length ? (
          <Empty description={t("knowledgeSet.noHits")} style={{ marginTop: 60 }} />
        ) : (
          <>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("dataset.hitCount", { count: result.records.length, ms: result.elapsed_ms })}
            </Typography.Text>
            {result.records.map((r) => (
              <div key={r.segment_uuid} style={{ border: "1px solid var(--line)", borderRadius: 6, padding: 12, margin: "8px 0" }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--fg-3)" }}>
                  <span>
                    <Tag color="blue">{t("knowledgeSet.fromDataset", { name: r.dataset_name })}</Tag>
                    {r.document_name}
                    {r.title_path?.length > 0 && <span style={{ marginLeft: 8 }}>{pathLabel(r.title_path)}</span>}
                  </span>
                  <span>{r.score.toFixed(3)}</span>
                </div>
                <div style={{ whiteSpace: "pre-wrap", fontSize: 13, marginTop: 6 }}>{r.content}</div>
              </div>
            ))}
          </>
        )}
      </div>
    </div>
  );
}

function SetSettingsTab({ set, rows }: { set: KnowledgeSet; rows: Dataset[] }) {
  const { message, modal } = App.useApp();
  const router = useRouter();
  const [form] = Form.useForm();
  const [q, setQ] = useState("");
  const [dirty, setDirty] = useState(false);
  useLeaveGuard(dirty);
  const users = useQuery({ queryKey: ["directory", "users", q], queryFn: () => directory.users(q), staleTime: 30_000 });
  const save = useKbMutation((body: Record<string, unknown>) => kbApi.updateSet(set.id, body));
  const del = useKbMutation(() => kbApi.deleteSet(set.id));
  const name = Form.useWatch("name", form) ?? set.name;
  const description = Form.useWatch("description", form) ?? set.description;
  const preview = useCatalogPreview([
    {
      id: set.id,
      name: useDebounced<string>(name, 400),
      description: useDebounced<string>(description ?? "", 400),
      datasets: rows.map((d) => d.name),
    },
  ]);
  const known = new Map([...set.maintainers, ...(users.data ?? [])].map((u) => [u.id, u.name]));

  async function submit() {
    const v = await form.validateFields();
    try {
      await save.mutateAsync(v);
      setDirty(false);
      message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const confirmDelete = () =>
    modal.confirm({
      title: t("knowledgeSet.confirmDelete", { name: set.name }),
      content: t("knowledgeSet.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () =>
        del.mutateAsync(undefined).then(
          () => router.replace("/knowledge"),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <div style={{ maxWidth: 720 }}>
      <Form
        form={form}
        layout="vertical"
        onValuesChange={() => setDirty(true)}
        initialValues={{
          icon: set.icon,
          name: set.name,
          description: set.description,
          top_k: set.top_k,
          maintainers: set.maintainers.map((m) => m.id),
        }}
      >
        <div style={{ display: "flex", gap: 12 }}>
          <Form.Item name="icon" label={t("dataset.icon")} style={{ width: 80 }}>
            <Input maxLength={4} />
          </Form.Item>
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true, message: t("mcp.nameRequired") }]} style={{ flex: 1 }}>
            <Input maxLength={40} />
          </Form.Item>
        </div>
        <Form.Item name="description" label={<DescriptionLabel />} extra={DESCRIPTION_HELP} style={{ marginBottom: 6 }}>
          <Input.TextArea rows={3} maxLength={200} showCount placeholder={t("knowledgeSet.introRequired")} />
        </Form.Item>
        <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 8 }}>
          <Button
            size="small"
            disabled={!rows.length}
            onClick={() => {
              form.setFieldValue(
                "description",
                rows
                  .map((d) => (d.description ? t("knowledgeSet.datasetWithNote", { name: d.name, description: d.description.replace(/\s+/g, " ").trim() }) : d.name))
                  .join(t("common.clauseSeparator"))
                  .slice(0, 200),
              );
              setDirty(true);
            }}
          >
            {t("knowledgeSet.draftIntro")}
          </Button>
        </div>
        <Card size="small" style={{ background: "var(--bg-2, #fafafa)", marginBottom: 4 }}>
          <code style={{ fontSize: 12, whiteSpace: "pre-wrap" }}>
            {preview.data?.lines[0] ?? (preview.error ? t("knowledgeSet.previewUnavailable") : "…")}
          </code>
        </Card>
        <Typography.Text type="secondary" style={{ fontSize: 12, display: "block", marginBottom: 16 }}>
          {t("knowledgeSet.previewNote")}
        </Typography.Text>
        <Form.Item
          name="top_k"
          label={t("knowledgeSet.topK")}
          extra={t("knowledgeSet.topKHint")}
        >
          <InputNumber min={1} max={20} />
        </Form.Item>
        <Form.Item
          name="maintainers"
          label={t("knowledgeSet.maintainers")}
          rules={[{ required: true, message: t("knowledgeSet.maintainerRequired") }]}
          extra={t("knowledgeSet.maintainersHint")}
        >
          <Select
            mode="multiple"
            showSearch
            filterOption={false}
            onSearch={setQ}
            placeholder={t("knowledgeSet.searchPeople")}
            options={[...known].map(([id, n]) => ({ value: id, label: n }))}
          />
        </Form.Item>
        <Button type="primary" onClick={submit} loading={save.isPending}>
          {t("common.save")}
        </Button>
      </Form>
      <Card size="small" style={{ marginTop: 24, borderColor: "#f5c2c2" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ flex: 1 }}>
            <b>{t("knowledgeSet.delete")}</b>
            <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>
              {set.dataset_count
                ? t("knowledgeSet.notEmpty", { count: set.dataset_count })
                : t("knowledgeSet.deleteEffect")}
            </div>
          </div>
          <Button danger disabled={set.dataset_count > 0} onClick={confirmDelete}>
            {t("common.delete")}
          </Button>
        </div>
      </Card>
    </div>
  );
}

const FORMS: Record<DocForm, { desc: string; eg: string; tech: string }> = {
  hierarchical_model: {
    desc: t("docForm.sectionHint"),
    eg: t("docForm.sectionExample"),
    tech: t("docForm.sectionTech"),
  },
  text_model: {
    desc: t("docForm.paragraphHint"),
    eg: t("docForm.paragraphExample"),
    tech: t("docForm.paragraphTech"),
  },
};

function CreateDatasetModal({ set, onClose }: { set: KnowledgeSet; onClose: () => void }) {
  const router = useRouter();
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const create = useKbMutation(kbApi.createDataset);

  async function submit() {
    const v = await form.validateFields();
    try {
      const ds = await create.mutateAsync({ ...v, set_id: set.id });
      onClose();
      router.push(`/knowledge/${ds.id}?upload=1`);
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal
      open
      title={t("knowledgeSet.newDatasetIn", { name: set.name })}
      okText={t("knowledgeSet.createAndUpload")}
      onOk={submit}
      onCancel={onClose}
      confirmLoading={create.isPending}
      width={620}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ icon: "📚", visibility: "private" as Visibility, doc_form: "hierarchical_model" as DocForm }}
      >
        <div style={{ display: "flex", gap: 12 }}>
          <Form.Item name="icon" label={t("dataset.icon")} style={{ width: 80 }}>
            <Input maxLength={4} />
          </Form.Item>
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true, message: t("mcp.nameRequired") }]} style={{ flex: 1 }}>
            <Input maxLength={255} placeholder={t("knowledgeSet.datasetNameExample")} />
          </Form.Item>
        </div>
        <Form.Item name="description" label={t("dataset.intro")} extra={t("knowledgeSet.datasetIntroHint")}>
          <Input.TextArea rows={2} maxLength={2000} placeholder={t("knowledgeSet.datasetIntroPlaceholder")} />
        </Form.Item>
        <Form.Item name="visibility" label={t("service.visibility")}>
          <Radio.Group>
            <Space direction="vertical">
              <Radio value="public">{t("knowledgeSet.publicOption")}</Radio>
              <Radio value="private">{t("knowledgeSet.privateOption")}</Radio>
            </Space>
          </Radio.Group>
        </Form.Item>
        <Form.Item name="doc_form" label={t("dataset.citation")} extra={t("knowledgeSet.formHint")}>
          <Radio.Group>
            <Space direction="vertical" size={10}>
              {(["hierarchical_model", "text_model"] as DocForm[]).map((f) => (
                <Radio key={f} value={f}>
                  <b>
                    {DOC_FORM_LABEL[f]}
                    {f === "hierarchical_model" && t("account.recommended")}
                  </b>
                  <div style={{ fontSize: 12.5, color: "var(--fg-2)" }}>{FORMS[f].desc}</div>
                  <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{t("knowledgeSet.example", { eg: FORMS[f].eg })}</div>
                  <div style={{ fontSize: 12, color: "var(--fg-4)" }}>{FORMS[f].tech}</div>
                </Radio>
              ))}
            </Space>
          </Radio.Group>
        </Form.Item>
      </Form>
    </Modal>
  );
}
