"use client";

import { App, Button, Form, Input, Modal, Select, Skeleton, Tag, Typography } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { PageFrame } from "@/components/PageFrame";
import styles from "@/features/agents/agents.module.css";
import { relativeTime } from "@/lib/format";
import {
  CardGrid,
  CountFilter,
  DataTable,
  EmptyState,
  ErrorBox,
  errorText,
  Icon,
  ItemCard,
  ListToolbar,
  PageHead,
  Rich,
  SearchInput,
  useDebounced,
} from "@atlas/ui";
import { byName } from "@atlas/web-core";

import {
  type FoundDocument,
  type KnowledgeSet,
  kbApi,
  useDocumentSearch,
  useKbMutation,
  useKnowledgeSets,
  useWritableDatasets,
} from "./api";

type Scope = "all" | "mine" | "shared";
type Sort = "updated" | "name" | "docs";

export function KnowledgeListPage() {
  const [keyword, setKeyword] = useState("");
  const [scope, setScope] = useState<Scope>("all");
  const [sort, setSort] = useState<Sort>("updated");
  const [creating, setCreating] = useState(false);
  const [uploadPick, setUploadPick] = useState(false);
  const { data, isPending, isLoadingError, error, refetch } = useKnowledgeSets();
  const query = useDebounced(keyword.trim(), 300);
  const found = useDocumentSearch(query);
  const docs = query ? (found.data?.data ?? []) : [];

  const list = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    const rows = (data?.data ?? []).filter(
      (s) =>
        (scope === "all" || (scope === "mine") === s.can_manage) &&
        (!kw || `${s.name} ${s.description}`.toLowerCase().includes(kw)),
    );
    const by: Record<Sort, (a: KnowledgeSet, b: KnowledgeSet) => number> = {
      updated: (a, b) => b.updated_at.localeCompare(a.updated_at),
      name: (a, b) => byName(a.name, b.name),
      docs: (a, b) => b.document_count - a.document_count,
    };
    return [...rows].sort(by[sort]);
  }, [data, keyword, scope, sort]);

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={t("nav.knowledge")}
            sub={t("knowledgeSet.intro")}
            extra={
              <>
                <Button icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
                  {t("knowledgeSet.new")}
                </Button>
                <Button type="primary" icon={<Icon name="upload" size={14} />} onClick={() => setUploadPick(true)}>
                  {t("dataset.uploadDocs")}
                </Button>
              </>
            }
          />
          <ListToolbar
            extra={
              <Select
                style={{ width: 150 }}
                value={sort}
                onChange={setSort}
                options={[
                  { value: "updated", label: t("agent.sortRecentlyUpdated") },
                  { value: "name", label: t("common.name") },
                  { value: "docs", label: t("knowledgeSet.docCount") },
                ]}
              />
            }
          >
            <SearchInput value={keyword} onChange={setKeyword} placeholder={t("knowledgeSet.search")} />
            <CountFilter<Scope>
              value={scope}
              onChange={setScope}
              options={[
                { value: "all", label: t("common.all"), count: data?.data.length },
                { value: "mine", label: t("knowledgeSet.maintained"), count: data?.data.filter((s) => s.can_manage).length },
                { value: "shared", label: t("knowledgeSet.readable"), count: data?.data.filter((s) => !s.can_manage).length },
              ]}
            />
          </ListToolbar>
        </>
      }
    >
      {uploadPick && <UploadTargetModal sets={data?.data ?? []} onClose={() => setUploadPick(false)} />}
      <ErrorBox error={error} onRetry={() => void refetch()} />
      {isPending ? (
        <Skeleton active />
      ) : isLoadingError && docs.length === 0 ? null : list.length === 0 && docs.length === 0 ? (
        <EmptyState
          action={
            !keyword && (
              <Button type="primary" onClick={() => setCreating(true)}>
                {t("knowledgeSet.new")}
              </Button>
            )
          }
        >
          {keyword ? (found.isFetching ? t("knowledgeSet.searching") : t("agent.noMatch")) : t("knowledgeSet.empty")}
        </EmptyState>
      ) : (
        <CardGrid>
          {list.map((s) => (
            <ItemCard
              key={s.id}
              href={`/knowledge/sets/${s.id}`}
              icon={
                <span className={styles.avatar} style={{ background: "var(--primary-soft)", fontSize: 20 }}>
                  {s.icon}
                </span>
              }
              title={s.name}
              tags={s.can_manage && <Tag color="blue">{t("knowledgeSet.iMaintain")}</Tag>}
              sub={maintainerLine(s)}
              desc={s.description || <span style={{ color: "var(--warning)" }}>{NO_DESCRIPTION}</span>}
              foot={
                <>
                  <Icon name="book" size={13} />
                  {t("knowledgeSet.summary", { bases: s.dataset_count, docs: s.document_count })}
                </>
              }
              actions={<span>{t("knowledgeSet.updated", { time: relativeTime(s.updated_at) })}</span>}
            />
          ))}
        </CardGrid>
      )}
      {!isPending && docs.length > 0 && <FoundDocuments docs={docs} total={found.data?.total ?? docs.length} />}
      <CreateSetModal open={creating} onClose={() => setCreating(false)} />
    </PageFrame>
  );
}

