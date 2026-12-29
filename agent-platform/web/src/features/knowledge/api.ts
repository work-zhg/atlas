import type {
  DatasetBody,
  DatasetOut,
  DatasetPageOut,
  DocForm,
  DocumentFilter,
  DocumentOut,
  GrantBody,
  GrantPatch,
  LevelName,
  ProcessRules,
  RetrievalSettings,
  RuleMode,
  SearchMethod,
  SegmentBody,
  SetBody,
  StatusAction,
  SupersedePair,
  Visibility,
} from "@atlas/api-types/knowledge";
import { PAGE_SIZE } from "@atlas/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { t } from "@/i18n";
import { http, knowledgeHttp } from "@/lib/http";
import { saveFile } from "@atlas/web-core";

export type {
  ChildOut as ChildChunk,
  DatasetGrantsOut as KbGrants,
  DatasetOut as Dataset,
  DocForm,
  DocumentDetailOut as KbDocumentDetail,
  DocumentFilter,
  DocumentOut as KbDocument,
  DuplicateHint,
  FoundDocumentOut as FoundDocument,
  FunnelOut as RetrievalFunnel,
  FunnelRow,
  FunnelStage,
  FunnelStatus,
  GrantInfo as KbGrant,
  KnowledgeMetaOut as Meta,
  KnowledgeSetOut as KnowledgeSet,
  LevelName as KbLevel,
  ParseReportOut as ParseReport,
  ProcessRules,
  RetrievalSettings as RetrievalConfig,
  RetrievedSegmentOut as HitRecord,
  SearchMethod,
  SegmentationRule as Segmentation,
  SegmentOut as Segment,
  SetBody,
  StructureRule,
  VersionHint,
  Visibility,
} from "@atlas/api-types/knowledge";
export type { DirectoryDeptOut as DirDept, DirectoryUserOut as DirUser } from "@atlas/api-types/agent";

export function parseWarnings(d: Pick<DocumentOut, "parse_report">): string[] {
  return d.parse_report?.warnings ?? [];
}

const k = {
  meta: ["kb", "meta"] as const,
  sets: ["kb", "sets"] as const,
  set: (id: string) => ["kb", "set", id] as const,
  datasets: ["kb", "datasets"] as const,
  dataset: (id: string) => ["kb", "dataset", id] as const,
  documents: (id: string) => ["kb", "documents", id] as const,
  document: (ds: string, doc: string) => ["kb", "document", ds, doc] as const,
  segments: (ds: string, doc: string) => ["kb", "segments", ds, doc] as const,
  queries: (id: string) => ["kb", "queries", id] as const,
  retrieval: (id: string) => ["kb", "retrieval", id] as const,
};

export function useKbMeta() {
  return useQuery({ queryKey: k.meta, queryFn: () => knowledgeHttp.get("/v1/meta"), staleTime: 300_000 });
}

export function useKnowledgeSets() {
  return useQuery({
    queryKey: k.sets,
    queryFn: () => knowledgeHttp.get("/v1/knowledge-sets"),
  });
}

export function useKnowledgeSet(id: string) {
  return useQuery({
    queryKey: k.set(id),
    queryFn: () => knowledgeHttp.get(`/v1/knowledge-sets/${id}`),
    enabled: !!id,
  });
}

export function useDatasets(setId: string) {
  return useQuery({
    queryKey: [...k.datasets, setId],
    queryFn: async (): Promise<DatasetPageOut> => {
      const limit = 100;
      const data: DatasetOut[] = [];
      for (let page = 1; ; page++) {
        const r = await knowledgeHttp.get("/v1/datasets", { limit, page, set_id: setId });
        data.push(...r.data);
        if (r.data.length < limit || data.length >= r.total) return { ...r, data, page: 1 };
      }
    },
  });
}

