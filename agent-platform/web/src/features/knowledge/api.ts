/**
 * 知识库服务（atlas-knowledge）的类型与请求。字段与后端 api/serializers.py 一致。
 * 手写而非生成：知识库服务独立部署，不进运行时的 OpenAPI 生成链路。
 */
import { PAGE_SIZE } from "@atlas/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiUrl, authHeaders, http, KNOWLEDGE_API_BASE, knowledgeHttp } from "@/lib/http";
import { refreshSession } from "@atlas/chat-ui/src/lib/session";

/** 库级权限 = 用户中心数据权限（AtlasKnowledgeBase） */
export type KbLevel = "NONE" | "READ" | "WRITE" | "OWNER";
/** text_model = 按段落引用；hierarchical_model = 按章节引用（父子分段） */
export type DocForm = "text_model" | "hierarchical_model";
/** public = 任何人都能用；private = 按共享（用户中心数据权限） */
export type Visibility = "public" | "private";
export type SearchMethod = "semantic_search" | "full_text_search" | "hybrid_search";

export interface RetrievalConfig {
  search_method: SearchMethod;
  top_k: number;
  score_threshold_enabled: boolean;
  score_threshold: number;
  reranking_enable: boolean;
  reranking_mode: "reranking_model" | "weighted_score";
  reranking_model: { provider: string; model: string };
  weights: { vector_setting: { vector_weight: number }; keyword_setting: { keyword_weight: number } };
}

export interface Dataset {
  id: string;
  name: string;
  description: string;
  icon: string;
  /** 所属知识集（一个库只属于一个知识集） */
  set_id: string;
  visibility: Visibility;
  owner_id: string;
  /** 我对这个库的级别（用户中心数据权限，含「全部知识库」授权） */
  my_level?: KbLevel;
  /** active 索引版本的向量模型（还没有索引版本时为空） */
  embedding_model: string | null;
  retrieval_config: RetrievalConfig;
  doc_form: DocForm;
  document_count: number;
  word_count: number;
  created_at: string;
  updated_at?: string;
  can_write?: boolean;
  can_admin?: boolean;
}

/** 知识集：同一主题的知识库编成一组，智能体按知识集用知识（doc/design/knowledge-set-design.html） */
export interface KnowledgeSet {
  id: string;
  name: string;
  /** 给智能体看的介绍：里面有什么、能回答哪类问题 */
  description: string;
  icon: string;
  /** 智能体在这个知识集里一次取几条 */
  top_k: number;
  maintainers: { id: string; name: string }[];
  created_by: string;
  created_at: string;
  updated_at: string;
  /** 只算我能读的库 */
  dataset_count: number;
  document_count: number;
  can_manage: boolean;
}

export interface KbDocument {
  id: string;
  name: string;
  batch: string;
  doc_form: DocForm;
  indexing_status: "waiting" | "parsing" | "splitting" | "indexing" | "completed" | "error" | "paused";
  error: string | null;
  enabled: boolean;
  archived: boolean;
  available: boolean;
  /** false = 已被新版本取代（重新分段、上传新版本）；只在按时间点检索时还能查到 */
  is_current: boolean;
  word_count: number;
  segment_count: number;
  completed_segments: number;
  indexing_latency: number | null;
  /** upload_file = 上传的文件（有原文件可下载） */
  data_source_type?: string;
  data_source_info: { filename?: string; size?: number; extension?: string };
  created_at: string;
  process_rule?: { mode: string; rules: ProcessRules } | null;
  /** 解析报告：解析质量有问题（扫描页、乱码、没识别出标题）时 warnings 非空。只提示，不卡检索 */
  parse_report?: ParseReport | null;
  /** 被引用次数（只有详情接口带）：它的分段进了检索结果的次数，召回测试不算；days = 最近几天（null = 一直） */
  citations?: { count: number; days: number | null };
}

export interface ParseReport {
  parser?: string;
  pages?: number;
  scanned_pages?: number[];
  garbled_ratio?: number;
  warnings?: string[];
}

/** 解析警告（没有就是空数组）：控制台在文档列表、详情里标出来 */
export function parseWarnings(d: Pick<KbDocument, "parse_report">): string[] {
  return d.parse_report?.warnings ?? [];
}

export interface Segmentation {
  separator: string;
  max_tokens: number;
  chunk_overlap: number;
}

export interface StructureRule {
  max_heading_level: number;
  max_length: number;
  min_length: number;
}

export interface ProcessRules {
  pre_processing_rules: { id: string; enabled: boolean }[];
  segmentation?: Segmentation;
  /** 按标题分段（通用分段 mode=structure，或父子分段 parent_mode=structure） */
  structure?: StructureRule;
  parent_mode?: "structure" | "paragraph" | "full_doc";
  subchunk_segmentation?: Segmentation;
}

