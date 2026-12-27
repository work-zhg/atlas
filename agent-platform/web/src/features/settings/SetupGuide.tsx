"use client";

import { Button, Card, Space, Steps } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useDefaultAgent } from "@/api/agents";
import { useModels } from "@/api/meta";
import { useMgMe } from "@/api/model-gateway";
import { useServiceModels } from "@/api/tenant-settings";
import { SeedModal } from "@/features/settings/DefaultAgentCard";
import { useQueryClient } from "@tanstack/react-query";

export function SetupGuide() {
  const router = useRouter();
  const qc = useQueryClient();
  const { data: mg } = useMgMe();
  const modelsQ = useModels();
  const defaultQ = useDefaultAgent({ waiting: true });
  const serviceQ = useServiceModels();
  const [seeding, setSeeding] = useState(false);

  const defaultId = defaultQ.data?.id;
  useEffect(() => {
    if (defaultId) void qc.invalidateQueries({ queryKey: ["models"] });
  }, [defaultId, qc]);

  const hasModel = (modelsQ.data?.data ?? []).some((m) => m.selectable !== false);
  const hasDefault = !!defaultQ.data;
  const servicesReady = !!serviceQ.data && serviceQ.data.every((s) => s.ready);
  const current = !hasModel ? 0 : !hasDefault ? 1 : servicesReady ? 3 : 2;

  return (
    <Card style={{ width: "100%", maxWidth: 640 }}>
      <div style={{ fontWeight: 600, fontSize: 16 }}>开始使用</div>
      <div style={{ fontSize: 13, color: "var(--fg-3)", margin: "4px 0 16px" }}>
        这是一个新企业，默认的模型和通用助手正在准备，好了这里会自动变成对话框。没有自动准备的，按下面的顺序来。
      </div>
      <Steps
        direction="vertical"
        size="small"
        current={current}
        items={[
          {
            title: "准备一个对话模型",
            description: hasModel ? (
              "已有可用的模型"
            ) : mg?.can_manage ? (
              <>
                <div>从模型市场添加一个（不用准备 Key），或添加供应商账号后登记自己的模型。</div>
                <Space style={{ marginTop: 8 }}>
                  <Button type="primary" size="small" onClick={() => router.push("/models/market")}>
                    去模型市场
                  </Button>
                  <Button size="small" onClick={() => router.push("/models/accounts")}>
                    登记自己的模型
                  </Button>
                </Space>
              </>
            ) : (
              "需要模型管理员在「模型」里添加：请联系有模型管理权限的同事。"
            ),
          },
          {
            title: "创建默认智能体",
            description: hasDefault ? (
              `首页默认使用「${defaultQ.data?.name}」`
            ) : (
              <>
                <div>一键创建通用助手：共享给本企业所有人，并设为首页默认。</div>
                <Button
                  type={hasModel ? "primary" : "default"}
                  size="small"
                  style={{ marginTop: 8 }}
                  disabled={!hasModel}
                  onClick={() => setSeeding(true)}
                >
                  创建通用助手
                </Button>
              </>
            ),
          },
          {
            title: "系统功能用的模型（可选）",
            description: servicesReady ? (
              "会话标题、记忆补记、判断器都已配好"
            ) : (
              <>
                <div>会话标题、记忆补记、自动模式判断器用哪个模型；不配也能对话，这些功能会降级。</div>
                <Button size="small" style={{ marginTop: 8 }} disabled={!hasModel} onClick={() => router.push("/settings")}>
                  去设置
                </Button>
              </>
            ),
          },
        ]}
      />
      <SeedModal
        open={seeding}
        onClose={(r) => {
          setSeeding(false);
          if (r) void qc.invalidateQueries({ queryKey: ["agents"] });
        }}
      />
    </Card>
  );
}
