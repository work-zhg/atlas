"use client";

/**
 * 监控告警 · 编辑一条告警：查什么数、多少算超、通知谁，三块在一页；右边试运行。
 * 存草稿不影响正在用的那一版，发布才生效。
 */
import { ErrorBox, PageHead, errorText } from "@atlas/ui";
import { App, Button, Card, ConfigProvider, Input, Skeleton } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import styles from "@/components/edit.module.css";
import { blank, filled, problemAt, type Draft } from "@/components/form";
import { MetricForm, Wrong } from "@/components/MetricForm";
import { PreviewPanel } from "@/components/PreviewPanel";
import { RouteForm } from "@/components/RouteForm";
import { RuleForm } from "@/components/RuleForm";
import { StateTags } from "@/components/tags";
import { ADMIN_TIP, useAct, useConfig, useConfigs, useMonitoring, type AlertConfig, type Preview, type Problem } from "@/lib/monitoring";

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
  // 新建时要知道有没有分析库
  const list = useConfigs("", 1);
  const q = id ? config : list;
  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  if (id ? !config.data : !list.data) return <Skeleton active />;
  const sqlOpen = (id ? config.data?.sql_open : list.data?.sql_open) ?? false;
  return <Editor key={id ?? "new"} id={id} config={id ? config.data : undefined} sqlOpen={sqlOpen} />;
}

/** 发布被拒时，后端把哪几处没填对放在 details.problems */
function problemsOf(e: unknown): Problem[] {
  const found = (e as { details?: { problems?: Problem[] } } | null)?.details?.problems;
  return Array.isArray(found) ? found : [];
}

function Editor({ id, config, sqlOpen }: { id: string | null; config: AlertConfig | undefined; sqlOpen: boolean }) {
  const router = useRouter();
  const { api, owner } = useMonitoring();
  const { modal, message } = App.useApp();
  const act = useAct();
  const [draft, setDraft] = useState<Draft>(() => {
    const from = config?.draft ?? config?.live;
    return from ? filled(from) : blank(sqlOpen ? "sql" : "promql");
  });
  const [touched, setTouched] = useState(false);
  const [problems, setProblems] = useState<Problem[]>([]);
  const [result, setResult] = useState<Preview | null>(null);
  const [failed, setFailed] = useState<unknown>(null);
  // 新建的存过一次就有了：再存、再发布还是它，不会又建一条
  const [own, setOwn] = useState(id);
  const [busy, setBusy] = useState<"preview" | "save" | "publish" | null>(null);

  const change = (part: Partial<Draft>) => {
    setDraft((d) => ({ ...d, ...part }));
    setTouched(true);
    // 换了数据来源，刚才查出来的就不是它的了
    if (part.source) setResult(null);
  };

  // 没存就关页面，浏览器问一声
  useEffect(() => {
    if (!touched) return;
    const ask = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [touched]);

  const preview = async () => {
    setBusy("preview");
    setFailed(null);
    try {
      const found = await api!.post("/monitoring/preview", { definition: draft, backtest: draft.source === "promql" });
      setResult(found);
      setProblems(found.problems);
    } catch (e) {
      setResult(null);
      setFailed(e);
    } finally {
      setBusy(null);
    }
  };

  /** 存成草稿，返回编号 */
  const store = async (): Promise<string> => {
    if (own) {
      await api!.put(`/monitoring/configs/${own}`, draft);
      return own;
    }
    const { config_uuid } = await api!.post("/monitoring/configs", draft);
    setOwn(config_uuid);
    return config_uuid;
  };

  const save = async () => {
    setBusy("save");
    let saved = "";
    const ok = await act(async () => {
      saved = await store();
    }, "已存成草稿，发布以后才生效");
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
      await api!.post(`/monitoring/configs/${saved}/publish`);
      message.success("正在生效，一般一两分钟");
      await act(async () => {}); // 只刷新列表
      router.push("/configs");
    } catch (e) {
      setProblems(problemsOf(e));
      message.error(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const discard = () =>
    modal.confirm({
      title: "放弃没发布的修改？",
      content: "回到正在用的那一版。",
      okText: "放弃修改",
      okButtonProps: { danger: true },
      onOk: async () => {
        if (await act((a) => a.del(`/monitoring/configs/${id!}/draft`), "已放弃")) {
          setTouched(false);
          router.push("/configs");
        }
      },
    });

  const publishable = touched || !config?.live || !!config.draft;
  return (
    <>
      <PageHead
        back="/configs"
        title={config ? config.name : "新建告警"}
        tags={config && <StateTags row={{ state: config.state, release: config.release, dirty: !!config.draft }} />}
        sub={owner ? "改完先试运行，再发布。没发布之前，正在用的那一版不变" : ADMIN_TIP}
        extra={
          owner && (
            <>
              {config?.live && config.draft && <Button onClick={discard}>放弃修改</Button>}
              <Button loading={busy === "save"} disabled={!!busy || !touched} onClick={() => void save()}>
                存草稿
              </Button>
              <Button type="primary" loading={busy === "publish"} disabled={!!busy || !publishable} title={publishable ? undefined : "没有要发布的修改"} onClick={() => void publish()}>
                发布
              </Button>
            </>
          )
        }
      />
      <div className={styles.grid}>
        <ConfigProvider componentDisabled={!owner}>
          {/* 样式放在外层：antd 的卡片会盖掉直接加在它身上的间距和定位 */}
          <div className={styles.sections}>
            <Card size="small">
              <Input
                aria-label="名称"
                size="large"
                value={draft.name}
                maxLength={60}
                status={problemAt(problems, "name") ? "error" : undefined}
                placeholder="名称，如 企业本月模型费用偏高"
                onChange={(e) => change({ name: e.target.value })}
              />
              <Wrong>{problemAt(problems, "name")}</Wrong>
            </Card>
            <Card size="small" title="查什么数">
              <MetricForm draft={draft} change={change} sqlOpen={sqlOpen} result={result} problems={problems} />
            </Card>
            <Card size="small" title="多少算超">
              <RuleForm draft={draft} change={change} result={result} problems={problems} />
              <Wrong>{problemAt(problems, "rules")}</Wrong>
            </Card>
            <Card size="small" title="通知谁">
              <RouteForm draft={draft} change={change} problems={problems} />
            </Card>
          </div>
        </ConfigProvider>
        {owner && (
          <div className={styles.side}>
            <Card
              size="small"
              title="试运行"
              extra={
                <Button size="small" loading={busy === "preview"} disabled={!!busy || !draft.query.trim()} onClick={() => void preview()}>
                  试运行
                </Button>
              }
            >
              <PreviewPanel result={result} error={failed} onRetry={() => void preview()} />
            </Card>
          </div>
        )}
      </div>
    </>
  );
}
