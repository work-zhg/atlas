"use client";

/**
 * 根密钥：左边是来源和文件里的每把根密钥各包着几份材料；右边是换根四步，当前做到哪一步。
 * 只有第 3 步（重新包材料）在页面上点（「全部密钥」Owner），其余是运维在 Secret 和部署上做。
 * 旧根密钥包着 0 份时提示「可以从 Secret 里去掉」；库里有材料、文件里却没有那把根密钥时标红。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Modal, Table, Tag } from "antd";
import { useState } from "react";

import { ErrorBox, Mono, PageHead, TipButton } from "@/components/common";
import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import type { RootStatus } from "@/lib/types";

type Row = RootStatus["roots"][number];

export default function RootPage() {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [asking, setAsking] = useState(false);
  const q = useQuery({ queryKey: ["root"], queryFn: () => api.get<RootStatus>("/root") });
  const rewrap = useMutation({
    mutationFn: () => api.post<{ rewrapped: number; current: string; remaining: number }>("/root/rewrap"),
    onSuccess: (r) => {
      setAsking(false);
      void qc.invalidateQueries({ queryKey: ["root"] });
      message.success(
        r.remaining ? `重新包了 ${r.rewrapped} 份，还剩 ${r.remaining} 份，再点一次接着做` : `${r.rewrapped} 份材料都改用 ${r.current} 包好了`,
      );
    },
  });

  const s = q.data;
  const old = (s?.roots ?? []).filter((r) => !r.current);
  const oldMaterials = old.reduce((n, r) => n + r.materials, 0);
  const missing = (s?.roots ?? []).filter((r) => r.missing && r.materials > 0);
  // 换根做到哪一步：文件里只有一把 → 平时；有旧的还包着材料 → 第 3 步；旧的都 0 份 → 第 4 步
  const step = !s || s.roots.length <= 1 ? 0 : oldMaterials > 0 ? 3 : 4;

  return (
    <>
      <PageHead title="根密钥" sub="包各版本材料用的钥匙。换根只重新包材料，应用里的密文一个字都不用改" />
      <ErrorBox error={q.error} />
      {missing.map((r) => (
        <Alert
          key={r.id}
          type="error"
          showIcon
          style={{ marginBottom: 12 }}
          message={`库里有 ${r.materials} 份材料是 ${r.id} 包的，但根密钥文件里没有 ${r.id}：这些版本现在解不开。把 ${r.id} 放回 Secret 再滚动重启。`}
        />
      ))}
      {s && (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0,1.1fr) minmax(0,1fr)", gap: 16, alignItems: "start" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <Card size="small" title="从哪来">
              <dl className="kms-kv">
                <dt>来源</dt>
                <dd>
                  <Mono>{s.source}</Mono>
                  <Tag>只读文件</Tag>
                </dd>
                <dt>挂载路径</dt>
                <dd>
                  <Mono>{s.path}</Mono>
                  <span className="kms-xs kms-muted">只有 KMS 的 Pod 挂</span>
                </dd>
                <dt>当前根密钥</dt>
                <dd>
                  <Mono>{s.current}</Mono>
                  <span className="kms-xs kms-muted">本页由副本 {s.instance} 回答</span>
                </dd>
                <dt>版本材料</dt>
                <dd>{s.materials} 份（已销毁的版本没有材料）</dd>
              </dl>
            </Card>
            <Card size="small" title="文件里的根密钥" extra={<span className="kms-xs kms-muted">第一把是当前的，包新材料用</span>}>
              <Table<Row>
                size="small"
                rowKey="id"
                pagination={false}
                dataSource={s.roots}
                columns={[
                  { title: "编号", dataIndex: "id", render: (id: string) => <b className="kms-mono">{id}</b> },
                  {
                    title: "用途",
                    render: (_, r) =>
                      r.missing ? (
                        <Tag color="error">文件里没有</Tag>
                      ) : r.current ? (
                        <Tag color="purple">当前 · 包新的</Tag>
                      ) : (
                        <Tag>旧的 · 只用来解</Tag>
                      ),
                  },
                  {
                    title: "包着几份材料",
                    render: (_, r) => (
                      <span className="kms-row">
                        <span className="kms-rootbar">
                          <i
                            style={{
                              width: `${s.materials ? (r.materials / s.materials) * 100 : 0}%`,
                              background: r.current ? "var(--primary)" : "var(--warning)",
                            }}
                          />
                        </span>
                        <span className="kms-sm kms-nw">{r.materials} 份</span>
                      </span>
                    ),
                  },
                  {
                    title: "",
                    render: (_, r) =>
                      !r.current && !r.missing && r.materials === 0 ? (
                        <span className="kms-hint" data-tone="ok">
                          <Icon name="checkCircle" size={14} />
                          可以从 Secret 里去掉
                        </span>
                      ) : null,
                  },
                ]}
              />
            </Card>
          </div>
          <Card size="small" title="换根怎么做">
            <div className="kms-steps">
              <Step n={1} state={step >= 3 ? "done" : ""} title="在 Secret 里加新根密钥，放最前">
                运维生成 32 字节随机数（<Mono>python -m atlas_kms root new r3</Mono>）；旧的留在后面
              </Step>
              <Step n={2} state={step >= 3 ? "done" : ""} title="滚动重启 KMS 的两个副本">
                从此新材料用新根密钥包；旧材料按编号用旧的解
              </Step>
              <Step n={3} state={step === 4 ? "done" : step === 3 ? "now" : ""} title="重新包材料">
                把旧根密钥包的材料都改用当前的包；几秒做完，可中断续跑
                {step === 3 && <div className="kms-xs kms-muted">旧的还包着 {oldMaterials} 份</div>}
                <div style={{ marginTop: 8 }}>
                  <TipButton
                    title={!s.can_rewrap ? "要「全部密钥」Owner" : step !== 3 ? "没有要重新包的：所有材料都由当前根密钥包着" : undefined}
                  >
                    <Button
                      size="small"
                      type={step === 3 ? "primary" : "default"}
                      icon={<Icon name="refresh" size={14} />}
                      disabled={step !== 3 || !s.can_rewrap}
                      onClick={() => setAsking(true)}
                    >
                      重新包材料
                    </Button>
                  </TipButton>
                </div>
              </Step>
              <Step n={4} state={step === 4 ? "now" : ""} title="从 Secret 去掉旧的，再滚动重启">
                旧根密钥包着 0 份时才去掉；之后旧 Secret 的备份泄露也解不开现在的材料
              </Step>
            </div>
            <Alert
              style={{ marginTop: 16 }}
              type="info"
              showIcon={false}
              message="文件里一把根密钥都没有时 KMS 启动失败，不会带病运行。以后要把根密钥放进云 KMS，也是这四步：加一种来源，再换一次根。"
            />
          </Card>
        </div>
      )}
      <Modal
        open={asking}
        title="用当前根密钥重新包材料"
        okText="开始"
        cancelText="取消"
        onCancel={() => setAsking(false)}
        onOk={() => rewrap.mutate()}
        okButtonProps={{ loading: rewrap.isPending }}
      >
        <ErrorBox error={rewrap.error} />
        <p>
          把 {old.map((r) => r.id).join("、")} 包着的 {oldMaterials} 份版本材料解开、再用 {s?.current} 包好。材料本身不变，应用里的密文不用动。
        </p>
        <ul className="kms-sm" style={{ paddingLeft: 18, color: "var(--fg-2)" }}>
          <li>分批做，几秒完成；中途停了再点接着做</li>
          <li>做完后这里会显示旧的包着 0 份，再从 Secret 里去掉它</li>
        </ul>
      </Modal>
    </>
  );
}

function Step({ n, state, title, children }: { n: number; state: "" | "done" | "now"; title: string; children: React.ReactNode }) {
  return (
    <div className="kms-step">
      <span className="n" data-state={state || undefined}>
        {state === "done" ? <Icon name="check" size={13} /> : n}
      </span>
      <div className="kms-grow">
        <b>{title}</b>
        <div className="kms-sm kms-muted">{children}</div>
      </div>
    </div>
  );
}