export function useWritableDatasets(enabled = true) {
  return useQuery({
    queryKey: [...k.datasets, "writable"],
    queryFn: async (): Promise<DatasetOut[]> => {
      const limit = 100;
      const data: DatasetOut[] = [];
      for (let page = 1; ; page++) {
        const r = await knowledgeHttp.get("/v1/datasets", { limit, page });
        data.push(...r.data);
        if (r.data.length < limit || data.length >= r.total) return data.filter((d) => d.can_write);
      }
    },
    enabled,
  });
}

export function useDataset(id: string) {
  return useQuery({ queryKey: k.dataset(id), queryFn: () => knowledgeHttp.get(`/v1/datasets/${id}`) });
}

export function useDocuments(id: string, params: { page: number; keyword?: string; status?: DocumentFilter }) {
  return useQuery({
    queryKey: [...k.documents(id), params],
    queryFn: () =>
      knowledgeHttp.get(`/v1/datasets/${id}/documents`, { ...params, limit: PAGE_SIZE }),
    refetchInterval: (q) =>
      q.state.data?.data.some((d) => ["waiting", "parsing", "splitting", "indexing"].includes(d.indexing_status))
        ? 2000
        : false,
  });
}

export function useDocumentSearch(keyword: string) {
  return useQuery({
    queryKey: ["kb", "document-search", keyword] as const,
    queryFn: () => knowledgeHttp.get("/v1/documents", { keyword, limit: 20 }),
    enabled: keyword.length > 0,
  });
}

export function useKbDocument(ds: string, doc: string) {
  return useQuery({
    queryKey: k.document(ds, doc),
    queryFn: () => knowledgeHttp.get(`/v1/datasets/${ds}/documents/${doc}`),
  });
}

export function useSegments(ds: string, doc: string, params: { page: number; keyword?: string }) {
  return useQuery({
    queryKey: [...k.segments(ds, doc), params],
    queryFn: () =>
      knowledgeHttp.get(
        `/v1/datasets/${ds}/documents/${doc}/segments`,
        { ...params, limit: PAGE_SIZE },
      ),
  });
}

export function useQueries(id: string) {
  return useQuery({
    queryKey: k.queries(id),
    queryFn: () =>
      knowledgeHttp.get(
        `/v1/datasets/${id}/queries`,
        { limit: 20 },
      ),
  });
}

export function useRetrieval(id: string | undefined) {
  return useQuery({
    queryKey: k.retrieval(id ?? ""),
    queryFn: () => knowledgeHttp.get(`/v1/retrievals/${id}`),
    enabled: !!id,
    staleTime: Infinity,
  });
}

export function useKbMutation<A, R>(fn: (args: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb"] }),
  });
}

export function useGrants(id: string) {
  return useQuery({ queryKey: ["kb", "grants", id], queryFn: () => knowledgeHttp.get(`/v1/datasets/${id}/grants`) });
}

export const directory = {
  users: (q: string, digital = false) =>
    http.get("/v1/directory/users", { q, limit: 20, digital: digital || undefined }),
  depts: () => http.get("/v1/directory/depts"),
};

export async function downloadOriginal(ds: string, doc: string, filename: string): Promise<void> {
  saveFile((await knowledgeHttp.file(`/v1/datasets/${ds}/documents/${doc}/file`)).blob, filename);
}

export type ProcessRuleIn = { mode: RuleMode; rules?: ProcessRules };