function FoundDocuments({ docs, total }: { docs: FoundDocument[]; total: number }) {
  return (
    <section style={{ marginTop: 24 }}>
      <Typography.Title level={5} style={{ marginBottom: 8 }}>
        {t("knowledgeSet.docsByName", { count: total })}
      </Typography.Title>
      <DataTable<FoundDocument>
        rowKey="id"
        dataSource={docs}
        columns={[
          {
            title: t("common.name"),
            render: (_, d) => (
              <Link href={`/knowledge/${d.dataset_id}/documents/${d.id}`}>
                <Icon name="file" size={14} /> {d.name}
              </Link>
            ),
          },
          {
            title: t("knowledgeSet.inDataset"),
            width: 220,
            render: (_, d) => <Link href={`/knowledge/${d.dataset_id}`}>{d.dataset_name}</Link>,
          },
          { title: t("common.upload"), width: 120, render: (_, d) => relativeTime(d.created_at) },
        ]}
      />
      {total > docs.length && (
        <Typography.Text type="secondary" style={{ display: "block", marginTop: 8 }}>
          {t("knowledgeSet.docsTruncated", { count: docs.length })}
        </Typography.Text>
      )}
    </section>
  );
}

export const NO_DESCRIPTION = t("knowledgeSet.noIntro");

export function maintainerLine(s: KnowledgeSet): string {
  const names = s.maintainers.map((m) => m.name);
  return names.length ? t("knowledgeSet.maintainedBy", { names: names.slice(0, 3).join(t("common.listSeparator")), more: names.length > 3 ? t("knowledgeSet.andOthers") : "" }) : "";
}

function CreateSetModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const create = useKbMutation(kbApi.createSet);

  async function submit() {
    const v = await form.validateFields();
    try {
      const s = await create.mutateAsync(v);
      form.resetFields();
      onClose();
      router.push(`/knowledge/sets/${s.id}`);
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <Modal open={open} title={t("knowledgeSet.new")} onOk={submit} onCancel={onClose} confirmLoading={create.isPending} destroyOnHidden width={560}>
      <Form form={form} layout="vertical" initialValues={{ icon: "📁" }}>
        <div style={{ display: "flex", gap: 12 }}>
          <Form.Item name="icon" label={t("dataset.icon")} style={{ width: 80 }}>
            <Input maxLength={4} />
          </Form.Item>
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true, message: t("mcp.nameRequired") }]} style={{ flex: 1 }}>
            <Input maxLength={40} placeholder={t("knowledgeSet.nameExample")} />
          </Form.Item>
        </div>
        <Form.Item name="description" label={<DescriptionLabel />} extra={DESCRIPTION_HELP}>
          <Input.TextArea rows={3} maxLength={200} showCount placeholder={t("knowledgeSet.introRequired")} />
        </Form.Item>
        <Typography.Text type="secondary" style={{ fontSize: 12.5 }}>
          {t("knowledgeSet.createHint")}
        </Typography.Text>
      </Form>
    </Modal>
  );
}

export const DESCRIPTION_HELP = <div style={{ paddingRight: 56 }}>{t("knowledgeSet.introHint")}</div>;

export function DescriptionLabel() {
  return (
    <span>
      <Rich>{t.rich("knowledgeSet.introLabel", { tag: (said) => <Tag color="gold" style={{ marginLeft: 4 }}>{said}</Tag> })}</Rich>
    </span>
  );
}

const LAST_UPLOAD = "atlas.kb.lastUpload";

function UploadTargetModal({ sets, onClose }: { sets: KnowledgeSet[]; onClose: () => void }) {
  const router = useRouter();
  const datasets = useWritableDatasets();
  const setName = Object.fromEntries(sets.map((s) => [s.id, s.name]));
  const [picked, setPicked] = useState<string | undefined>(() =>
    typeof window === "undefined" ? undefined : (localStorage.getItem(LAST_UPLOAD) ?? undefined),
  );
  const options = (datasets.data ?? []).map((d) => ({ value: d.id, label: `${setName[d.set_id] ?? t("nav.knowledge")} / ${d.name}` }));
  const value = options.some((o) => o.value === picked) ? picked : undefined;
  return (
    <Modal
      open
      title={t("dataset.uploadDocs")}
      okText={t("knowledgeSet.nextFiles")}
      cancelText={t("common.cancel")}
      okButtonProps={{ disabled: !value }}
      onCancel={onClose}
      onOk={() => {
        if (!value) return;
        localStorage.setItem(LAST_UPLOAD, value);
        router.push(`/knowledge/${value}?upload=1`);
      }}
    >
      <div style={{ marginBottom: 6, fontWeight: 600 }}>{t("knowledgeSet.whichDataset")}</div>
      <Select
        showSearch
        style={{ width: "100%" }}
        placeholder={datasets.isPending ? t("knowledgeSet.listingDatasets") : t("knowledgeSet.chooseDataset")}
        loading={datasets.isPending}
        value={value}
        onChange={setPicked}
        options={options}
        optionFilterProp="label"
        notFoundContent={datasets.isPending ? undefined : t("knowledgeSet.noUploadable")}
      />
    </Modal>
  );
}