export interface ChildChunk {
  id: string;
  position: number;
  content: string;
  /** 建向量时拼在正文前的上下文（标题路径、表头） */
  context?: string | null;
  word_count: number;
  type: string;
}

export interface Segment {
  id: string;
  position: number;
  content: string;
  title_path: string[];
  word_count: number;
  hit_count: number;
  enabled: boolean;
  status: string;
  child_chunks?: ChildChunk[];
}

export interface HitRecord {
  dataset_name: string;
  document_id?: string;
  document_uuid: string;
  document_name: string;
  segment_uuid: string;
  position: number;
  content: string;
  title_path: string[];
  score: number;
  child_chunks: { content: string; score: number }[];
}

export interface Meta {
  supported_extensions: string[];
  upload_max_bytes: number;
  max_segmentation_length: number;
  automatic_rules: ProcessRules;
  hierarchical_default_rules: ProcessRules;
  structure_text_defaults: StructureRule;
  default_retrieval_config: RetrievalConfig;
  embedding_models: { provider: string; model: string }[];
  rerank_models: { provider: string; model: string }[];
  operations: string[];
  trace_url_template: string | null;
}

/** 一次检索的过程（漏斗）：GET /v1/retrievals/{id} */
export type FunnelStatus = "selected" | "truncated" | "below_threshold" | "missing" | "dropped";

export interface FunnelStage {
  name: string;
  dataset_uuid: string | null;
  dataset_name: string | null;
  elapsed_ms: number;
  attrs: Record<string, unknown>;
  count: number;
}

export interface FunnelRow {
  segment_uuid: string;
  deleted: boolean;
  dataset_uuid: string | null;
  dataset_name: string | null;
  document_uuid: string | null;
  document_name: string | null;
  position: number | null;
  title_path: string[];
  content: string;
  status: FunnelStatus;
  dropped_at: number | null;
  final_rank: number | null;
  cells: ({ rank: number; score: number; points: number } | null)[];
}

export interface RetrievalFunnel {
  id: string;
  query: string;
  source: string;
  source_ref: string | null;
  created_at: string;
  latency_ms: number;
  trace_id: string | null;
  trace_url: string | null;
  config: RetrievalConfig;
  datasets: { id: string; name: string | null }[];
  stages: FunnelStage[];
  rows: FunnelRow[];
  truncated: boolean;
}

/** 刚传的文档名字和库里的只差年份、年份更新（「差旅制度2026版」对「差旅制度2025版」）：问要不要设为新版本 */
export interface VersionHint {
  document_id: string;
  document_name: string;
  older: { id: string; name: string }[];
}

/** 刚传的文档和库里已有的内容完全相同（不拦，由上传的人决定删不删） */
export interface DuplicateHint {
  document_id: string;
  document_name: string;
  same_as: { id: string; name: string }[];
}

interface Page<T> {
  data: T[];
  total: number;
  page: number;
  limit: number;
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
  return useQuery({ queryKey: k.meta, queryFn: () => knowledgeHttp.get<Meta>("/v1/meta"), staleTime: 300_000 });
}

export function useKnowledgeSets() {
  return useQuery({
    queryKey: k.sets,
    queryFn: () => knowledgeHttp.get<{ data: KnowledgeSet[] }>("/v1/knowledge-sets"),
  });
}

export function useKnowledgeSet(id: string) {
  return useQuery({
    queryKey: k.set(id),
    queryFn: () => knowledgeHttp.get<KnowledgeSet>(`/v1/knowledge-sets/${id}`),
    enabled: !!id, // 没归到知识集里的库没有这个编号
  });
}

