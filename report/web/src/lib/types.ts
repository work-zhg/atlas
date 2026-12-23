/** 报表服务接口的形状（report/services/report/src/atlas_report/api/）。 */

export interface Me {
  uid: string;
  name: string;
  account: string;
  tenant_uuid: string;
  /** 报表管理员：添加分析库、建改数据集、改任何看板 */
  manager: boolean;
}

// ── 分析库

export type DbKind = "postgresql" | "doris";

export interface ConnectionKind {
  kind: string;
  name: string;
  port: number;
  enabled: boolean;
  note: string;
}

export interface Connection {
  conn_uuid: string;
  name: string;
  description: string | null;
  kind: DbKind;
  kind_text: string;
  /** own：企业自己添加的；provided：平台提供的，不能改、不能删，不告诉地址和账号（下面四项为空） */
  source: "own" | "provided";
  host: string | null;
  port: number | null;
  database: string | null;
  schema: string | null;
  ssl_mode: "disable" | "require";
  account: string | null;
  timeout_s: number;
  max_concurrent: number;
  server_version: string | null;
  writable: boolean | null;
  status: "ok" | "unreachable" | "auth_failed" | "revoked";
  status_reason: string | null;
  checked_at: string | null;
  created_by: string;
  created_at: string;
  version: number;
  datasets: number | null;
}

export interface TestReport {
  ok: boolean;
  version: string | null;
  tables: number | null;
  writable: boolean | null;
  failure: string | null;
  message: string;
}

export interface TableInfo {
  name: string;
  comment: string;
  rows: number | null;
  datasets: string[];
}

export interface ColumnInfo {
  name: string;
  db_type: string;
  comment: string;
  label: string;
  kind: FieldKind;
}

// ── 数据集

export type FieldKind = "time" | "dimension" | "number";
export type DataType = "integer" | "decimal" | "percent";
export type Visibility = "public" | "private";

/** 服务端分页的一页 */
export interface Paged<T> {
  items: T[];
  total: number;
}

export interface DatasetSummary {
  total: number;
  connections: { conn_uuid: string; name: string; datasets: number }[];
}

export interface DatasetBrief {
  dataset_uuid: string;
  name: string;
  description: string | null;
  conn_uuid: string;
  conn_name: string | null;
  table: string;
  visibility: Visibility;
  readable: boolean;
  fields: number;
  metrics: number;
  drifted: boolean;
  created_by: string;
  owner_name: string | null;
  updated_at: string;
  version: number;
}

export interface DatasetField {
  code: string;
  label: string;
  kind: FieldKind;
  hidden: boolean;
  order_by: string | null;
  db_type: string;
  missing: boolean;
}

export interface DatasetMetric {
  metric_uuid: string;
  name: string;
  data_type: DataType;
  expr: string;
  display: string;
  description: string | null;
  cols: string[];
  error: string | null;
  warnings: string[];
}

export interface Dataset extends Omit<DatasetBrief, "fields" | "metrics"> {
  time_field: string | null;
  time_grain: "day" | "month" | null;
  fields: DatasetField[];
  metrics: DatasetMetric[];
  schema: {
    missing: string[];
    added: string[];
    ignored: string[];
    checked_at: string | null;
    snapshot: { name: string; db_type: string; comment: string }[];
  };
  checked?: boolean;
}

/** 看板、编辑器用的数据集定义（GET /dashboards/{d} 的 datasets） */
export interface DatasetDef {
  dataset_uuid: string;
  name: string;
  visibility: Visibility;
  readable: boolean;
  time_field: string | null;
  time_grain: "day" | "month" | null;
  missing: string[];
  fields: { code: string; label: string; kind: FieldKind; hidden: boolean }[];
  metrics: {
    metric_uuid: string;
    name: string;
    data_type: DataType;
    description: string | null;
    display: string | null;
    cols: string[];
    error: string | null;
  }[];
}

export interface Impact {
  metrics: { metric_uuid: string; name: string }[];
  charts: {
    chart_uuid: string;
    title: string;
    dashboard_uuid: string;
    dashboard_name: string;
    owner_name: string;
    status: string;
  }[];
}

export interface Usage {
  chart_uuid: string;
  title: string;
  dashboard_uuid: string | null;
  dashboard_name: string;
  owner_name: string;
  status: string;
}

