"use client";

import {
  DataTable,
  errorText,
  Icon,
  ListToolbar,
  PageHead,
  Rich,
  RowActions,
  SearchInput,
  useDebounced,
  useLeaveGuard,
  usePaging,
} from "@atlas/ui";
import {
  Alert,
  App,
  Button,
  Drawer,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Segmented,
  Select,
  Slider,
  Space,
  Switch,
  Tabs,
  Tag,
  Typography,
  Upload,
} from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { PageFrame } from "@/components/PageFrame";
import { relativeTime } from "@/lib/format";
import { useMe } from "@/lib/session";

import {
  type Dataset,
  type DuplicateHint,
  type DocumentFilter,
  type KbDocument,
  type ProcessRuleIn,
  type ProcessRules,
  type RetrievalConfig,
  type StructureRule,
  type VersionHint,
  type Visibility,
  DOC_FORM_LABEL,
  LEVEL_LABEL,
  METHOD_LABEL,
  STATUS_LABEL,
  kbApi,
  parseWarnings,
  pathLabel,
  useDataset,
  useDocuments,
  useKbMeta,
  useKbMutation,
  useKnowledgeSet,
  useKnowledgeSets,
  useQueries,
} from "./api";
import { RetrievalFunnel } from "./RetrievalFunnel";
import { ICON_BOX, VisibilityTag } from "./SetPage";
import { SharingTab } from "./SharingTab";

export function DatasetPage({ datasetId }: { datasetId: string }) {
  const { data: ds, error } = useDataset(datasetId);
  const { data: me } = useMe();
  const set = useKnowledgeSet(ds?.set_id ?? "");
  const [tab, setTab] = useState("documents");
  const [sharing, setSharing] = useState(false);
  const [uploading, setUploading] = useState(false);
  useEffect(() => {
    if (!new URLSearchParams(window.location.search).get("upload")) return;
    setUploading(true);
    window.history.replaceState(null, "", window.location.pathname);
  }, []);

  if (error) return <Alert type="error" showIcon message={errorText(error)} style={{ margin: 24 }} />;
  if (!ds) return null;
  const setName = set.data?.name ?? t("nav.knowledge");
  return (
    <PageFrame
      head={
        <PageHead
          back={`/knowledge/sets/${ds.set_id}`}
          icon={<span style={ICON_BOX}>{ds.icon}</span>}
          title={ds.name}
          tags={<VisibilityTag v={ds.visibility} />}
          sub={
            <>
              <div>{ds.description || t("common.noDescription")}</div>
              <div>
                <Rich>{t.rich("dataset.header", { collection: <Link href={`/knowledge/sets/${ds.set_id}`}>{setName}</Link>, form: DOC_FORM_LABEL[ds.doc_form], docs: ds.document_count, words: ds.word_count.toLocaleString(), level: ds.owner_id === me?.id ? t("dataset.createdByMe") : ds.my_level ? t("dataset.myAccess", { level: LEVEL_LABEL[ds.my_level] }) : "" })}</Rich>
              </div>
            </>
          }
          extra={
            <>
              <Button icon={<Icon name="share" size={14} />} onClick={() => setSharing(true)}>
                {t("share.share")}
              </Button>
              {ds.can_write && (
                <Button type="primary" icon={<Icon name="upload" size={14} />} onClick={() => setUploading(true)}>
                  {t("dataset.uploadDocs")}
                </Button>
              )}
            </>
          }
        />
      }
    >
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: "documents", label: t("dataset.documents"), children: <DocumentsTab ds={ds} /> },
          { key: "hit", label: t("dataset.searchTest"), children: <HitTestingTab ds={ds} /> },
          ...(ds.can_write ? [{ key: "settings", label: t("common.settings"), children: <SettingsTab ds={ds} /> }] : []),
        ]}
      />
      <Modal open={sharing} title={t("share.share")} footer={null} width={680} onCancel={() => setSharing(false)} destroyOnHidden>
        <SharingTab ds={ds} />
      </Modal>
      <UploadDrawer ds={ds} open={uploading} onClose={() => setUploading(false)} />
    </PageFrame>
  );
}

