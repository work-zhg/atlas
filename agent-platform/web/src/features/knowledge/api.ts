/**
 * 知识库服务（atlas-knowledge）的接口。形状由后端生成（@atlas/api-types/knowledge），这里只起页面上用的
 * 名字；通讯录走 Agent 服务（它转发用户中心）。
 */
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
  /** 库级权限 = 用户中心数据权限（AtlasKnowledgeBase） */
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

/** 解析警告（没有就是空数组）：控制台在文档列表、详情里标出来 */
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
    enabled: !!id, // 没归到知识集里的库没有这个编号
  });
}

/** 知识集里我能读的库：一页页取全（原先固定取 100 个，多出来的看不到；多人验证 2026-12-14 #16） */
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

/** 我能往里传文档的库（跨知识集）：知识库首页的「上传文档」从这里选 */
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
    // 有文档在入库就轮询（同 Dify 的入库进度）
    refetchInterval: (q) =>
      q.state.data?.data.some((d) => ["waiting", "parsing", "splitting", "indexing"].includes(d.indexing_status))
        ? 2000
        : false,
  });
}

/** 在我能读的全部库里按文件名找文档（最新上传的在前，最多 20 份） */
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
    staleTime: Infinity, // 检索记录不会变
  });
}

/** 写操作之后统一失效知识库相关的缓存（量小，不必精确到某一条） */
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

/** 通讯录（atlas-server 转发用户中心）：共享时选人、选部门 */
export const directory = {
  /** digital：连数字员工一起（把知识库共享给某个 Agent） */
  users: (q: string, digital = false) =>
    http.get("/v1/directory/users", { q, limit: 20, digital: digital || undefined }),
  depts: () => http.get("/v1/directory/depts"),
};

/** 上传的原文件下载到本地（文档详情「下载原文件」） */
export async function downloadOriginal(ds: string, doc: string, filename: string): Promise<void> {
  saveFile((await knowledgeHttp.file(`/v1/datasets/${ds}/documents/${doc}/file`)).blob, filename);
}

/** 怎么分段：不给 rules = 用这种方式的默认规则。用 type 不用 interface：要能直接当「对象」传给接口 */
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
  /** 事后把几份文档设为旧文档的新版本：旧版本不再参与检索（按时间点检索还能查到） */
  supersede: (ds: string, items: SupersedePair[]) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents-supersede`, { items }),
  /** 用新的分段规则重新处理：入库一个新版本，完成后取代旧的（期间旧分段照常能查） */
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
  /** 多库检索：知识集的检索测试（各库用自己的检索方式和门槛，只给取几条） */
  retrieve: (datasetIds: string[], query: string, topK: number) =>
    knowledgeHttp.post(
      "/v1/retrieve",
      { dataset_ids: datasetIds, query, retrieval_config: { top_k: topK } },
    ),
};

export const STATUS_LABEL: Record<DocumentOut["indexing_status"], { label: string; color: string }> = {
  waiting: { label: "排队中", color: "default" },
  parsing: { label: "解析中", color: "processing" },
  splitting: { label: "分段中", color: "processing" },
  indexing: { label: "建索引", color: "processing" },
  completed: { label: "可用", color: "success" },
  error: { label: "失败", color: "error" },
  paused: { label: "已暂停", color: "warning" },
};

export const VISIBILITY_LABEL: Record<Visibility, string> = {
  public: "公有",
  private: "私有",
};

export const DOC_FORM_LABEL: Record<DocForm, string> = {
  hierarchical_model: "按章节",
  text_model: "按段落",
};

export const LEVEL_LABEL: Record<LevelName, string> = {
  NONE: "无权限",
  READ: "只读",
  WRITE: "可编辑",
  OWNER: "所有者",
};

export const METHOD_LABEL: Record<SearchMethod, string> = {
  semantic_search: "语义检索",
  full_text_search: "全文检索",
  hybrid_search: "混合检索",
};

/** 标题路径的展示形式 */
export function pathLabel(path: string[] | null | undefined): string {
  return (path ?? []).join(" > ");
}
