"use client";

/**
 * 看一个看板（概要设计 §7）：最上面一排筛选器对所有图生效；每张图各取一次数，取不到的说一句原因。
 *
 * ★ 没有编辑权的人「编辑」换成「复制一份」：连同图表拷到自己名下（草稿），之后和原看板没关系。
 * ★ 导出：数据（每张图一个工作表）在服务端按你的筛选和权限出；PDF 用浏览器打印（数已经按你的权限画好）。
 */
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Dropdown, Modal, Result, Spin, Tooltip } from "antd";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChartBody } from "@/components/ChartBody";
import { ChartCard, useChartData } from "@/components/ChartCard";
import { Avatar, ErrorBox, FailureView, download, errorText } from "@/components/common";
import { FilterBar, defaultValues, type FilterValues } from "@/components/FilterBar";
import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useDashboard } from "@/lib/hooks";
import type { Chart, Dashboard } from "@/lib/types";

export default function DashboardPage() {
  const { id } = useParams<{ id: string }>();
  const { data: board, error, isLoading } = useDashboard(id);
  const [values, setValues] = useState<FilterValues>({});
  const [nonce, setNonce] = useState(0);
  const [big, setBig] = useState<Chart | null>(null);

  useEffect(() => {
    if (board) setValues(defaultValues(board.filters));
  }, [board?.dashboard_uuid, board?.version]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (error || !board) {
    return <Result status="404" title="看板不存在" subTitle={error ? errorText(error) : undefined} />;
  }
  const gap = board.style.gap ?? 14;
  return (
    <div style={{ background: board.style.bg ?? "var(--bg)", minHeight: "100%" }}>
      <div className="rp-page" style={{ maxWidth: 1440 }}>
        <Head board={board} values={values} onRefresh={() => setNonce((n) => n + 1)} />
        <FilterBar
          board={board}
          values={values}
          onChange={setValues}
          right={
            <span className="rp-xs rp-muted rp-row" style={{ gap: 4 }}>
              <Icon name="clock" size={13} />
              同一条查询 5 分钟内共用结果；「刷新」重新查
            </span>
          }
        />
        {board.charts.length === 0 ? (
          <div className="rp-panel rp-empty">
            <Icon name="chart" size={32} />
            <h2>这个看板还没有图</h2>
            {board.editable && (
              <Link href={`/dashboards/${board.dashboard_uuid}/edit`}>
                <Button type="primary">去排版、加图</Button>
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
  const { main, spark } = useChartData(board.dashboard_uuid, chart, values, 0);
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
      const d = await api.post<Dashboard>(`/dashboards/${board.dashboard_uuid}/copy`, {});
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
      message.success("已复制到你名下（草稿）");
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
      const { blob, name } = await api.download(`/dashboards/${board.dashboard_uuid}/export`, { filters: values });
      download(blob, name);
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
      message.success(on ? "已发布：企业里所有人都能打开" : "已撤回成草稿：只有你看得到");
    } catch (e) {
      setErr(e);
    }
  };
  const remove = () =>
    modal.confirm({
      title: `删除看板「${board.name}」？`,
      content: "它的图表会一起删掉，删了找不回来。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        await api.delete(`/dashboards/${board.dashboard_uuid}`);
        await qc.invalidateQueries({ queryKey: ["dashboards"] });
        router.replace("/dashboards");
      },
    });
  return (
    <>
      <div className="rp-crumbs">
        <Link href="/dashboards">看板</Link>
        {board.group && (
          <>
            <Icon name="right" size={12} />
            {board.group}
          </>
        )}
      </div>
      <div className="rp-page-head">
        <div className="rp-grow">
          <h1>
            {board.name}
            <Tooltip title={board.starred ? "取消收藏" : "收藏"}>
              <button
                type="button"
                onClick={star}
                aria-label="收藏"
                style={{ border: 0, background: "none", cursor: "pointer", color: board.starred ? "#f59e0b" : "var(--fg-4)" }}
              >
                <Icon name="star" size={18} fill={board.starred ? "#f59e0b" : undefined} />
              </button>
            </Tooltip>
            {board.status === "draft" && <span className="rp-pill" data-tone="warn">草稿</span>}
          </h1>
          <div className="sub">
            <Avatar name={board.owner_name} size={18} />
            {board.owner_name} · 更新于 {timeAgo(board.updated_at)} ·{" "}
            {board.status === "published" ? "已发布，企业内所有人可见" : "草稿，只有你看得到"}
            {board.description && <> · {board.description}</>}
          </div>
        </div>
        <Button icon={<Icon name="refresh" size={14} />} onClick={onRefresh}>
          刷新
        </Button>
        <Dropdown
          menu={{
            items: [
              { key: "data", icon: <Icon name="download" size={14} />, label: "导出数据（Excel，每张图一页）" },
              { key: "pdf", icon: <Icon name="download" size={14} />, label: "打印 / 存成 PDF" },
            ],
            onClick: ({ key }) => (key === "data" ? void exportData() : window.print()),
          }}
        >
          <Button loading={busy}>
            导出 <Icon name="down" size={13} />
          </Button>
        </Dropdown>
        {board.editable ? (
          <Link href={`/dashboards/${board.dashboard_uuid}/edit`}>
            <Button type="primary" icon={<Icon name="pencil" size={14} />}>
              编辑
            </Button>
          </Link>
        ) : (
          <Tooltip title="你不能改这个看板：复制一份到自己名下再改">
            <Button type="primary" icon={<Icon name="copy" size={14} />} onClick={copy} loading={busy}>
              复制一份
            </Button>
          </Tooltip>
        )}
        {board.editable && (
          <Dropdown
            menu={{
              items: [
                board.status === "published"
                  ? { key: "draft", label: "撤回成草稿" }
                  : { key: "publish", label: "发布" },
                { key: "copy", label: "复制一份" },
                { type: "divider" },
                { key: "delete", danger: true, label: "删除看板" },
              ],
              onClick: ({ key }) => {
                if (key === "publish") void publish(true);
                else if (key === "draft") void publish(false);
                else if (key === "copy") void copy();
                else if (key === "delete") remove();
              },
            }}
          >
            <Button type="text" icon={<Icon name="more" size={16} />} aria-label="更多" />
          </Dropdown>
        )}
      </div>
      <ErrorBox error={err} />
    </>
  );
}
