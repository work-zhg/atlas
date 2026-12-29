"use client";

import {
  EmptyState,
  errorText,
  Icon,
  ListToolbar,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import {
  Alert,
  App,
  Button,
  Collapse,
  Descriptions,
  Input,
  Modal,
  Pagination,
  Skeleton,
  Space,
  Switch,
  Tag,
  Typography,
} from "antd";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { t } from "@/i18n";
import { PageFrame } from "@/components/PageFrame";
import { relativeTime } from "@/lib/format";

import {
  type KbDocumentDetail,
  type Segment,
  STATUS_LABEL,
  downloadOriginal,
  kbApi,
  parseWarnings,
  pathLabel,
  useDataset,
  useKbDocument,
  useKbMutation,
  useSegments,
} from "./api";

export function DocumentPage({ datasetId, documentId }: { datasetId: string; documentId: string }) {
  const { message, modal } = App.useApp();
  const ds = useDataset(datasetId);
  const doc = useKbDocument(datasetId, documentId);
  const [typed, setTyped] = useState("");
  const keyword = useDebounced(typed.trim(), 300) || undefined;
  const { page, pagination } = usePaging(keyword);
  const segs = useSegments(datasetId, documentId, { page, keyword });
  const [editing, setEditing] = useState<Segment | "new">();
  const [text, setText] = useState("");
  const act = useKbMutation(async (fn: () => Promise<unknown>) => fn());
  const canWrite = !!ds.data?.can_write && doc.data?.indexing_status === "completed";
  const router = useRouter();
  const pickRef = useRef<HTMLInputElement>(null);
  const [replacing, setReplacing] = useState(false);
  const replace = async (file: File) => {
    setReplacing(true);
    try {
      const form = new FormData();
      form.append("files", file);
      form.append("supersedes", documentId);
      const pr = doc.data?.process_rule;
      if (pr) form.append("process_rule", JSON.stringify({ mode: pr.mode, rules: pr.rules }));
      if (doc.data) form.append("doc_form", doc.data.doc_form);
      const out = await kbApi.upload(datasetId, form);
      message.success(t("document.newVersionUploaded"));
      const next = out.documents[0];
      if (next) router.push(`/knowledge/${datasetId}/documents/${next.id}`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setReplacing(false);
    }
  };

  async function run(fn: () => Promise<unknown>, ok?: string) {
    try {
      await act.mutateAsync(fn);
      if (ok) message.success(ok);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  }

  const confirmDelete = (s: Segment) =>
    modal.confirm({
      title: t("document.confirmDeleteSegment", { position: s.position }),
      content: t("document.deleteSegmentNote"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => run(() => kbApi.deleteSegment(datasetId, documentId, s.id), t("common.deleted")),
    });

  if (doc.error) return <Alert type="error" showIcon message={errorText(doc.error)} style={{ margin: 24 }} />;
  const d = doc.data;

  return (
    <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
      <PageFrame
        head={
          <>
            <PageHead
              back={`/knowledge/${datasetId}`}
              title={d?.name}
              sub={ds.data && t("document.datasetNamed", { name: ds.data.name })}
              extra={
                <>
                  {d?.data_source_type === "upload_file" && (
                    <Button
                      icon={<Icon name="download" size={14} />}
                      onClick={() => void downloadOriginal(datasetId, documentId, d.data_source_info.filename ?? d.name).catch((e: Error) => message.error(errorText(e)))}
                    >
                      {t("document.download")}
                    </Button>
                  )}
                  {canWrite && (
                    <>
                      <Button icon={<Icon name="upload" size={14} />} loading={replacing} onClick={() => pickRef.current?.click()}>
                        {t("document.uploadVersion")}
                      </Button>
                      <input
                        ref={pickRef}
                        type="file"
                        hidden
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          e.target.value = "";
                          if (f) void replace(f);
                        }}
                      />
                      <Button onClick={() => (setEditing("new"), setText(""))} type="primary">
                        {t("document.addSegment")}
                      </Button>
                    </>
                  )}
                </>
              }
            />
            <ListToolbar>
              <SearchInput placeholder={t("document.searchSegments")} value={typed} onChange={setTyped} />
            </ListToolbar>
          </>
        }
      >
        {d && d.indexing_status !== "completed" && (
          <Alert
            type={d.indexing_status === "error" ? "error" : "info"}
            showIcon
            style={{ marginBottom: 12 }}
            message={t("document.state", { status: STATUS_LABEL[d.indexing_status].label, error: d.error ? t("document.stateError", { error: d.error }) : "" })}
            description={d.indexing_status === "error" ? undefined : t("document.editAfterProcessing")}
          />
        )}
        {segs.error ? (
          <Alert type="error" showIcon message={t("document.segmentsFailed")} description={errorText(segs.error)} />
        ) : segs.isPending ? (
          <Skeleton active paragraph={{ rows: 6 }} />
        ) : !segs.data.data.length ? (
          <EmptyState>{keyword ? t("document.noSegmentMatch") : t("document.noSegments")}</EmptyState>
        ) : (
          segs.data.data.map((s) => (
            <div
              key={s.id}
              style={{
                border: "1px solid var(--line)",
                borderRadius: 6,
                padding: 12,
                marginBottom: 10,
                opacity: s.enabled ? 1 : 0.55,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--fg-3)" }}>
                <span>
                  {t("document.segmentInfo", { position: s.position, words: s.word_count, hits: s.hit_count, status: s.status !== "completed" ? ` · ${s.status}` : "" })}
                </span>
                <Space size={4}>
                  <Switch
                    size="small"
                    checked={s.enabled}
                    disabled={!canWrite}
                    onChange={(on) => run(() => kbApi.updateSegment(datasetId, documentId, s.id, { enabled: on }))}
                  />
                  {canWrite && (
                    <RowActions
                      items={[
                        { key: "edit", label: t("common.edit"), primary: true, onClick: () => (setEditing(s), setText(s.content)) },
                        { key: "delete", label: t("common.delete"), danger: true, onClick: () => confirmDelete(s) },
                      ]}
                    />
                  )}
                </Space>
              </div>
              {s.title_path?.length > 0 && (
                <Tag color="blue" style={{ marginTop: 6 }}>
                  {pathLabel(s.title_path)}
                </Tag>
              )}
              <div style={{ whiteSpace: "pre-wrap", fontSize: 13, marginTop: 6 }}>{s.content}</div>
              {s.child_chunks && s.child_chunks.length > 0 && (
                <Space size={4} wrap style={{ marginTop: 8 }}>
                  {s.child_chunks.map((c) => (
                    <Tag key={c.id} style={{ whiteSpace: "normal" }} title={t("document.chunkNumber", { position: c.position })}>
                      {c.content}
                    </Tag>
                  ))}
                </Space>
              )}
            </div>
          ))
        )}
        <Pagination {...pagination(segs.data?.total ?? 0)} style={{ marginTop: 12 }} />
      </PageFrame>

      <div style={{ width: 300, flex: "none", borderLeft: "1px solid var(--line)", padding: 20, overflow: "auto" }}>
        <Typography.Title level={5}>{t("document.info")}</Typography.Title>
        {d && (
          <Descriptions column={1} size="small">
            <Descriptions.Item label={t("common.status")}>
              <Tag color={STATUS_LABEL[d.indexing_status].color}>{STATUS_LABEL[d.indexing_status].label}</Tag>
            </Descriptions.Item>
            {parseWarnings(d).length > 0 && (
              <Descriptions.Item label={t("dataset.parseWarning")}>
                <Alert
                  type="warning"
                  showIcon={false}
                  message={
                    <Space direction="vertical" size={2}>
                      {parseWarnings(d).map((w) => (
                        <span key={w}>{w}</span>
                      ))}
                      <Typography.Text type="secondary">{t("document.warningNote")}</Typography.Text>
                    </Space>
                  }
                />
              </Descriptions.Item>
            )}
            <Descriptions.Item label={t("dataset.wordCount")}>{d.word_count.toLocaleString()}</Descriptions.Item>
            <Descriptions.Item label={t("dataset.segments")}>{d.segment_count}</Descriptions.Item>
            <Descriptions.Item label={t("common.size")}>{((d.data_source_info.size ?? 0) / 1024).toFixed(1)} KB</Descriptions.Item>
            <Descriptions.Item label={t("common.upload")}>{relativeTime(d.created_at)}</Descriptions.Item>
            {d.citations && (
              <Descriptions.Item label={t("document.cited")}>
                {d.citations.days ? t("document.lastDays", { days: d.citations.days }) : ""}
                {t("document.times", { count: d.citations.count })}
              </Descriptions.Item>
            )}
          </Descriptions>
        )}
        {d && (
          <Collapse
            ghost
            size="small"
            style={{ marginTop: 8, marginInline: -16 }}
            items={[{ key: "rule", label: t("document.segmentSettings"), children: <SegmentRule d={d} /> }]}
          />
        )}
      </div>

      <Modal
        open={!!editing}
        title={editing === "new" ? t("document.addSegment") : t("document.editSegment", { position: (editing as Segment | undefined)?.position ?? "" })}
        onCancel={() => setEditing(undefined)}
        confirmLoading={act.isPending}
        width={680}
        onOk={async () => {
          const ok =
            editing === "new"
              ? await run(() => kbApi.createSegment(datasetId, documentId, text), t("service.added"))
              : await run(() => kbApi.updateSegment(datasetId, documentId, (editing as Segment).id, { content: text }), t("common.saved"));
          if (ok) setEditing(undefined);
        }}
      >
        {d?.doc_form === "hierarchical_model" && (
          <Alert type="info" showIcon style={{ marginBottom: 8 }} message={t("document.editSegmentNote")} />
        )}
        <Input.TextArea rows={12} value={text} onChange={(e) => setText(e.target.value)} />
      </Modal>
    </div>
  );
}

function SegmentRule({ d }: { d: KbDocumentDetail }) {
  const rules = d.process_rule?.rules;
  return (
    <Descriptions column={1} size="small">
      <Descriptions.Item label={t("document.rules")}>
        {d.process_rule?.mode === "automatic"
          ? t("document.ruleAuto")
          : d.process_rule?.mode === "structure" || rules?.parent_mode === "structure"
            ? d.process_rule?.mode === "hierarchical"
              ? t("document.ruleParentHeadings")
              : t("document.ruleHeadings")
            : d.process_rule?.mode === "hierarchical"
              ? t("document.ruleParentChild")
              : t("common.custom")}
      </Descriptions.Item>
      {rules?.structure && (
        <Descriptions.Item label={t("document.headingLevels")}>
          {t("document.headingRule", { level: rules.structure.max_heading_level, length: rules.structure.max_length })}
        </Descriptions.Item>
      )}
      {rules?.segmentation && (
        <Descriptions.Item label={rules.parent_mode ? t("document.parentBlock") : t("dataset.segments")}>
          {t("document.lengthAndOverlap", { length: rules.segmentation.max_tokens, overlap: rules.segmentation.chunk_overlap })}
        </Descriptions.Item>
      )}
      {rules?.parent_mode === "full_doc" && <Descriptions.Item label={t("document.parentBlock")}>{t("document.fullText")}</Descriptions.Item>}
      {rules?.subchunk_segmentation && (
        <Descriptions.Item label={t("document.childChunk")}>{t("document.length", { length: rules.subchunk_segmentation.max_tokens })}</Descriptions.Item>
      )}
      <Descriptions.Item label={t("document.processingTime")}>{d.indexing_latency != null ? `${d.indexing_latency}s` : "—"}</Descriptions.Item>
    </Descriptions>
  );
}