// ── 取数

export type Grain = "day" | "week" | "month" | "quarter" | "year";

export interface DimRef {
  field: string;
  grain?: Grain | null;
}

export interface Condition {
  field: string;
  op: "in" | "not_in" | "range";
  values: (string | number | boolean | null)[];
  source?: "chart" | "board";
}

export interface StructuredQuery {
  dataset: string;
  dims: DimRef[];
  metrics: string[];
  filters: Condition[];
  sort: { by: string; dir: "asc" | "desc" } | null;
  limit: number;
}

export interface ResultColumn {
  key: string;
  kind: "dim" | "time" | "metric";
  label: string;
  field: string | null;
  metric: string | null;
  data_type: DataType | null;
}

export interface QueryResult {
  columns: ResultColumn[];
  rows: (string | number | null)[][];
  truncated: boolean;
  limit: number;
  cached: boolean;
  fetched_at: string;
  compare_rows: (string | number | null)[][] | null;
  compare_note: string | null;
}

export interface Failure {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface Skipped {
  filter: string;
  title: string;
  reason: string;
}

export type QueryOut =
  | { ok: true; result: QueryResult | null; skipped: Skipped[] }
  | { ok: false; failure: Failure; skipped: Skipped[] };

// ── 看板

export type ChartType =
  | "Line"
  | "Area"
  | "Column"
  | "Bar"
  | "Pie"
  | "Scatter"
  | "DualAxes"
  | "Funnel"
  | "Radar"
  | "Heatmap"
  | "Kpi"
  | "Table";

/** 一个指标在这张图里的显示名和格式（不设就按数据类型的默认格式） */
export interface NumberFormat {
  type: "number" | "percent";
  unit?: "none" | "auto" | "k" | "w" | "yi";
  dec?: number;
  sep?: boolean;
  prefix?: string;
  suffix?: string;
}

export interface MetricProps {
  label?: string;
  fmt?: NumberFormat;
}

export interface TitleStyle {
  show?: boolean;
  size?: number;
  color?: string;
  align?: "left" | "center";
  weight?: number;
}

export interface ChartViewSpec {
  type: ChartType;
  options?: {
    stack?: boolean;
    compare?: "yoy" | "pop" | null;
    spark?: boolean;
    upBad?: boolean;
    legend?: "top" | "bottom" | "none";
  };
  metric_props?: Record<string, MetricProps>;
}

export interface CardStyle extends TitleStyle {
  bg?: string;
}

export interface Chart {
  chart_uuid: string;
  title: string;
  query: StructuredQuery;
  view: ChartViewSpec;
  width: number;
  height: number;
  card_style: CardStyle | null;
  position: number;
}

export interface BoardFilter {
  filter_uuid: string;
  kind: "time" | "dimension";
  title: string;
  field_code: string | null;
  props: {
    grain?: "month" | "day";
    default?: unknown;
    mode?: "single" | "multi";
    allow_all?: boolean;
    options?: string[];
    presets?: string[];
  };
  links: Record<string, string | null>;
}

export interface BoardStyle {
  bg?: string;
  gap?: number;
  cardBg?: string;
  radius?: number;
  border?: boolean;
  shadow?: boolean;
  titleSize?: number;
  titleWeight?: number;
  titleColor?: string;
  titleAlign?: "left" | "center";
}

export interface DashboardBrief {
  dashboard_uuid: string;
  name: string;
  description: string | null;
  group: string | null;
  status: "draft" | "published";
  owner_uid: string;
  owner_name: string;
  mine: boolean;
  editable: boolean;
  starred: boolean;
  charts_count: number;
  updated_at: string;
  published_at: string | null;
  version: number;
}

export type DashboardView = "all" | "starred" | "mine" | "draft";

export interface DashboardSummary {
  counts: Record<DashboardView, number>;
  groups: { name: string; dashboards: number }[];
}

export interface Dashboard extends DashboardBrief {
  style: BoardStyle;
  charts: Chart[];
  filters: BoardFilter[];
  datasets: Record<string, DatasetDef>;
}

export interface TimePresets {
  month: { id: string; label: string }[];
  day: { id: string; label: string }[];
}
