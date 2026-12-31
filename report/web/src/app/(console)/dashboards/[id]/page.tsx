"use client";

import { usePathParams } from "@atlas/site";
import { dateTime, ErrorBox, errorText, Icon, PageHead, PersonAvatar, RowActions } from "@atlas/ui";
import { ApiError, saveFile } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Dropdown, Modal, Result, Spin, Tooltip } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { ChartBody, preloadCharts } from "@/components/ChartBody";
import { ChartCard, isLive, useChartData, useDataUntil } from "@/components/ChartCard";
import { FailureView } from "@/components/common";
import { FilterBar, defaultValues, type FilterValues } from "@/components/FilterBar";
import { useConfirmPublish } from "@/components/useConfirmPublish";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboard } from "@/lib/hooks";
import type { Chart, Dashboard } from "@/lib/types";

export default function DashboardPage() {
  const { id } = usePathParams("/dashboards/[id]");
  const { data: board, error, isLoading } = useDashboard(id);
  const [picked, setPicked] = useState<{ key: string; values: FilterValues } | null>(null);
  const [nonce, setNonce] = useState(0);
  const [big, setBig] = useState<Chart | null>(null);

  useEffect(preloadCharts, []);
  const boardKey = board ? `${board.dashboard_uuid}:${board.version}` : "";
  const values = picked?.key === boardKey ? picked.values : board ? defaultValues(board.filters) : {};
  const setValues = (v: FilterValues) => setPicked({ key: boardKey, values: v });

  if (isLoading) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (!board || (error instanceof ApiError && error.status === 404)) {
    return <Result status="404" title={t("dashboard.missing")} subTitle={error ? errorText(error) : undefined} />;
  }
  const gap = board.style.gap ?? 14;
  return (
    <div style={{ background: board.style.bg ?? "var(--bg)", minHeight: "100%" }}>
      <div className="rp-page" style={{ maxWidth: 1440 }}>
        <Head board={board} values={values} nonce={nonce} onRefresh={() => setNonce((n) => n + 1)} />
        <FilterBar board={board} values={values} onChange={setValues} />
        {board.charts.length === 0 ? (
          <div className="rp-panel rp-empty">
            <Icon name="chart" size={32} />
            <h2>{t("chart.none")}</h2>
            {board.editable && (
              <Link href={`/dashboards/${board.dashboard_uuid}/edit`}>
                <Button type="primary">{t("chart.add")}</Button>
              </Link>
            )}
          </div>
        ) : (
          <div className="rp-grid" style={{ gap }}>
            {board.charts.map((c) => (
              <ChartCard
                key={c.chart_uuid}
                dashboard={board.dashboard_uuid}
                chart={c}
                board={board.style}
                filters={values}
                nonce={nonce}
                live={isLive(board, c)}
                style={{ gridColumn: `span ${c.width}` }}
                actions={
                  <>
                    {board.datasets[c.query.dataset]?.readable && (
                      <Tooltip title={t("chart.openDataset")}>
                        <Link href={`/datasets/${c.query.dataset}`} prefetch={false} aria-label={t("chart.openDataset")}>
                          <Button size="small" type="text" icon={<Icon name="table" size={13} />} />
                        </Link>
                      </Tooltip>
                    )}
                    <Tooltip title={t("chart.enlarge")}>
                      <Button size="small" type="text" icon={<Icon name="expand" size={13} />} aria-label={t("chart.enlarge")} onClick={() => setBig(c)} />
                    </Tooltip>
                  </>
                }
              />
            ))}
          </div>
        )}
      </div>
      <Modal
        open={!!big}
        title={big?.title}
        footer={null}
        width="min(1100px, 92vw)"
        onCancel={() => setBig(null)}
        destroyOnHidden
      >
        {big && <BigChart board={board} chart={big} values={values} />}
      </Modal>
    </div>
  );
}

function BigChart({ board, chart, values }: { board: Dashboard; chart: Chart; values: FilterValues }) {
  const { main, spark } = useChartData(board.dashboard_uuid, chart, values, 0, isLive(board, chart));
  const out = main.data;
  if (!out) return <Spin />;
  if (!out.ok) return <FailureView failure={out.failure} onRetry={() => void main.refetch()} retrying={main.isFetching} />;
  if (!out.result) return null;
  return <ChartBody view={chart.view} result={out.result} spark={spark} height={520} />;
}

