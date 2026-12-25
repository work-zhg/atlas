"use client";

/**
 * 看一个看板（概要设计 §7）：最上面一排筛选器对所有图生效；每张图各取一次数，取不到的说一句原因。
 *
 * ★ 没有编辑权的人「编辑」换成「复制一份」：连同图表拷到自己名下（草稿），之后和原看板没关系。
 * ★ 系统预置的看板（主机与容器）页面上不能改，想改的复制一份。数从指标库来的图每 30 秒自动刷新。
 * ★ 导出：数据（每张图一个工作表）在服务端按你的筛选和权限出；PDF 用浏览器打印（数已经按你的权限画好）。
 */
import { usePathParams } from "@atlas/site";
import { ErrorBox, errorText, Icon, PageHead, PersonAvatar, RowActions } from "@atlas/ui";
import { saveFile } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Dropdown, Modal, Result, Spin, Tooltip } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChartBody, preloadCharts } from "@/components/ChartBody";
import { ChartCard, isLive, useChartData } from "@/components/ChartCard";
import { FailureView } from "@/components/common";
import { FilterBar, defaultValues, type FilterValues } from "@/components/FilterBar";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboard } from "@/lib/hooks";
import type { Chart, Dashboard } from "@/lib/types";

export default function DashboardPage() {
  const { id } = usePathParams("/dashboards/[id]");
  const { data: board, error, isLoading } = useDashboard(id);
  // 看的人改过的筛选值；没改过就用看板的默认值（第一次渲染就是默认值，不会先按空筛选取一遍数）
  const [picked, setPicked] = useState<{ key: string; values: FilterValues } | null>(null);
  const [nonce, setNonce] = useState(0);
  const [big, setBig] = useState<Chart | null>(null);

  useEffect(preloadCharts, []);
  const boardKey = board ? `${board.dashboard_uuid}:${board.version}` : "";
  const values = picked?.key === boardKey ? picked.values : board ? defaultValues(board.filters) : {};
  const setValues = (v: FilterValues) => setPicked({ key: boardKey, values: v });

  if (isLoading) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (error || !board) {
    return <Result status="404" title="看板不存在" subTitle={error ? errorText(error) : undefined} />;
  }
  const gap = board.style.gap ?? 14;
  return (
    <div style={{ background: board.style.bg ?? "var(--bg)", minHeight: "100%" }}>
      <div className="rp-page" style={{ maxWidth: 1440 }}>
        <Head board={board} values={values} onRefresh={() => setNonce((n) => n + 1)} />
        <FilterBar board={board} values={values} onChange={setValues} />
        {board.charts.length === 0 ? (
          <div className="rp-panel rp-empty">
            <Icon name="chart" size={32} />
            <h2>暂无图表</h2>
            {board.editable && (
              <Link href={`/dashboards/${board.dashboard_uuid}/edit`}>
                <Button type="primary">添加图表</Button>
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
                  <Tooltip title="放大">
                    <Button size="small" type="text" icon={<Icon name="expand" size={13} />} onClick={() => setBig(c)} />
                  </Tooltip>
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
  if (!out.ok) return <FailureView failure={out.failure} />;
  if (!out.result) return null;
  return <ChartBody view={chart.view} result={out.result} spark={spark} height={520} />;
}

function Head({ board, values, onRefresh }: { board: Dashboard; values: FilterValues; onRefresh: () => void }) {
  const { message, modal } = App.useApp();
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
      message.success("已复制");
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
      saveFile(blob, name || "导出.xlsx");
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const publish = async (on: boolean) => {
    try {
      await api.post(`/dashboards/${board.dashboard_uuid}/publish`, { published: on, version: board.version });
      await reload();
      message.success(on ? "已发布" : "已撤回为草稿");
    } catch (e) {
      setErr(e);
    }
  };
  const remove = () =>
    modal.confirm({
      title: `删除「${board.name}」？`,
      content: "看板和其中的图表将被删除，且无法恢复。",
      okText: "删除",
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
            <Tooltip title={board.starred ? "取消收藏" : "收藏"}>
              <button
                type="button"
                className="rp-icon-btn"
                onClick={star}
                aria-label={board.starred ? "取消收藏" : "收藏"}
                style={{ color: board.starred ? "#f59e0b" : "var(--fg-4)" }}
              >
                <Icon name="star" size={17} fill={board.starred ? "#f59e0b" : undefined} />
              </button>
            </Tooltip>
            {board.status === "draft" && <span className="rp-pill" data-tone="warn">草稿</span>}
            {board.preset && <span className="rp-pill">系统预置</span>}
          </>
        }
        sub={
          <span className="rp-row" style={{ gap: 6 }}>
            {!board.preset && (
              <>
                <PersonAvatar name={board.owner_name} size={18} />
                {board.owner_name}
                <span>·</span>
                <span title={board.updated_at}>更新于 {relTime(board.updated_at)}</span>
              </>
            )}
            {live && !board.preset && <span>·</span>}
            {live && <span>每 30 秒自动刷新</span>}
          </span>
        }
        extra={
          <>
            <RowActions
              items={[
                board.editable &&
                  (board.status === "published"
                    ? { key: "draft", label: "撤回为草稿", onClick: () => void publish(false) }
                    : { key: "publish", label: "发布", onClick: () => void publish(true) }),
                board.editable && { key: "copy", label: "复制", onClick: () => void copy() },
                board.editable && { key: "delete", label: "删除", danger: true, onClick: remove },
              ]}
            />
            <Tooltip title="刷新数据">
              <Button icon={<Icon name="refresh" size={15} />} onClick={onRefresh} aria-label="刷新数据" />
            </Tooltip>
            <Dropdown
              menu={{
                items: [
                  { key: "data", label: "导出 Excel" },
                  { key: "pdf", label: "打印 / 导出 PDF" },
                ],
                onClick: ({ key }) => (key === "data" ? void exportData() : window.print()),
              }}
            >
              <Button loading={busy} icon={<Icon name="download" size={14} />}>
                导出
              </Button>
            </Dropdown>
            {board.editable ? (
              <Link href={`/dashboards/${board.dashboard_uuid}/edit`} prefetch={false}>
                <Button type="primary" icon={<Icon name="pencil" size={14} />}>
                  编辑
                </Button>
              </Link>
            ) : (
              <Button icon={<Icon name="copy" size={14} />} onClick={copy} loading={busy}>
                复制到我的看板
              </Button>
            )}
          </>
        }
      />
      <ErrorBox error={err} />
    </>
  );
}
