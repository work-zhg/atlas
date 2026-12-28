"use client";

import { ErrorBox, errorText, PageHead, RowActions } from "@atlas/ui";
import { App, Button, Card, Form, Input, Skeleton } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import styles from "@/components/edit.module.css";
import { blank, type Draft, filled, newRoute, newRule, problemAt } from "@/components/form";
import { Add, MetricForm } from "@/components/MetricForm";
import { PreviewDrawer } from "@/components/PreviewDrawer";
import { RouteForm } from "@/components/RouteForm";
import { RuleForm } from "@/components/RuleForm";
import { StateTags } from "@/components/tags";
import { VersionsDrawer } from "@/components/VersionsDrawer";
import { monitoring, useCan } from "@/lib/api";
import { type AlertConfig, type Preview, type Problem, useAct, useConfig, useConfigs, useRefresh } from "@/lib/monitoring";

export default function Page() {
  return (
    <Suspense>
      <EditPage />
    </Suspense>
  );
}

function EditPage() {
  const id = useSearchParams().get("id");
  const config = useConfig(id);
  const list = useConfigs("", 1, !id);
  const q = id ? config : list;
  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  if (id ? !config.data : !list.data) return <Skeleton active />;
  const sqlOpen = (id ? config.data?.sql_open : list.data?.sql_open) ?? false;
  return <Editor key={id ?? "new"} id={id} config={id ? config.data : undefined} sqlOpen={sqlOpen} />;
}

function problemsOf(e: unknown): Problem[] {
  const found = (e as { details?: { problems?: Problem[] } } | null)?.details?.problems;
  return Array.isArray(found) ? found : [];
}

function Editor({ id, config, sqlOpen }: { id: string | null; config: AlertConfig | undefined; sqlOpen: boolean }) {
  const router = useRouter();
  const can = useCan();
  const { modal, message } = App.useApp();
  const act = useAct();
  const refresh = useRefresh();
  const [draft, setDraft] = useState<Draft>(() => {
    const from = config?.draft ?? config?.live;
    return from ? filled(from) : blank(sqlOpen ? "sql" : "promql");
  });
  const [touched, setTouched] = useState(false);
  const [problems, setProblems] = useState<Problem[]>([]);
  const [result, setResult] = useState<Preview | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  const [own, setOwn] = useState(id);
  const [busy, setBusy] = useState<"preview" | "save" | "publish" | null>(null);
  const [panel, setPanel] = useState<"preview" | "versions" | null>(null);

  const change = (part: Partial<Draft>) => {
    setDraft((d) => ({ ...d, ...part }));
    setTouched(true);
    if (part.source) setResult(null);
  };

  useEffect(() => {
    if (!touched) return;
    const ask = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [touched]);

  const preview = async () => {
    setPanel("preview");
    setBusy("preview");
    setFailed(null);
    try {
      const found = await monitoring.post("/monitoring/preview", { definition: draft, backtest: draft.source === "promql" });
      setResult(found);
      setProblems(found.problems);
    } catch (e) {
      setResult(null);
      setFailed(e);
    } finally {
      setBusy(null);
    }
  };

  const store = async (): Promise<string> => {
    if (own) {
      await monitoring.put(`/monitoring/configs/${own}`, draft);
      return own;
    }
    const { config_uuid } = await monitoring.post("/monitoring/configs", draft);
    setOwn(config_uuid);
    return config_uuid;
  };

  const save = async () => {
    setBusy("save");
    let saved = "";
    const ok = await act(async () => {
      saved = await store();
    }, "草稿已保存");
    setBusy(null);
    if (!ok) return;
    setTouched(false);
    if (!id) router.replace(`/configs/edit?id=${saved}`);
  };

  const publish = async () => {
    setBusy("publish");
    try {
      const saved = await store();
      setTouched(false);
      await monitoring.post(`/monitoring/configs/${saved}/publish`);
      message.success("已发布，预计 1～2 分钟生效");
      router.push("/configs");
    } catch (e) {
      setProblems(problemsOf(e));
      message.error(errorText(e));
    } finally {
      await refresh();
      setBusy(null);
    }
  };

  const discard = () =>
    modal.confirm({
      title: "放弃未发布的修改？",
      content: "修改将被删除，已发布的版本不受影响。",
      okText: "放弃修改",
      okButtonProps: { danger: true },
      onOk: async () => {
        if (await act(() => monitoring.del(`/monitoring/configs/${id!}/draft`), "已放弃修改")) {
          setTouched(false);
          router.push("/configs");
        }
      },
    });

  const publishable = touched || !config?.live || !!config.draft;
  const nameProblem = problemAt(problems, "name");
  return (
    <>
      <PageHead
        back="/configs"
        title={config ? config.name : "新建规则"}
        tags={config && <StateTags row={{ state: config.state, release: config.release, dirty: !!config.draft }} />}
        extra={
          <>
            <Button disabled={!can.own || !!busy || !draft.query.trim()} title={can.ownHint} loading={busy === "preview"} onClick={() => void preview()}>
              试运行
            </Button>
            <Button disabled={!can.own || !!busy || !touched} title={can.ownHint} loading={busy === "save"} onClick={() => void save()}>
              保存草稿
            </Button>
            <Button type="primary" disabled={!can.own || !!busy || !publishable} title={can.ownHint} loading={busy === "publish"} onClick={() => void publish()}>
              发布
            </Button>
            {config && config.state !== "draft" && (
              <RowActions
                items={[
                  { key: "versions", label: "版本记录", onClick: () => setPanel("versions") },
                  !!config.live && !!config.draft && { key: "discard", label: "放弃修改", danger: true, disabled: !can.own, hint: can.ownHint, onClick: discard },
                ]}
              />
            )}
          </>
        }
      />
      <Form component={false} layout="vertical" disabled={!can.own}>
        <div className={styles.sections}>
          <Card title="数据查询">
            <Form.Item label="规则名称" required validateStatus={nameProblem ? "error" : undefined} help={nameProblem || undefined}>
              <Input aria-label="规则名称" value={draft.name} maxLength={60} placeholder="例如：企业本月模型费用超限" onChange={(e) => change({ name: e.target.value })} />
            </Form.Item>
            <MetricForm draft={draft} change={change} sqlOpen={sqlOpen} result={result} problems={problems} />
          </Card>
          <Card title="触发条件" extra={<Add onClick={() => change({ rules: [...draft.rules, newRule()] })}>添加条件</Add>}>
            <RuleForm draft={draft} change={change} problems={problems} />
          </Card>
          <Card title="通知策略" extra={<Add onClick={() => change({ routes: [...draft.routes, newRoute()] })}>添加接收对象</Add>}>
            <RouteForm draft={draft} change={change} problems={problems} />
          </Card>
        </div>
      </Form>
      {panel === "preview" && <PreviewDrawer draft={draft} busy={busy === "preview"} result={result} error={failed} onRetry={() => void preview()} onClose={() => setPanel(null)} />}
      {panel === "versions" && config && <VersionsDrawer config={config} onClose={() => setPanel(null)} />}
    </>
  );
}
