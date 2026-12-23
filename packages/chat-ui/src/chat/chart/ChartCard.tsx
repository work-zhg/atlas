"use client";

/**
 * 图表卡片（c4-model/agent/chart/code-chart-card.html）：智能体用 render_chart 画成的一张图。
 *
 * ★ 单独成一项、默认展开，不收进「已完成 N 个步骤」：图是回答的一部分，不是过程（lib/conversation.ts）。
 * ★ 图表库第一次需要时才下载（library.ts）；按快照里的组件名取组件，把配置原样摊开，再叠上界面定的
 *   宽度自适应、高度、主题（theme.ts）—— 所有图一个样。
 * ★ 画不出来就切数据表并说明原因：组件名 / 版本不认识（RenderGuard）、库加载失败、渲染出错。数据一直在
 *   快照里，永远看得到。
 * ★ 卡片只读：想改让模型重画一张。分享页（只读对话）只保留查看数据和下载图片。
 */
import { DataTable } from "@atlas/ui";
import { App as AntdApp, Button, Modal, Tooltip } from "antd";
import { Component, memo, useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode } from "react";

import { Icon } from "../../components/Icon";
import { cannotDraw, chartLabel, chartTable, chartTitle, chartTsv } from "../../lib/chart";
import { copyText } from "../../lib/clipboard";
import type { ChartSnapshot } from "../../lib/events";
import styles from "../chat.module.css";
import { useConversationReadOnly } from "../readOnly";
import { loadCharts, type ChartComponents } from "./library";
import { CHART_THEME, chartHeight } from "./theme";

/** 图表实例（@ant-design/plots 的 onReady 给的）：只用到下载 */
interface ChartInstance {
  downloadImage?: (name?: string, type?: string) => string;
}

type View = "chart" | "table";

export function ChartCard({ chart }: { chart: ChartSnapshot }) {
  const { message } = AntdApp.useApp();
  const readOnly = useConversationReadOnly();
  const guard = cannotDraw(chart);
  const [view, setView] = useState<View>(guard ? "table" : "chart");
  /** 画不出来的原因（库加载失败、渲染出错）；有它就停在数据表 */
  const [failure, setFailure] = useState<string | null>(guard);
  const [enlarged, setEnlarged] = useState(false);
  const instance = useRef<ChartInstance | null>(null);
  const title = chartTitle(chart);
  const drawable = !guard && !failure;

  const fail = (reason: string) => {
    instance.current = null;
    setFailure(reason);
    setView("table");
  };

  const copy = async (text: string) => {
    if (await copyText(text)) message.success("已复制");
    else message.warning("复制失败，请手动复制");
  };

  const download = () => {
    const name = instance.current?.downloadImage?.(title);
    if (!name) message.warning("图还没画好，稍后再试");
  };

  return (
    <section className={styles.chartCard} aria-label={title}>
      <header className={styles.chartHead}>
        <Icon name="chart" size={15} className={styles.chartIcon} />
        <span className={styles.chartTitle} title={title}>
          {title}
        </span>
        <span className={styles.chartMeta}>
          {chartLabel(chart)} · {chart.rows} 行
        </span>
        <span className={styles.chartActions}>
          <ChartActions
            chart={chart}
            view={view}
            drawable={drawable}
            readOnly={readOnly}
            onView={setView}
            onCopy={copy}
            onDownload={download}
            onEnlarge={() => setEnlarged(true)}
          />
        </span>
      </header>
      {failure && (
        <div className={styles.chartFailure} role="status">
          <Icon name="warn" size={13} />
          <span>这张图显示不出来（{failure}）。数据还在，下面是数据表。</span>
          {!guard && (
            <Button
              size="small"
              type="link"
              onClick={() => {
                setFailure(null);
                setView("chart");
              }}
            >
              重试
            </Button>
          )}
        </div>
      )}
      <div className={styles.chartBody}>
        {view === "chart" && drawable ? (
          <ChartView
            chart={chart}
            height={chartHeight(chart.kind)}
            onReady={(c) => {
              instance.current = c;
            }}
            onFail={fail}
          />
        ) : (
          <ChartDataTable chart={chart} />
        )}
      </div>
      <Modal
        open={enlarged}
        title={title}
        footer={null}
        width="min(1100px, 92vw)"
        onCancel={() => setEnlarged(false)}
        destroyOnHidden
      >
        {enlarged && <ChartView chart={chart} height={chartHeight(chart.kind, true)} onFail={() => setEnlarged(false)} />}
      </Modal>
    </section>
  );
}

