"use client";

import { errorText, Icon, PageHead, useDebounced, useLeaveGuard } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { MetricFields, QueryEditor, type QueryEditorHandle, ResultPane, ViewFields, Workbench, wrongLine } from "@atlas/views-ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Form, Input, Segmented } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { t } from "@/i18n";
import { api, ENDPOINT } from "@/lib/api";
import { bodyOf, type Draft, exposed, fingerprint, fromTable, fromView, isPromql, type MetricRow, metricRow, namedIn, type Places, sameWriting, startOf } from "@/lib/dataset";
import { columnsQuery, measure, useMeasured, useTables } from "@/lib/hooks";
import type { Connection, Dataset, DatasetColumn, Origin, Visibility } from "@/lib/types";
import { sourceKey, useRun } from "@/lib/useRun";

import styles from "./data.module.css";
import { FieldsCard, MetricsCard } from "./DatasetCards";
import { ORIGIN } from "./DatasetTag";
import { OwnFields } from "./OwnFields";

export interface DatasetEditorProps {
  dataset: Dataset | null;
  start: Draft;
  places: Places<Connection>;
}

type Written = Pick<Draft, "sql" | "metrics">;

const NAME_MOST = 100;
const VISIBILITIES: { value: Visibility; label: string }[] = [
  { value: "private", label: t("dataset.private") },
  { value: "public", label: t("dataset.publicHere") },
];