function DocumentsTab({ ds }: { ds: Dataset }) {
  const { message, modal } = App.useApp();
  const [typed, setTyped] = useState("");
  const keyword = useDebounced(typed.trim(), 300) || undefined;
  const [status, setStatus] = useState<DocumentFilter>();
  const { page, pagination } = usePaging(`${keyword}|${status}`);
  const [redo, setRedo] = useState<KbDocument>();
  const [selected, setSelected] = useState<string[]>([]);
  const docs = useDocuments(ds.id, { page, keyword, status });
  const act = useKbMutation(async (fn: () => Promise<unknown>) => fn());

  async function run(fn: () => Promise<unknown>, ok?: string) {
    try {
      await act.mutateAsync(fn);
      if (ok) message.success(ok);
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const batch = (action: "enable" | "disable" | "delete", ok: string) =>
    run(() => kbApi.docsStatus(ds.id, action, selected), ok).then(() => setSelected([]));

  const confirmDelete = (title: string, remove: () => Promise<void>) =>
    modal.confirm({
      title,
      content: t("dataset.deleteDocNote"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: remove,
    });

  const actions = (d: KbDocument) => {
    const step = (action: "pause" | "resume" | "retry", label: string) => ({
      key: action,
      label,
      primary: true,
      onClick: () => void run(() => kbApi.docAction(ds.id, d.id, action)),
    });
    return [
      d.indexing_status === "error" && step("retry", t("common.retry")),
      ["waiting", "parsing", "splitting", "indexing"].includes(d.indexing_status) && step("pause", t("dataset.pause")),
      d.indexing_status === "paused" && step("resume", t("dataset.resume")),
      d.is_current &&
        ["completed", "error"].includes(d.indexing_status) && {
          key: "resegment",
          label: t("dataset.resegment"),
          primary: true,
          onClick: () => setRedo(d),
        },
      {
        key: "delete",
        label: t("common.delete"),
        danger: true,
        onClick: () => confirmDelete(t("common.confirmDelete", { name: d.name }), () => run(() => kbApi.deleteDoc(ds.id, d.id), t("common.deleted"))),
      },
    ];
  };

  return (
    <>
      <div style={{ marginBottom: 12 }}>
        <ListToolbar
          extra={
            selected.length > 0 &&
            ds.can_write && (
              <>
                <span style={{ color: "var(--fg-3)", fontSize: 13 }}>{t("dataset.selected", { count: selected.length })}</span>
                <Button onClick={() => void batch("enable", t("common.enabled"))}>{t("common.enable")}</Button>
                <Button onClick={() => void batch("disable", t("common.disabled"))}>{t("common.disable")}</Button>
                <Button
                  danger
                  onClick={() => confirmDelete(t("dataset.confirmDeleteDocs", { count: selected.length }), () => batch("delete", t("common.deleted")))}
                >
                  {t("common.delete")}
                </Button>
              </>
            )
          }
        >
          <SearchInput placeholder={t("dataset.searchDocs")} value={typed} onChange={setTyped} />
          <Select
            allowClear
            placeholder={t("common.allStatuses")}
            style={{ width: 140 }}
            value={status}
            onChange={setStatus}
            options={[
              { value: "available", label: t("dataset.active") },
              { value: "disabled", label: t("common.disabled") },
              { value: "archived", label: t("agent.archived") },
              { value: "error", label: t("common.failed") },
            ]}
          />
        </ListToolbar>
      </div>
      <DataTable<KbDocument>
        rowKey="id"
        loading={docs.isPending}
        error={docs.error}
        onRetry={() => void docs.refetch()}
        dataSource={docs.data?.data}
        empty={keyword || status ? t("dataset.noDocMatch") : t("dataset.noDocs")}
        rowSelection={ds.can_write ? { selectedRowKeys: selected, onChange: (k) => setSelected(k as string[]) } : undefined}
        pagination={pagination(docs.data?.total)}
        columns={[
          {
            title: t("common.name"),
            render: (_, d) => (
              <Link href={`/knowledge/${ds.id}/documents/${d.id}`}>
                <Icon name="file" size={14} /> {d.name}
              </Link>
            ),
          },
          { title: t("dataset.wordCount"), width: 90, render: (_, d) => d.word_count.toLocaleString() },
          {
            title: t("dataset.segments"),
            width: 110,
            render: (_, d) =>
              d.indexing_status === "completed" || !d.segment_count
                ? d.segment_count
                : `${d.completed_segments}/${d.segment_count}`,
          },
          {
            title: t("common.status"),
            width: 200,
            render: (_, d) => (
              <Space size={4} wrap>
                <Tag color={STATUS_LABEL[d.indexing_status].color} title={d.error ?? undefined}>
                  {STATUS_LABEL[d.indexing_status].label}
                </Tag>
                {d.archived && <Tag>{t("agent.archived")}</Tag>}
                {!d.is_current && <Tag>{t("dataset.superseded")}</Tag>}
                {parseWarnings(d).length > 0 && (
                  <Tag color="warning" title={parseWarnings(d).join("\n")}>
                    {t("dataset.parseWarning")}
                  </Tag>
                )}
              </Space>
            ),
          },
          {
            title: t("dataset.enabledColumn"),
            width: 80,
            render: (_, d) => (
              <Switch
                size="small"
                checked={d.enabled}
                disabled={!ds.can_write}
                onChange={(on) => run(() => kbApi.docsStatus(ds.id, on ? "enable" : "disable", [d.id]))}
              />
            ),
          },
          { title: t("dataset.uploadedAt"), width: 110, render: (_, d) => relativeTime(d.created_at) },
          ...(ds.can_write
            ? [{ title: t("common.actions"), width: 150, render: (_: unknown, d: KbDocument) => <RowActions items={actions(d)} /> }]
            : []),
        ]}
      />
      {redo && <UploadDrawer ds={ds} redo={redo} open onClose={() => setRedo(undefined)} />}
    </>
  );
}

function UploadDrawer({
  ds,
  open,
  redo,
  onClose,
}: {
  ds: Dataset;
  open: boolean;
  redo?: KbDocument;
  onClose: () => void;
}) {
  const { message, modal } = App.useApp();
  const meta = useKbMeta();
  const [files, setFiles] = useState<File[]>([]);
  const [mode, setMode] = useState<"automatic" | "custom">("automatic");
  const [rules, setRules] = useState<ProcessRules>();
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof kbApi.estimate>>>();
  const [busy, setBusy] = useState(false);
  const upload = useKbMutation(({ form }: { form: FormData }) => kbApi.upload(ds.id, form));
  const supersede = useKbMutation((hints: VersionHint[]) =>
    kbApi.supersede(ds.id, hints.map((h) => ({ document_id: h.document_id, older: h.older.map((o) => o.id) }))),
  );
  const resegment = useKbMutation((rule: ProcessRuleIn) => kbApi.resegment(ds.id, redo!.id, rule));
  const hierarchical = ds.doc_form === "hierarchical_model";
  const effective: ProcessRules | undefined =
    rules ??
    (hierarchical
      ? meta.data?.hierarchical_default_rules
      : meta.data && {
          pre_processing_rules: meta.data.automatic_rules.pre_processing_rules,
          segmentation: { separator: "\n\n", max_tokens: 800, chunk_overlap: 50 },
        });

  function processRule(): ProcessRuleIn {
    if (mode === "automatic") return { mode: hierarchical ? "hierarchical" : "automatic" };
    return { mode: hierarchical ? "hierarchical" : "custom", rules: effective };
  }

  async function doPreview() {
    if (!files[0]) return message.warning(t("dataset.pickFilesFirst"));
    const form = new FormData();
    form.append("file", files[0]);
    form.append("doc_form", ds.doc_form);
    form.append("process_rule", JSON.stringify(processRule()));
    setBusy(true);
    try {
      setPreview(await kbApi.estimate(form));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  function warnDuplicates(hints: DuplicateHint[]) {
    modal.warning({
      title: t("dataset.duplicates"),
      width: 520,
      content: (
        <div>
          {hints.map((h) => (
            <p key={h.document_id} style={{ margin: "6px 0" }}>
              {t("dataset.sameAs", { name: h.document_name, others: h.same_as.map((o) => t("workspace.quotedName", { name: o.name })).join(t("common.listSeparator")) })}
            </p>
          ))}
          <p style={{ color: "var(--text-3)", marginBottom: 0 }}>
            {t("dataset.duplicatesNote")}
          </p>
        </div>
      ),
    });
  }

  function askSupersede(hints: VersionHint[]) {
    modal.confirm({
      title: t("dataset.newVersions"),
      width: 520,
      content: (
        <div>
          {hints.map((h) => (
            <p key={h.document_id} style={{ margin: "6px 0" }}>
              {t("dataset.replaces", { name: h.document_name, older: h.older.map((o) => t("workspace.quotedName", { name: o.name })).join(t("common.listSeparator")) })}
            </p>
          ))}
          <p style={{ color: "var(--text-3)", marginBottom: 0 }}>
            {t("dataset.newVersionsNote")}
          </p>
        </div>
      ),
      okText: t("dataset.markNewVersion"),
      cancelText: t("dataset.notNewVersion"),
      onOk: async () => {
        try {
          await supersede.mutateAsync(hints);
          message.success(t("dataset.markedNewVersion"));
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  }

  async function submit() {
    try {
      if (redo) {
        await resegment.mutateAsync(processRule());
        message.success(t("dataset.resegmentStarted"));
      } else {
        if (!files.length) return message.warning(t("dataset.pickFilesFirst"));
        const form = new FormData();
        files.forEach((f) => form.append("files", f, pathOf(f)));
        form.append("doc_form", ds.doc_form);
        form.append("process_rule", JSON.stringify(processRule()));
        const out = await upload.mutateAsync({ form });
        message.success(t("dataset.docsSubmitted", { count: files.length }));
        if (out.duplicate_hints?.length) warnDuplicates(out.duplicate_hints);
        if (out.version_hints?.length) askSupersede(out.version_hints);
      }
      setFiles([]);
      setPreview(undefined);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const seg = (key: "segmentation" | "subchunk_segmentation", label: string) => {
    const s = effective?.[key];
    if (!s) return null;
    const set = (patch: Partial<typeof s>) => setRules({ ...effective!, [key]: { ...s, ...patch } });
    return (
      <div style={{ display: "flex", gap: 12, marginBottom: 8 }}>
        <Form.Item label={t("dataset.separatorOf", { label })} style={{ flex: 1, marginBottom: 0 }} extra={t("dataset.newlineHint")}>
          <Input value={s.separator.replace(/\n/g, "\\n")} onChange={(e) => set({ separator: e.target.value.replace(/\\n/g, "\n") })} />
        </Form.Item>
        <Form.Item label={t("dataset.maxLengthOf", { label })} style={{ marginBottom: 0 }}>
          <InputNumber
            min={50}
            max={meta.data?.max_segmentation_length ?? 4000}
            value={s.max_tokens}
            onChange={(v) => set({ max_tokens: v ?? 500 })}
          />
        </Form.Item>
        <Form.Item label={t("dataset.overlap")} style={{ marginBottom: 0 }}>
          <InputNumber min={0} max={s.max_tokens - 1} value={s.chunk_overlap} onChange={(v) => set({ chunk_overlap: v ?? 0 })} />
        </Form.Item>
      </div>
    );
  };

  const sectionForm = () => {
    if (!effective) return null;
    const st = effective.structure ?? meta.data?.hierarchical_default_rules.structure;
    const child = effective.subchunk_segmentation;
    const setSt = (patch: Partial<StructureRule>) => setRules({ ...effective, structure: { ...st!, ...patch } });
    return (
      <>
        <div style={{ display: "flex", gap: 12, marginBottom: 8, flexWrap: "wrap" }}>
          <Form.Item label={t("dataset.howToSplit")} style={{ marginBottom: 0 }}>
            <Select
              style={{ width: 200 }}
              value={effective.parent_mode}
              onChange={(parent_mode) =>
                setRules({
                  ...effective,
                  parent_mode,
                  segmentation: effective.segmentation ?? meta.data?.hierarchical_default_rules.segmentation,
                  structure: st,
                })
              }
              options={[
                { value: "structure", label: t("dataset.byHeadings") },
                { value: "paragraph", label: t("dataset.byParagraph") },
                { value: "full_doc", label: t("dataset.wholeDoc") },
              ]}
            />
          </Form.Item>
          {effective.parent_mode === "structure" && st && (
            <>
              <Form.Item label={t("dataset.headingLevels")} style={{ marginBottom: 0 }} extra={t("dataset.headingLevelsHint")}>
                <InputNumber min={1} max={6} value={st.max_heading_level} onChange={(v) => setSt({ max_heading_level: v ?? 3 })} />
              </Form.Item>
              <Form.Item label={t("dataset.sectionMax")} style={{ marginBottom: 0 }} extra={t("dataset.sectionMaxHint")}>
                <InputNumber
                  min={100}
                  max={meta.data?.max_segmentation_length ?? 4000}
                  value={st.max_length}
                  onChange={(v) => setSt({ max_length: v ?? 3000 })}
                />
              </Form.Item>
            </>
          )}
        </div>
        {effective.parent_mode === "paragraph" && seg("segmentation", t("dataset.section"))}
        {child && (
          <Form.Item label={t("dataset.childMax")} extra={t("dataset.childMaxHint")}>
            <InputNumber
              min={50}
              max={meta.data?.max_segmentation_length ?? 4000}
              value={child.max_tokens}
              onChange={(v) => setRules({ ...effective, subchunk_segmentation: { ...child, max_tokens: v ?? 300 } })}
            />
          </Form.Item>
        )}
      </>
    );
  };

  const preRule = (id: string, label: string) => {
    const on = effective?.pre_processing_rules.find((r) => r.id === id)?.enabled ?? false;
    return (
      <Switch
        size="small"
        checked={on}
        onChange={(v) =>
          setRules({
            ...effective!,
            pre_processing_rules: [
              ...(effective?.pre_processing_rules ?? []).filter((r) => r.id !== id),
              { id, enabled: v },
            ],
          })
        }
        checkedChildren={label}
        unCheckedChildren={label}
      />
    );
  };

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={760}
      title={redo ? t("dataset.resegmentTitle", { name: redo.name }) : t("dataset.uploadTitle", { name: ds.name })}
      extra={
        <Space>
          {!redo && (
            <Button onClick={doPreview} loading={busy}>
              {t("dataset.previewSegments")}
            </Button>
          )}
          <Button type="primary" onClick={submit} loading={upload.isPending || resegment.isPending}>
            {t("dataset.start")}
          </Button>
        </Space>
      }
    >
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        {t("dataset.stepFiles")}
      </Typography.Title>
      {redo ? (
        <Typography.Text>
          <Icon name="file" size={14} /> {redo.name}
          <Typography.Text type="secondary"> {t("dataset.resegmentNote")}</Typography.Text>
        </Typography.Text>
      ) : (
        <>
        <Upload.Dragger
          multiple
          height={140}
          beforeUpload={(f) => {
            setFiles((prev) => (prev.some((x) => pathOf(x) === pathOf(f)) ? prev : [...prev, f]));
            return false;
          }}
          onRemove={(f) => setFiles((prev) => prev.filter((x) => pathOf(x) !== f.uid))}
          fileList={files.map((f) => ({ uid: pathOf(f), name: pathOf(f), status: "done" as const }))}
          accept={meta.data?.supported_extensions.map((e) => `.${e}`).join(",")}
        >
          <p style={{ margin: 0 }}>{t("dataset.dropFiles")}</p>
          <p style={{ margin: 0, fontSize: 12, color: "var(--fg-3)" }}>
            {t("dataset.fileRules", { types: meta.data?.supported_extensions.join(t("common.listSeparator")), size: Math.round((meta.data?.upload_max_bytes ?? 0) / 1024 / 1024) })}
          </p>
        </Upload.Dragger>
        <Upload
          directory
          showUploadList={false}
          beforeUpload={(f) => {
            const ext = f.name.split(".").pop()?.toLowerCase() ?? "";
            if (meta.data?.supported_extensions.includes(ext))
              setFiles((prev) => (prev.some((x) => pathOf(x) === pathOf(f)) ? prev : [...prev, f]));
            return false;
          }}
        >
          <Button size="small" type="link" icon={<Icon name="folder" size={14} />} style={{ paddingLeft: 0, marginTop: 6 }}>
            {t("dataset.pickFolder")}
          </Button>
        </Upload>
        </>
      )}

      <Typography.Title level={5} style={{ marginTop: 20 }}>
        {t("dataset.stepRules")}
      </Typography.Title>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12.5 }}>
        {t("dataset.formNote", { form: DOC_FORM_LABEL[ds.doc_form], effect: hierarchical ? t("dataset.sectionEffect") : t("dataset.paragraphEffect") })}
      </Typography.Paragraph>
      <Form layout="vertical">
        <Form.Item>
          <Radio.Group value={mode} onChange={(e) => (setMode(e.target.value), setRules(undefined), setPreview(undefined))}>
            <Space direction="vertical">
              <Radio value="automatic">
                <b>{t("dataset.auto")}</b>
                <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>
                  {t("dataset.autoHint")}
                </div>
              </Radio>
              <Radio value="custom">
                <b>{t("common.custom")}</b>
                <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{t("dataset.customHint")}</div>
              </Radio>
            </Space>
          </Radio.Group>
        </Form.Item>
        {mode === "custom" && effective && (
          <>
            {hierarchical ? sectionForm() : seg("segmentation", t("dataset.eachSegment"))}
            <Space style={{ marginTop: 8 }}>
              {preRule("remove_extra_spaces", t("dataset.trimSpaces"))}
              {preRule("remove_urls_emails", t("dataset.removeLinks"))}
            </Space>
          </>
        )}
      </Form>

      {!redo && (
        <Typography.Title level={5} style={{ marginTop: 20 }}>
          {t("dataset.stepPreview")}
          {preview && (
            <Typography.Text type="secondary" style={{ fontWeight: 400, fontSize: 13 }}>
              {t("dataset.previewCount", { total: preview.total_segments, unit: hierarchical ? t("dataset.unitSection") : t("dataset.unitSegment"), count: preview.preview.length })}
            </Typography.Text>
          )}
        </Typography.Title>
      )}
      {!redo && !preview && (
        <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
          {t("dataset.previewHint")}
        </Typography.Text>
      )}
      {preview?.preview.map((p, i) => (
        <div key={i} style={{ border: "1px solid var(--line)", borderRadius: 6, padding: 10, marginBottom: 8, fontSize: 13 }}>
          <div style={{ color: "var(--fg-3)", fontSize: 12, marginBottom: 4 }}>
            {t("dataset.segmentInfo", { i: i + 1, words: p.word_count, children: p.child_count != null ? t("dataset.childrenNote", { count: p.child_count }) : "" })}
          </div>
          {p.title_path?.length > 0 && <Tag color="blue" style={{ marginBottom: 4 }}>{pathLabel(p.title_path)}</Tag>}
          <div style={{ whiteSpace: "pre-wrap", maxHeight: 160, overflow: "auto" }}>{p.content}</div>
          {p.child_chunks && (
            <Space size={4} wrap style={{ marginTop: 6 }}>
              {p.child_chunks.map((c, j) => (
                <Tag key={j} style={{ whiteSpace: "normal" }}>
                  {c}
                </Tag>
              ))}
            </Space>
          )}
        </div>
      ))}
    </Drawer>
  );
}

function HitTestingTab({ ds }: { ds: Dataset }) {
  const { message } = App.useApp();
  const [query, setQuery] = useState("");
  const [cfg, setCfg] = useState<RetrievalConfig>(ds.retrieval_config);
  const [result, setResult] = useState<Awaited<ReturnType<typeof kbApi.hitTesting>>>();
  const hit = useKbMutation(() => kbApi.hitTesting(ds.id, query, cfg));
  const history = useQueries(ds.id);
  const [view, setView] = useState<"records" | "funnel">("records");
  const [opened, setOpened] = useState<string>();

  async function run() {
    if (!query.trim()) return;
    try {
      setView("records");
      setResult(await hit.mutateAsync(undefined));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <div style={{ display: "flex", gap: 24 }}>
      <div style={{ width: 380, flex: "none" }}>
        <Input.TextArea
          rows={4}
          placeholder={t("dataset.testPlaceholder")}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={2000}
        />
        <div style={{ margin: "12px 0" }}>
          <RetrievalForm value={cfg} onChange={setCfg} compact />
        </div>
        <Button type="primary" block onClick={run} loading={hit.isPending}>
          {t("dataset.test")}
        </Button>
        <Typography.Title level={5} style={{ marginTop: 20 }}>
          {t("dataset.recentSearches")}
        </Typography.Title>
        {(history.data?.data ?? []).map((q) => (
          <div
            key={q.id}
            style={{ fontSize: 13, padding: "6px 0", borderBottom: "1px solid var(--line)", cursor: "pointer" }}
            onClick={() => setQuery(q.query)}
          >
            <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{q.query}</div>
            <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
              {t("dataset.searchRecord", { source: q.source, hits: q.hits, time: relativeTime(q.created_at) })}
              {q.retrieval_id && (
                <a
                  style={{ marginLeft: 8 }}
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpened(q.retrieval_id ?? undefined);
                  }}
                >
                  {t("dataset.searchProcess")}
                </a>
              )}
            </div>
          </div>
        ))}
        <Drawer title={t("dataset.searchProcess")} width="min(1100px, 90vw)" open={!!opened} onClose={() => setOpened(undefined)} destroyOnHidden>
          {opened && <RetrievalFunnel id={opened} />}
        </Drawer>
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        {result && (
          <Segmented
            size="small"
            style={{ marginBottom: 8 }}
            value={view}
            onChange={(v) => setView(v as "records" | "funnel")}
            options={[
              { label: t("dataset.searchResults"), value: "records" },
              { label: t("dataset.searchProcess"), value: "funnel" },
            ]}
          />
        )}
        {!result ? (
          <Empty description={t("dataset.resultsHere")} style={{ marginTop: 60 }} />
        ) : view === "funnel" ? (
          <RetrievalFunnel id={result.retrieval_id} />
        ) : !result.records.length ? (
          <Empty description={t("dataset.noHits")} style={{ marginTop: 60 }} />
        ) : (
          <>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("dataset.hitCount", { count: result.records.length, ms: result.elapsed_ms })}
            </Typography.Text>
            {result.records.map((r) => (
              <div key={r.segment_uuid} style={{ border: "1px solid var(--line)", borderRadius: 6, padding: 12, margin: "8px 0" }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--fg-3)" }}>
                  <span>
                    {t("dataset.segmentOf", { document: r.document_name, position: r.position })}
                    {r.title_path?.length > 0 && <Tag color="blue" style={{ marginLeft: 8 }}>{pathLabel(r.title_path)}</Tag>}
                  </span>
                  <Tag color="blue">{r.score.toFixed(3)}</Tag>
                </div>
                <div style={{ whiteSpace: "pre-wrap", fontSize: 13, marginTop: 6 }}>{r.content}</div>
                {r.child_chunks.length > 0 && (
                  <div style={{ marginTop: 8, fontSize: 12 }}>
                    {t("dataset.matchedChunks")}
                    {r.child_chunks.map((c, i) => (
                      <Tag key={i} color="geekblue" style={{ whiteSpace: "normal", marginTop: 4 }}>
                        {c.score.toFixed(3)} · {c.content}
                      </Tag>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </>
        )}
      </div>
    </div>
  );
}

function RetrievalForm({
  value,
  onChange,
  compact,
  hideTopK,
}: {
  value: RetrievalConfig;
  onChange: (v: RetrievalConfig) => void;
  compact?: boolean;
  hideTopK?: boolean;
}) {
  const meta = useKbMeta();
  const set = (patch: Partial<RetrievalConfig>) => onChange({ ...value, ...patch });
  const hybrid = value.search_method === "hybrid_search";
  const rerank = hybrid || value.reranking_enable;
  const vw = value.weights.vector_setting.vector_weight;
  return (
    <Form layout="vertical" size={compact ? "small" : "middle"}>
      <Form.Item label={t("dataset.searchMethod")} style={{ marginBottom: 8 }}>
        <Radio.Group
          value={value.search_method}
          onChange={(e) => set({ search_method: e.target.value })}
          options={Object.entries(METHOD_LABEL).map(([v, label]) => ({ value: v, label }))}
        />
      </Form.Item>
      <Space wrap>
        {!hideTopK && (
          <Form.Item label="Top K" style={{ marginBottom: 8 }}>
            <InputNumber min={1} max={20} value={value.top_k} onChange={(v) => set({ top_k: v ?? 4 })} />
          </Form.Item>
        )}
        <Form.Item label={t("dataset.scoreThreshold")} style={{ marginBottom: 8 }}>
          <Space>
            <Switch
              size="small"
              checked={value.score_threshold_enabled}
              onChange={(v) => set({ score_threshold_enabled: v })}
            />
            <InputNumber
              min={0}
              max={1}
              step={0.05}
              disabled={!value.score_threshold_enabled}
              value={value.score_threshold}
              onChange={(v) => set({ score_threshold: v ?? 0.5 })}
            />
          </Space>
        </Form.Item>
      </Space>
      <Form.Item label={hybrid ? t("dataset.rerankRequired") : t("dataset.rerank")} style={{ marginBottom: 8 }}>
        <Space direction="vertical" style={{ width: "100%" }}>
          {!hybrid && (
            <Switch size="small" checked={value.reranking_enable} onChange={(v) => set({ reranking_enable: v })} />
          )}
          {rerank && (
            <Radio.Group
              value={value.reranking_mode}
              onChange={(e) =>
                set({
                  reranking_mode: e.target.value,
                  reranking_model:
                    e.target.value === "reranking_model" && !value.reranking_model.model
                      ? meta.data?.rerank_models[0] ?? value.reranking_model
                      : value.reranking_model,
                })
              }
            >
              <Radio value="weighted_score">{t("dataset.weighted")}</Radio>
              <Radio value="reranking_model">{t("dataset.rerankModel")}</Radio>
            </Radio.Group>
          )}
          {rerank && value.reranking_mode === "weighted_score" && (
            <div>
              <div style={{ fontSize: 12, color: "var(--fg-3)" }}>
                {t("dataset.weights", { semantic: vw.toFixed(1), keyword: (1 - vw).toFixed(1) })}
              </div>
              <Slider
                min={0}
                max={1}
                step={0.1}
                value={vw}
                onChange={(v) =>
                  set({
                    weights: {
                      vector_setting: { vector_weight: Math.round(v * 10) / 10 },
                      keyword_setting: { keyword_weight: Math.round((1 - v) * 10) / 10 },
                    },
                  })
                }
              />
            </div>
          )}
          {rerank && value.reranking_mode === "reranking_model" && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("dataset.modelDownload", { model: value.reranking_model.model || meta.data?.rerank_models[0]?.model })}
            </Typography.Text>
          )}
        </Space>
      </Form.Item>
    </Form>
  );
}

function SettingsTab({ ds }: { ds: Dataset }) {
  const { message, modal } = App.useApp();
  const router = useRouter();
  const [form] = Form.useForm();
  const [cfg, setCfg] = useState<RetrievalConfig>(ds.retrieval_config);
  const [dirty, setDirty] = useState(false);
  useLeaveGuard(dirty);
  const sets = useKnowledgeSets();
  const save = useKbMutation((body: Record<string, unknown>) => kbApi.updateDataset(ds.id, body));
  const del = useKbMutation(() => kbApi.deleteDataset(ds.id));
  const readOnly = !ds.can_write;
  const movable = (sets.data?.data ?? []).filter((x) => x.can_manage || x.id === ds.set_id);

  async function submit() {
    const v = await form.validateFields();
    const body: Record<string, unknown> = { ...v, retrieval_config: cfg };
    if (v.visibility === ds.visibility) delete body.visibility;
    if (v.set_id === ds.set_id) delete body.set_id;
    try {
      await save.mutateAsync(body);
      setDirty(false);
      message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const confirmDelete = () =>
    modal.confirm({
      title: t("dataset.confirmDelete", { name: ds.name }),
      content: t("dataset.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () =>
        del.mutateAsync(undefined).then(
          () => router.replace(`/knowledge/sets/${ds.set_id}`),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <div style={{ maxWidth: 680 }}>
      <Form
        form={form}
        layout="vertical"
        disabled={readOnly}
        onValuesChange={() => setDirty(true)}
        initialValues={{
          name: ds.name,
          description: ds.description,
          icon: ds.icon,
          visibility: ds.visibility,
          set_id: ds.set_id,
        }}
      >
        <div style={{ display: "flex", gap: 12 }}>
          <Form.Item name="icon" label={t("dataset.icon")} style={{ width: 80 }}>
            <Input maxLength={4} />
          </Form.Item>
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true }]} style={{ flex: 1 }}>
            <Input maxLength={255} />
          </Form.Item>
        </div>
        <Form.Item
          name="description"
          label={t("dataset.intro")}
          extra={t("dataset.introHint")}
        >
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
        <Form.Item
          name="visibility"
          label={t("service.visibility")}
          extra={ds.can_admin ? undefined : t("dataset.ownerOnly")}
        >
          <Radio.Group disabled={!ds.can_admin}>
            <Space direction="vertical">
              <Radio value={"public" satisfies Visibility}>{t("dataset.publicOption")}</Radio>
              <Radio value={"private" satisfies Visibility}>
                {t("dataset.privateOption")}
              </Radio>
            </Space>
          </Radio.Group>
        </Form.Item>
        <Form.Item label={t("dataset.citation")} extra={t("dataset.citationFixed")}>
          <b>{DOC_FORM_LABEL[ds.doc_form]}</b>
          {ds.doc_form === "hierarchical_model" && <span style={{ color: "var(--fg-3)" }}>{t("dataset.parentChild")}</span>}
        </Form.Item>
        <Form.Item
          name="set_id"
          label={t("dataset.collection")}
          extra={t("dataset.collectionHint")}
        >
          <Select
            style={{ width: 320 }}
            disabled={!ds.can_admin}
            loading={sets.isPending}
            options={movable.map((x) => ({ value: x.id, label: `${x.icon} ${x.name}` }))}
          />
        </Form.Item>
        <Form.Item label={t("dataset.vectorModel")} extra={t("dataset.vectorModelHint")}>
          <Input value={ds.embedding_model ?? ""} disabled />
        </Form.Item>
      </Form>
      <Typography.Title level={5}>{t("dataset.searchSettings")}</Typography.Title>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12.5 }}>
        {t("dataset.searchSettingsHint")}
      </Typography.Paragraph>
      <RetrievalForm
        value={cfg}
        onChange={(v) => {
          setCfg(v);
          setDirty(true);
        }}
        hideTopK
      />
      <Space style={{ marginTop: 12 }}>
        <Button type="primary" onClick={submit} loading={save.isPending} disabled={readOnly}>
          {t("common.save")}
        </Button>
        {ds.can_admin && (
          <Button danger onClick={confirmDelete}>
            {t("dataset.delete")}
          </Button>
        )}
      </Space>
    </div>
  );
}

function pathOf(f: File): string {
  return f.webkitRelativePath || f.name;
}