/** 知识集里我能读的库：一页页取全（原先固定取 100 个，多出来的看不到；多人验证 2026-12-14 #16） */
export function useDatasets(setId: string) {
  return useQuery({
    queryKey: [...k.datasets, setId],
    queryFn: async (): Promise<Page<Dataset>> => {
      const limit = 100;
      const data: Dataset[] = [];
      for (let page = 1; ; page++) {
        const r = await knowledgeHttp.get<Page<Dataset>>("/v1/datasets", { limit, page, set_id: setId });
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
    queryFn: async (): Promise<Dataset[]> => {
      const limit = 100;
      const data: Dataset[] = [];
      for (let page = 1; ; page++) {
        const r = await knowledgeHttp.get<Page<Dataset>>("/v1/datasets", { limit, page });
        data.push(...r.data);
        if (r.data.length < limit || data.length >= r.total) return data.filter((d) => d.can_write);
      }
    },
    enabled,
  });
}

export function useDataset(id: string) {
  return useQuery({ queryKey: k.dataset(id), queryFn: () => knowledgeHttp.get<Dataset>(`/v1/datasets/${id}`) });
}

export function useDocuments(id: string, params: { page: number; keyword?: string; status?: string }) {
  return useQuery({
    queryKey: [...k.documents(id), params],
    queryFn: () =>
      knowledgeHttp.get<Page<KbDocument>>(`/v1/datasets/${id}/documents`, { ...params, limit: PAGE_SIZE }),
    // 有文档在入库就轮询（同 Dify 的入库进度）
    refetchInterval: (q) =>
      q.state.data?.data.some((d) => ["waiting", "parsing", "splitting", "indexing"].includes(d.indexing_status))
        ? 2000
        : false,
  });
}

/** 跨库按文件名找到的文档：带上它在哪个库 */
export interface FoundDocument extends KbDocument {
  dataset_id: string;
  dataset_name: string;
}

/** 在我能读的全部库里按文件名找文档（最新上传的在前，最多 20 份） */
export function useDocumentSearch(keyword: string) {
  return useQuery({
    queryKey: ["kb", "document-search", keyword] as const,
    queryFn: () => knowledgeHttp.get<Page<FoundDocument>>("/v1/documents", { keyword, limit: 20 }),
    enabled: keyword.length > 0,
  });
}

export function useKbDocument(ds: string, doc: string) {
  return useQuery({
    queryKey: k.document(ds, doc),
    queryFn: () => knowledgeHttp.get<KbDocument>(`/v1/datasets/${ds}/documents/${doc}`),
  });
}

export function useSegments(ds: string, doc: string, params: { page: number; keyword?: string }) {
  return useQuery({
    queryKey: [...k.segments(ds, doc), params],
    queryFn: () =>
      knowledgeHttp.get<Page<Segment> & { doc_form: DocForm }>(
        `/v1/datasets/${ds}/documents/${doc}/segments`,
        { ...params, limit: PAGE_SIZE },
      ),
  });
}

export function useQueries(id: string) {
  return useQuery({
    queryKey: k.queries(id),
    queryFn: () =>
      knowledgeHttp.get<{
        data: {
          id: string;
          query: string;
          source: string;
          source_ref: string | null;
          hits: number;
          retrieval_id: string | null;
          created_at: string;
        }[];
      }>(
        `/v1/datasets/${id}/queries`,
        { limit: 20 },
      ),
  });
}

export function useRetrieval(id: string | undefined) {
  return useQuery({
    queryKey: k.retrieval(id ?? ""),
    queryFn: () => knowledgeHttp.get<RetrievalFunnel>(`/v1/retrievals/${id}`),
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

export interface KbGrant {
  id: string;
  permission: Exclude<KbLevel, "NONE">;
  subject: {
    type: "USER" | "DEPT";
    id: string;
    name?: string;
    account?: string;
    status?: string;
    user_type?: "human" | "digital";
  };
  include_sub: boolean;
  source?: string;
  granted_at?: string;
}

export interface KbGrants {
  data: KbGrant[];
  my_level: KbLevel;
  can_manage: boolean;
}

export interface DirUser {
  id: string;
  name: string;
  account: string;
  /** digital = 数字员工（某个 Agent 的身份，数字员工设计 §3） */
  user_type?: "human" | "digital";
}

export interface DirDept {
  id: string;
  parent_id: string | null;
  name: string;
}

export function useGrants(id: string) {
  return useQuery({ queryKey: ["kb", "grants", id], queryFn: () => knowledgeHttp.get<KbGrants>(`/v1/datasets/${id}/grants`) });
}

/** 通讯录（atlas-server 转发用户中心）：共享时选人、选部门 */
export const directory = {
  /** digital：连数字员工一起（把知识库共享给某个 Agent） */
  users: (q: string, digital = false) =>
    http.get<DirUser[]>("/v1/directory/users", { q, limit: 20, digital: digital ? "true" : undefined }),
  depts: () => http.get<DirDept[]>("/v1/directory/depts"),
};

export type SetBody = Partial<Pick<KnowledgeSet, "name" | "description" | "icon" | "top_k">> & {
  maintainers?: string[];
};

/** 上传的原文件下载到本地（文档详情「下载原文件」） */
export async function downloadOriginal(ds: string, doc: string, filename: string): Promise<void> {
  const send = () => fetch(apiUrl(`/v1/datasets/${ds}/documents/${doc}/file`, undefined, KNOWLEDGE_API_BASE), { headers: authHeaders() });
  let res = await send();
  if (res.status === 401 && (await refreshSession())) res = await send();
  if (!res.ok) throw new Error(res.status === 404 ? "这份文档没有原文件" : `下载失败（${res.status}）`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const kbApi = {
  createSet: (body: SetBody & { name: string }) => knowledgeHttp.post<KnowledgeSet>("/v1/knowledge-sets", body),
  updateSet: (id: string, body: SetBody) => knowledgeHttp.patch<KnowledgeSet>(`/v1/knowledge-sets/${id}`, body),
  deleteSet: (id: string) => knowledgeHttp.del<void>(`/v1/knowledge-sets/${id}`),
  createDataset: (body: Partial<Dataset> & { name: string; set_id: string }) =>
    knowledgeHttp.post<Dataset>("/v1/datasets", body),
  addGrants: (id: string, body: { level: Exclude<KbLevel, "NONE">; subjects: { type: "user" | "dept"; id: string }[]; include_sub: boolean }) =>
    knowledgeHttp.post(`/v1/datasets/${id}/grants`, body),
  updateGrant: (id: string, aclId: string, body: { level?: Exclude<KbLevel, "NONE">; include_sub?: boolean }) =>
    knowledgeHttp.patch(`/v1/datasets/${id}/grants/${aclId}`, body),
  revokeGrant: (id: string, aclId: string) => knowledgeHttp.del<void>(`/v1/datasets/${id}/grants/${aclId}`),
  updateDataset: (id: string, body: Record<string, unknown>) => knowledgeHttp.patch<Dataset>(`/v1/datasets/${id}`, body),
  deleteDataset: (id: string) => knowledgeHttp.del<void>(`/v1/datasets/${id}`),
  estimate: (form: FormData) =>
    knowledgeHttp.post<{
      total_segments: number;
      total_words: number;
      preview: {
        content: string;
        word_count: number;
        title_path: string[];
        child_chunks?: string[];
        child_count?: number;
      }[];
    }>("/v1/datasets/indexing-estimate", form),
  upload: (id: string, form: FormData) =>
    knowledgeHttp.post<{
      batch: string;
      documents: KbDocument[];
      version_hints?: VersionHint[];
      duplicate_hints?: DuplicateHint[];
    }>(`/v1/datasets/${id}/documents`, form),
  /** 事后把几份文档设为旧文档的新版本：旧版本不再参与检索（按时间点检索还能查到） */
  supersede: (ds: string, items: { document_id: string; older: string[] }[]) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents-supersede`, { items }),
  /** 用新的分段规则重新处理：入库一个新版本，完成后取代旧的（期间旧分段照常能查） */
  resegment: (ds: string, doc: string, process_rule: unknown) =>
    knowledgeHttp.post<{ batch: string; documents: KbDocument[] }>(
      `/v1/datasets/${ds}/documents/${doc}/resegment`,
      { process_rule },
    ),
  docAction: (ds: string, doc: string, action: "pause" | "resume" | "retry") =>
    knowledgeHttp.post<KbDocument>(`/v1/datasets/${ds}/documents/${doc}/${action}`),
  docsStatus: (ds: string, action: string, ids: string[]) =>
    knowledgeHttp.post(`/v1/datasets/${ds}/documents-status/${action}`, { document_ids: ids }),
  deleteDoc: (ds: string, doc: string) => knowledgeHttp.del<void>(`/v1/datasets/${ds}/documents/${doc}`),
  renameDoc: (ds: string, doc: string, name: string) =>
    knowledgeHttp.patch(`/v1/datasets/${ds}/documents/${doc}`, { name }),
  createSegment: (ds: string, doc: string, content: string) =>
    knowledgeHttp.post<Segment>(`/v1/datasets/${ds}/documents/${doc}/segments`, { content }),
  updateSegment: (ds: string, doc: string, seg: string, body: { content?: string; enabled?: boolean }) =>
    knowledgeHttp.patch<Segment>(`/v1/datasets/${ds}/documents/${doc}/segments/${seg}`, body),
  deleteSegment: (ds: string, doc: string, seg: string) =>
    knowledgeHttp.del<void>(`/v1/datasets/${ds}/documents/${doc}/segments/${seg}`),
  hitTesting: (ds: string, query: string, retrieval_config?: Partial<RetrievalConfig>) =>
    knowledgeHttp.post<{
      query: string;
      records: HitRecord[];
      elapsed_ms: number;
      retrieval_id: string;
      trace_id: string | null;
    }>(
      `/v1/datasets/${ds}/hit-testing`,
      { query, retrieval_config },
    ),
  /** 多库检索：知识集的检索测试（各库用自己的检索方式和门槛，只给取几条） */
  retrieve: (datasetIds: string[], query: string, topK: number) =>
    knowledgeHttp.post<{ query: string; records: HitRecord[]; elapsed_ms: number; retrieval_id: string }>(
      "/v1/retrieve",
      { dataset_ids: datasetIds, query, retrieval_config: { top_k: topK } },
    ),
};

export const STATUS_LABEL: Record<KbDocument["indexing_status"], { label: string; color: string }> = {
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

export const LEVEL_LABEL: Record<KbLevel, string> = {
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