export function DatasetEditor({ dataset, start, places }: DatasetEditorProps) {
  const router = useRouter();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const { ran, running, run, clear } = useRun();
  const editor = useRef<QueryEditorHandle>(null);
  const wanted = useRef("");
  const [draft, setDraft] = useState(start);
  const [offered, setOffered] = useState<Written | null>(dataset ? null : start);
  const [at, setAt] = useState(0);
  const [picked, setPicked] = useState<string>();
  const [tried, setTried] = useState(false);
  const [refusedName, setRefusedName] = useState("");
  const [saving, setSaving] = useState(false);
  const [left, setLeft] = useState(false);

  useLeaveGuard(!left && fingerprint(draft) !== fingerprint(start));

  const conn = places.conns.find((c) => c.conn_uuid === draft.conn);
  const promql = isPromql(draft.origin, conn?.kind);
  const text = promql ? (draft.metrics[at]?.expr ?? "") : draft.sql;
  const sourceOf = (query: string, from: Pick<Draft, "origin" | "conn"> = draft) => ({ origin: from.origin, conn_uuid: from.conn, query });
  const stale = !ran || ran.source !== sourceKey(sourceOf(text));
  const columns = ran?.result?.columns ?? null;
  const tables = useTables(draft.origin === "own" && !promql ? (draft.conn ?? undefined) : undefined);
  const used = namedIn<{ name: string }>(draft.sql, draft.origin === "own" ? (tables.data ?? []) : places.views)[0]?.name;

  const settled = useDebounced(draft.metrics, 500);
  const ask = useMemo(() => {
    const metrics = settled.filter((m) => m.expr.trim());
    if (promql) return { origin: draft.origin, conn_uuid: draft.conn, query: "", columns: [], metrics };
    if (stale || !columns) return null;
    return { origin: draft.origin, conn_uuid: draft.conn, query: draft.sql, columns: columns.map(({ name, type }) => ({ name, type })), metrics };
  }, [promql, stale, columns, settled, draft.origin, draft.conn, draft.sql]);
  const measured = useMeasured(ask);

  const go = async (query: string, from: Pick<Draft, "origin" | "conn"> = draft) => (query.trim() ? run(sourceOf(query, from)) : (clear(), null));

  useEffect(() => {
    void go(text);
  }, []);

  const change = (patch: Partial<Draft>) => setDraft((held) => ({ ...held, ...patch }));

  const restart = (next: Draft) => {
    setDraft({ ...next, name: draft.name, visibility: draft.visibility });
    setOffered(next);
    setPicked(undefined);
    setAt(0);
    void go(isPromql(next.origin, places.conns.find((c) => c.conn_uuid === next.conn)?.kind) ? (next.metrics[0]?.expr ?? "") : next.sql, next);
  };

  const untouched = !!offered && sameWriting(draft, offered);
  const offer = (written: Written) => {
    change({ ...written, labels: {} });
    setOffered(written);
    void go(written.sql);
  };

  const pickView = (name: string) => {
    setPicked(name);
    const view = places.views.find((v) => v.name === name);
    if (view && untouched) offer(fromView(view));
  };

  const pickTable = async (name: string) => {
    setPicked(name);
    wanted.current = name;
    if (!untouched || !conn) return;
    const found = await qc.fetchQuery(columnsQuery(conn.conn_uuid, name)).catch(() => null);
    if (found && wanted.current === name) offer(fromTable(conn.kind, name, found.columns));
  };

  const pickConn = (id: string) => {
    const kind = places.conns.find((c) => c.conn_uuid === id)?.kind;
    restart({ ...startOf("own", places, null), conn: id, metrics: [metricRow({ rollup: kind === "prometheus" ? "max" : null })] });
  };

  const write = (query: string) => change(promql ? { metrics: draft.metrics.map((m, i) => (i === at ? { ...m, expr: query } : m)) } : { sql: query });

  const edit = (next: number, rows: MetricRow[]) => {
    setAt(next);
    void go(rows[next]?.expr ?? "");
  };

  const refused = (e: unknown) => {
    if (e instanceof ApiError && e.code === "NAME_TAKEN") setRefusedName(draft.name.trim());
    const line = wrongLine(e);
    message.error(errorText(e as Error, line ? t("query.atLine", { line }) : ""));
  };

  const wrongMetric = async (found: DatasetColumn[]): Promise<string | null> => {
    if (draft.metrics.some((m) => !m.name.trim())) return t("metric.enterName");
    const blank = draft.metrics.find((m) => !m.expr.trim());
    if (blank) return t("metric.wrong", { name: blank.name, reason: promql ? t("metric.enterPromql") : t("metric.enterExpression") });
    const seen = await measure({ ...sourceOf(promql ? "" : draft.sql), columns: found.map(({ name, type }) => ({ name, type })), metrics: draft.metrics });
    const bad = draft.metrics.find((m) => seen.get(m.key)?.error);
    return bad ? t("metric.wrong", { name: bad.name, reason: seen.get(bad.key)?.error }) : null;
  };

  const keep = async (found: DatasetColumn[]) => {
    setSaving(true);
    try {
      const body = bodyOf(draft, found);
      const saved = await (dataset ? api.put(`/datasets/${dataset.dataset_uuid}`, { ...body, version: dataset.version }) : api.post("/datasets", body));
      setLeft(true);
      message.success(t("common.saved"));
      void qc.invalidateQueries();
      router.push(`/datasets/${saved.dataset_uuid}`);
    } catch (e) {
      refused(e);
    } finally {
      setSaving(false);
    }
  };

  const widening = (found: DatasetColumn[]): string[] => {
    if (draft.visibility !== "public" || dataset?.visibility === "public") return [];
    const shown = exposed(found, draft.labels);
    const everyone = draft.origin === "view" && namedIn(draft.sql, places.views).some((v) => v.kind === "platform");
    return [
      shown.length ? t("dataset.publicShows", { fields: shown.join(t("common.listSeparator")) }) : "",
      everyone ? t("dataset.publicOthers") : "",
      dataset ? t("dataset.publicClears") : "",
    ].filter(Boolean);
  };

  const save = async () => {
    setTried(true);
    if (!draft.name.trim()) return void message.error(t("common.enterName"));
    setSaving(true);
    try {
      const now = promql ? null : stale ? await go(draft.sql) : ran;
      if (!promql && !now) return void message.error(t("query.enterSql"));
      if (now?.error) return refused(now.error);
      const found = now?.result?.columns ?? [];
      const wrong = await wrongMetric(found);
      if (wrong) return void message.error(wrong);
      const lines = widening(found);
      if (!lines.length) return await keep(found);
      modal.confirm({
        title: t("dataset.makePublic"),
        content: lines.map((line) => <p key={line}>{line}</p>),
        okText: t("dataset.publicAndSave"),
        onOk: () => keep(found),
      });
    } catch (e) {
      refused(e);
    } finally {
      setSaving(false);
    }
  };

  const nameWrong = tried && !draft.name.trim() ? t("common.enterName") : refusedName && refusedName === draft.name.trim() ? t("dataset.nameTaken") : undefined;
  const onlyOwner = dataset?.visibility === "private" && !dataset.owned ? t("dataset.ownerOnly") : undefined;
  const unit = promql ? draft.metrics[at]?.unit : undefined;
  const titled = (c: DatasetColumn) => (promql && c.type === "number" ? c.title : draft.labels[c.name]?.trim() || c.title);

  const refusal: Record<Origin, string | undefined> = {
    view: places.views.length ? undefined : t("dataset.noViews"),
    own: places.conns.length ? undefined : t("source.none"),
    metrics: undefined,
  };
  const origins = (["view", "own", "metrics"] as const).filter((o) => o !== "metrics" || places.metrics || draft.origin === "metrics");
  const insert = (name: string) => editor.current?.insert(name);

  return (
    <>
      <PageHead
        back={dataset ? `/datasets/${dataset.dataset_uuid}` : "/datasets"}
        title={dataset?.name ?? t("dataset.new")}
        extra={
          <Button type="primary" loading={saving} onClick={() => void save()}>
            {t("common.save")}
          </Button>
        }
      />
      <div className={styles.stack}>
        <Card
          title={t("query.title")}
          extra={
            <Button icon={<Icon name="play" size={13} />} loading={running} disabled={!text.trim()} title={text.trim() ? undefined : t("query.writeFirst")} onClick={() => void go(text)}>
              {t("query.run")}
            </Button>
          }
        >
          <Form layout="vertical" component="div" className={styles.basics}>
            <Form.Item required label={t("common.name")} validateStatus={nameWrong ? "error" : undefined} help={nameWrong} className={styles.name}>
              <Input value={draft.name} maxLength={NAME_MOST} placeholder={t("dataset.nameExample")} aria-label={t("common.name")} onChange={(e) => change({ name: e.target.value })} />
            </Form.Item>
            <Form.Item label={t("common.visibility")}>
              <span title={onlyOwner}>
                <Segmented<Visibility> value={draft.visibility} disabled={!!onlyOwner} onChange={(visibility) => change({ visibility })} options={VISIBILITIES} />
              </span>
            </Form.Item>
            <Form.Item label={t("dataset.source")}>
              <span title={dataset ? t("dataset.sourceFixed") : undefined}>
                <Segmented<Origin>
                  value={draft.origin}
                  disabled={!!dataset}
                  onChange={(origin) => restart(startOf(origin, places, null))}
                  options={origins.map((value) => ({
                    value,
                    disabled: value !== draft.origin && !!refusal[value],
                    label: <span title={dataset ? undefined : refusal[value]}>{value === "metrics" ? t("origin.metricsPromql") : ORIGIN[value]}</span>,
                  }))}
                />
              </span>
            </Form.Item>
          </Form>
          <Workbench
            side={
              draft.origin === "view" ? (
                <ViewFields views={places.views} value={picked ?? used} onChange={pickView} onPick={insert} />
              ) : draft.origin === "metrics" ? (
                <MetricFields endpoint={ENDPOINT} onPick={insert} />
              ) : (
                <OwnFields conns={places.conns} conn={conn} table={picked ?? used} fixed={!!dataset} onConn={pickConn} onTable={(name) => void pickTable(name)} onPick={insert} />
              )
            }
          >
            <QueryEditor
              ref={editor}
              language={promql ? "promql" : "sql"}
              value={text}
              label={t("query.title")}
              wrongLine={stale ? undefined : wrongLine(ran.error)}
              onChange={write}
              onRun={() => void go(text)}
            />
            <ResultPane
              language={promql ? "promql" : "sql"}
              running={running}
              stale={stale}
              error={ran?.error}
              result={
                ran?.result
                  ? {
                      columns: ran.result.columns.map((c) => ({ name: c.name, number: c.type === "number", title: titled(c), unit: promql && c.type === "number" ? (unit ?? "") : c.unit })),
                      rows: ran.result.rows.map((cells) => Object.fromEntries(ran.result!.columns.map((c, i) => [c.name, cells[i] ?? null]))),
                      more: ran.result.more,
                      ms: ran.result.ms,
                      until: ran.result.data_until,
                      askedAt: ran.askedAt,
                      executed: ran.result.sent,
                    }
                  : null
              }
            />
          </Workbench>
        </Card>
        <div className={promql ? undefined : styles.two}>
          <MetricsCard
            rows={draft.metrics}
            promql={promql}
            editing={at}
            measured={measured.data}
            ready={promql || !!columns}
            tried={tried}
            onChange={(metrics) => change({ metrics })}
            onEdit={edit}
          />
          {!promql && <FieldsCard columns={columns} labels={draft.labels} onChange={(labels) => change({ labels })} />}
        </div>
      </div>
    </>
  );
}