export const kbApi = {
  createSet: (body: SetBody) => knowledgeHttp.post("/v1/knowledge-sets", body),
  updateSet: (id: string, body: SetBody) => knowledgeHttp.patch(`/v1/knowledge-sets/${id}`, body),
  deleteSet: (id: string) => knowledgeHttp.del(`/v1/knowledge-sets/${id}`),
  createDataset: (body: DatasetBody) =>
    knowledgeHttp.post("/v1/datasets", body),
  addGrants: (id: string, body: GrantBody) =>
    knowledgeHttp.post(`/v1/datasets/${id}/grants`, body),
  updateGrant: (id: string, aclId: string, body: GrantPatch) =>
    knowledgeHttp.patch(`/v1/datasets/${id}/grants/${aclId}`, body),
  revokeGrant: (id: string, aclId: string) => knowledgeHttp.del(`/v1/datasets/${id}/grants/${aclId}`),
  updateDataset: (id: string, body: DatasetBody) => knowledgeHttp.patch(`/v1/datasets/${id}`, body),
  deleteDataset: (id: string) => knowledgeHttp.del(`/v1/datasets/${id}`),
  estimate: (form: FormData) =>
    knowledgeHttp.post("/v1/datasets/indexing-estimate", form),
  upload: (id: string, form: FormData) =>
    knowledgeHttp.post(`/v1/datasets/${id}/documents`, form),
  supersede: (ds: string, items: SupersedePair[]) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents-supersede`, { items }),
  resegment: (ds: string, doc: string, process_rule: ProcessRuleIn) =>
    knowledgeHttp.post(
      `/v1/datasets/${ds}/documents/${doc}/resegment`,
      { process_rule },
    ),
  docAction: (ds: string, doc: string, action: "pause" | "resume" | "retry") =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents/${doc}/${action}`),
  docsStatus: (ds: string, action: StatusAction | "delete", ids: string[]) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents-status/${action}`, { document_ids: ids }),
  deleteDoc: (ds: string, doc: string) => knowledgeHttp.del(`/v1/datasets/${ds}/documents/${doc}`),
  renameDoc: (ds: string, doc: string, name: string) =>
    knowledgeHttp.patch(`/v1/datasets/${ds}/documents/${doc}`, { name }),
  createSegment: (ds: string, doc: string, content: string) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents/${doc}/segments`, { content }),
  updateSegment: (ds: string, doc: string, seg: string, body: SegmentBody) =>
    knowledgeHttp.patch(`/v1/datasets/${ds}/documents/${doc}/segments/${seg}`, body),
  deleteSegment: (ds: string, doc: string, seg: string) =>
    knowledgeHttp.del(`/v1/datasets/${ds}/documents/${doc}/segments/${seg}`),
  hitTesting: (ds: string, query: string, retrieval_config?: Partial<RetrievalSettings>) =>
    knowledgeHttp.post(
      `/v1/datasets/${ds}/hit-testing`,
      { query, retrieval_config },
    ),
  retrieve: (datasetIds: string[], query: string, topK: number) =>
    knowledgeHttp.post(
      "/v1/retrieve",
      { dataset_ids: datasetIds, query, retrieval_config: { top_k: topK } },
    ),
};

export const STATUS_LABEL: Record<DocumentOut["indexing_status"], { label: string; color: string }> = {
  waiting: { label: t("common.queued"), color: "default" },
  parsing: { label: t("indexing.parsing"), color: "processing" },
  splitting: { label: t("indexing.segmenting"), color: "processing" },
  indexing: { label: t("indexing.indexing"), color: "processing" },
  completed: { label: t("route.ok"), color: "success" },
  error: { label: t("common.failed"), color: "error" },
  paused: { label: t("indexing.paused"), color: "warning" },
};

export const VISIBILITY_LABEL: Record<Visibility, string> = {
  public: t("key.public"),
  private: t("key.private"),
};

export const DOC_FORM_LABEL: Record<DocForm, string> = {
  hierarchical_model: t("docForm.section"),
  text_model: t("dataset.byParagraph"),
};

export const LEVEL_LABEL: Record<LevelName, string> = {
  NONE: t("common.noPermission"),
  READ: t("common.readOnly"),
  WRITE: t("level.write"),
  OWNER: t("access.owner"),
};

export const METHOD_LABEL: Record<SearchMethod, string> = {
  semantic_search: t("searchMethod.semantic"),
  full_text_search: t("searchMethod.fullText"),
  hybrid_search: t("searchMethod.hybrid"),
};

export function pathLabel(path: string[] | null | undefined): string {
  return (path ?? []).join(" > ");
}