function Head({ board, values, nonce, onRefresh }: { board: Dashboard; values: FilterValues; nonce: number; onRefresh: () => void }) {
  const { message, modal } = App.useApp();
  const confirmPublish = useConfirmPublish();
  const { until, late } = useDataUntil(board, values, nonce);
  const qc = useQueryClient();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const live = board.charts.some((c) => isLive(board, c));
  const reload = async () => {
    await qc.invalidateQueries({ queryKey: ["dashboard", board.dashboard_uuid] });
    await qc.invalidateQueries({ queryKey: ["dashboards"] });
  };
  const star = async () => {
    await api.put(`/dashboards/${board.dashboard_uuid}/star`, { on: !board.starred });
    await reload();
  };
  const copy = async () => {
    setBusy(true);
    try {
      const d = await api.post(`/dashboards/${board.dashboard_uuid}/copy`, {});
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
      message.success(t("common.copied"));
      router.push(`/dashboards/${d.dashboard_uuid}/edit`);
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const exportData = async () => {
    setBusy(true);
    try {
      const { blob, name } = await api.file(`/dashboards/${board.dashboard_uuid}/export`, {
        method: "POST",
        body: { filters: values },
      });
      saveFile(blob, name || t("chart.exportXlsx"));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const publish = async (on: boolean) => {
    if (on && !(await confirmPublish(board, board.charts))) return;
    try {
      await api.post(`/dashboards/${board.dashboard_uuid}/publish`, { published: on, version: board.version });
      await reload();
      message.success(on ? t("dashboard.published") : t("dashboard.unpublished"));
    } catch (e) {
      setErr(e);
    }
  };
  const remove = () =>
    modal.confirm({
      title: t("common.confirmDelete", { name: board.name }),
      content: t("dashboard.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        await api.del(`/dashboards/${board.dashboard_uuid}`);
        await qc.invalidateQueries({ queryKey: ["dashboards"] });
        router.replace("/dashboards");
      },
    });
  return (
    <>
      <PageHead
        title={board.name}
        tags={
          <>
            {board.description && (
              <Tooltip title={board.description}>
                <span className="rp-muted" style={{ display: "inline-flex", cursor: "help" }}>
                  <Icon name="info" size={16} />
                </span>
              </Tooltip>
            )}
            <Tooltip title={board.starred ? t("dashboard.unfavorite") : t("dashboard.favorite")}>
              <button
                type="button"
                className="rp-icon-btn"
                onClick={star}
                aria-label={board.starred ? t("dashboard.unfavorite") : t("dashboard.favorite")}
                style={{ color: board.starred ? "#f59e0b" : "var(--fg-4)" }}
              >
                <Icon name="star" size={17} fill={board.starred ? "#f59e0b" : undefined} />
              </button>
            </Tooltip>
            {board.status === "draft" && <span className="rp-pill" data-tone="warn">{t("common.draft")}</span>}
            {board.preset && <span className="rp-pill">{t("dataset.preset")}</span>}
          </>
        }
        sub={
          <span className="rp-row rp-wrap" style={{ gap: 6 }}>
            {!board.preset && (
              <>
                <PersonAvatar name={board.owner_name} size={18} />
                {board.owner_name}
                <span>·</span>
                <span title={board.updated_at}>{t("dashboard.updatedAt", { time: relTime(board.updated_at) })}</span>
              </>
            )}
            {live && !board.preset && <span>·</span>}
            {live && <span>{t("dashboard.autoRefresh")}</span>}
            {until && !late && (live || !board.preset) && <span>·</span>}
            {until && !late && <span>{t("dashboard.dataUntil", { at: dateTime(until) })}</span>}
          </span>
        }
        extra={
          <>
            <RowActions
              items={[
                board.editable &&
                  (board.status === "published"
                    ? { key: "draft", label: t("dashboard.unpublish"), onClick: () => void publish(false) }
                    : { key: "publish", label: t("common.publish"), onClick: () => void publish(true) }),
                board.editable && { key: "copy", label: t("common.copy"), onClick: () => void copy() },
                board.editable && { key: "delete", label: t("common.delete"), danger: true, onClick: remove },
              ]}
            />
            <Tooltip title={t("dashboard.refreshData")}>
              <Button icon={<Icon name="refresh" size={15} />} onClick={onRefresh} aria-label={t("dashboard.refreshData")} />
            </Tooltip>
            <Dropdown
              menu={{
                items: [
                  { key: "data", label: t("dashboard.exportExcel") },
                  { key: "pdf", label: t("dashboard.printPdf") },
                ],
                onClick: ({ key }) => (key === "data" ? void exportData() : window.print()),
              }}
            >
              <Button loading={busy} icon={<Icon name="download" size={14} />}>
                {t("dashboard.export")}
              </Button>
            </Dropdown>
            {board.editable ? (
              <Link href={`/dashboards/${board.dashboard_uuid}/edit`} prefetch={false}>
                <Button type="primary" icon={<Icon name="pencil" size={14} />}>
                  {t("common.edit")}
                </Button>
              </Link>
            ) : (
              <Button icon={<Icon name="copy" size={14} />} onClick={copy} loading={busy}>
                {t("dashboard.copyToMine")}
              </Button>
            )}
          </>
        }
      />
      <ErrorBox error={err} />
      {until && late && <Alert type="warning" showIcon style={{ marginBottom: 14 }} message={t("dashboard.dataLate", { at: dateTime(until) })} />}
    </>
  );
}
