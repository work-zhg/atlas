"use client";

import { copyText, DataTable, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Modal, Tooltip } from "antd";
import { Component, memo, useEffect, useMemo, useRef, useState, type ComponentType, type ReactNode } from "react";

import { t } from "../../i18n";
import { cannotDraw, chartLabel, chartTable, chartTitle, chartTsv } from "../../lib/chart";
import type { ChartSnapshot } from "../../lib/events";
import styles from "../chat.module.css";
import { useConversationReadOnly } from "../readOnly";
import { loadCharts, type ChartComponents } from "./library";
import { CHART_THEME, chartHeight } from "./theme";

interface ChartInstance {
  downloadImage?: (name?: string, type?: string) => string;
}

type View = "chart" | "table";

export function ChartCard({ chart }: { chart: ChartSnapshot }) {
  const { message } = AntdApp.useApp();
  const readOnly = useConversationReadOnly();
  const guard = cannotDraw(chart);
  const [view, setView] = useState<View>(guard ? "table" : "chart");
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
    if (await copyText(text)) message.success(t("common.copied"));
    else message.warning(t("chart.copyFailed"));
  };

  const download = () => {
    const name = instance.current?.downloadImage?.(title);
    if (!name) message.warning(t("chart.notReady"));
  };

  return (
    <section className={styles.chartCard} aria-label={title}>
      <header className={styles.chartHead}>
        <Icon name="chart" size={15} className={styles.chartIcon} />
        <span className={styles.chartTitle} title={title}>
          {title}
        </span>
        <span className={styles.chartMeta}>
          {t("chart.rows", { chart: chartLabel(chart), count: chart.rows })}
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
          <span>{t("chart.failed", { failure })}</span>
          {!guard && (
            <Button
              size="small"
              type="link"
              onClick={() => {
                setFailure(null);
                setView("chart");
              }}
            >
              {t("common.retry")}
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
          {view === "chart" ? t("chart.viewData") : t("chart.viewChart")}
        </Button>
      )}
      {view === "table" && (
        <Button size="small" type="text" onClick={() => onCopy(chartTsv(chart))}>
          {t("chart.copyTable")}
        </Button>
      )}
      {drawable && view === "chart" && (
        <Tooltip title={t("chart.downloadImage")}>
          <Button size="small" type="text" aria-label={t("chart.downloadImage")} icon={<Icon name="download" size={14} />} onClick={onDownload} />
        </Tooltip>
      )}
      {!readOnly && (
        <Tooltip title={t("chart.copyConfigHint")}>
          <Button
            size="small"
            type="text"
            aria-label={t("chart.copyConfig")}
            icon={<Icon name="copy" size={14} />}
            onClick={() => onCopy(JSON.stringify(chart.config, null, 2))}
          />
        </Tooltip>
      )}
      {!readOnly && drawable && (
        <Tooltip title={t("chart.enlarge")}>
          <Button size="small" type="text" aria-label={t("chart.enlarge")} icon={<Icon name="expand" size={14} />} onClick={() => onEnlarge()} />
        </Tooltip>
      )}
    </>
  );
}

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
        else failRef.current(t("chart.noSuchKind", { kind: chart.kind }));
      },
      () => alive && failRef.current(t("chart.libraryFailed")),
    );
    return () => {
      alive = false;
    };
  }, [chart.kind]);

  if (!lib) {
    return (
      <div className={styles.chartLoading} style={{ height }}>
        <span className={styles.spin} />
        {t("chart.drawing")}
      </div>
    );
  }
  return (
    <ChartBoundary onError={() => failRef.current(t("chart.renderError"))}>
      <Plot Comp={lib[chart.kind]!} props={props} />
    </ChartBoundary>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 配置是检查过的 JSON，见 library.ts
const Plot = memo(function Plot({ Comp, props }: { Comp: ComponentType<any>; props: Record<string, unknown> }) {
  return <Comp {...props} />;
});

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

function ChartDataTable({ chart }: { chart: ChartSnapshot }) {
  const { columns, rows } = useMemo(() => chartTable(chart), [chart]);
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