/** 操作栏。分享页（只读）只保留查看数据和下载图片 */
function ChartActions({
  chart,
  view,
  drawable,
  readOnly,
  onView,
  onCopy,
  onDownload,
  onEnlarge,
}: {
  chart: ChartSnapshot;
  view: View;
  drawable: boolean;
  readOnly: boolean;
  onView: (view: View) => void;
  onCopy: (text: string) => void;
  onDownload: () => void;
  onEnlarge: () => void;
}) {
  return (
    <>
      {drawable && (
        <Button size="small" type="text" onClick={() => onView(view === "chart" ? "table" : "chart")}>
          {view === "chart" ? "查看数据" : "看图"}
        </Button>
      )}
      {view === "table" && (
        <Button size="small" type="text" onClick={() => onCopy(chartTsv(chart))}>
          复制表格
        </Button>
      )}
      {drawable && view === "chart" && (
        <Tooltip title="下载图片">
          <Button size="small" type="text" aria-label="下载图片" icon={<Icon name="download" size={14} />} onClick={onDownload} />
        </Tooltip>
      )}
      {!readOnly && (
        <Tooltip title="复制配置（ant-design-charts）">
          <Button
            size="small"
            type="text"
            aria-label="复制配置"
            icon={<Icon name="copy" size={14} />}
            onClick={() => onCopy(JSON.stringify(chart.config, null, 2))}
          />
        </Tooltip>
      )}
      {!readOnly && drawable && (
        <Tooltip title="放大">
          <Button size="small" type="text" aria-label="放大" icon={<Icon name="expand" size={14} />} onClick={() => onEnlarge()} />
        </Tooltip>
      )}
    </>
  );
}

/**
 * ChartView：按 kind 取组件，配置原样摊开，叠上界面定的 autoFit、高度、主题。
 * 配置先深拷贝一份：图表库会往配置上写东西，不能改到事件状态里的那份。
 *
 * ★ 交给图表库的属性画好之后不能再变：属性一变它就走 update（属性里有函数时每次都判为变了），
 *   而 update 会把双轴图的分色、图例弄丢（@ant-design/plots 2.6.8 实测）。所以属性整份记住、
 *   onReady 经 ref 转一道，图表组件包在 memo 里，卡片重绘也不带着它重绘。
 */
function ChartView({
  chart,
  height,
  onReady,
  onFail,
}: {
  chart: ChartSnapshot;
  height: number;
  onReady?: (instance: ChartInstance) => void;
  onFail: (reason: string) => void;
}) {
  const [lib, setLib] = useState<ChartComponents | null>(null);
  const failRef = useRef(onFail);
  failRef.current = onFail;
  const readyRef = useRef(onReady);
  readyRef.current = onReady;
  const props = useMemo(
    () => ({
      ...(JSON.parse(JSON.stringify(chart.config)) as Record<string, unknown>),
      autoFit: true,
      height,
      theme: CHART_THEME,
      onReady: (instance: ChartInstance) => readyRef.current?.(instance),
    }),
    [chart, height],
  );

  useEffect(() => {
    let alive = true;
    loadCharts().then(
      (loaded) => {
        if (!alive) return;
        if (loaded[chart.kind]) setLib(loaded);
        else failRef.current(`图表库里没有 ${chart.kind}`);
      },
      () => alive && failRef.current("图表库加载失败"),
    );
    return () => {
      alive = false;
    };
  }, [chart.kind]);

  if (!lib) {
    return (
      <div className={styles.chartLoading} style={{ height }}>
        <span className={styles.spin} />
        正在画图…
      </div>
    );
  }
  return (
    <ChartBoundary onError={() => failRef.current("渲染出错")}>
      <Plot Comp={lib[chart.kind]!} props={props} />
    </ChartBoundary>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 配置是检查过的 JSON，见 library.ts
const Plot = memo(function Plot({ Comp, props }: { Comp: ComponentType<any>; props: Record<string, unknown> }) {
  return <Comp {...props} />;
});

/** 渲染出错时交给卡片切数据表（图表库同步抛的错；它异步渲染里的错接不到，表现为空白画布） */
class ChartBoundary extends Component<{ onError: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch() {
    this.props.onError();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** ChartDataTable：列来自快照，行来自配置里的 data；超过 50 行分页，表体和图一样高（卡片不跳高） */
function ChartDataTable({ chart }: { chart: ChartSnapshot }) {
  const { columns, rows } = useMemo(() => chartTable(chart), [chart]);
  // 行没有天然的主键：用行号（数据定格了，不会重排）
  const keyed = useMemo(() => rows.map((row, i) => ({ row, i })), [rows]);
  return (
    <DataTable
      inset
      rowKey="i"
      dataSource={keyed}
      pagination={rows.length > 50 ? { pageSize: 50, showSizeChanger: false, size: "small" } : false}
      scroll={{ x: "max-content", y: 300 }}
      columns={columns.map((name) => ({
        key: name,
        title: name,
        render: (_: unknown, r: { row: Record<string, unknown> }) => {
          const v = r.row[name];
          return v === null || v === undefined ? "" : String(v);
        },
      }))}
    />
  );
}
