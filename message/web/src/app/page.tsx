"use client";

import type { AccountOut, CodeOut } from "@atlas/api-types/message";
import { copyText, EmptyState, ErrorBox, errorText, PageHead } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Modal, Spin } from "antd";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useMyAccounts } from "@/lib/hooks";

export default function AccountsPage() {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [verifying, setVerifying] = useState<(CodeOut & { channel: string }) | null>(null);
  const accounts = useMyAccounts(verifying !== null);
  const target = accounts.data?.find((a) => a.channel === verifying?.channel);

  const begin = useMutation({
    mutationFn: async (channel: string) => ({ channel, ...(await api.post(`/me/accounts/${channel}/code`)) }),
    onSuccess: setVerifying,
    onError: (e) => message.error(errorText(e)),
  });

  useEffect(() => {
    if (!verifying || !target?.linked) return;
    setVerifying(null);
    message.success("验证通过");
  }, [verifying, target, message]);

  const unlink = (a: AccountOut) =>
    modal.confirm({
      title: `解除${a.channel_name}账号？`,
      content: "解除后，机器人不再处理这个账号发来的消息，直到重新验证。",
      okText: "解除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/me/accounts/${a.channel}`);
          await qc.invalidateQueries({ queryKey: ["accounts"] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <div className="ms-page">
      <PageHead title="我的渠道账号" sub="验证后，可以在对应的渠道里和机器人对话" />
      <ErrorBox error={accounts.error} onRetry={() => void accounts.refetch()} />
      {accounts.isLoading && <Spin />}
      {accounts.data?.length === 0 && <EmptyState>还没有接入渠道</EmptyState>}
      {accounts.data?.map((a) => (
        <div key={a.channel} className="ms-account">
          <div>
            <b>{a.channel_name}</b>
            <div className="ms-muted">
              {a.linked
                ? `已验证：${a.display_name || "—"} · ${a.verified_at ? new Date(a.verified_at).toLocaleString("zh-CN") : ""}`
                : "未验证"}
            </div>
          </div>
          {a.linked ? (
            <Button danger onClick={() => unlink(a)}>
              解除
            </Button>
          ) : (
            <Button
              type="primary"
              loading={begin.isPending && begin.variables === a.channel}
              onClick={() => begin.mutate(a.channel)}
            >
              获取验证码
            </Button>
          )}
        </div>
      ))}
      <Modal
        open={verifying !== null}
        title={`验证${target?.channel_name ?? ""}账号`}
        footer={null}
        onCancel={() => setVerifying(null)}
      >
        <p>在{target?.channel_name}里找到机器人，单独把验证码发给它：</p>
        <div className="ms-code">{verifying?.code}</div>
        <p style={{ textAlign: "center" }}>
          <Button
            onClick={async () => {
              if (verifying && (await copyText(verifying.code))) message.success("已复制");
            }}
          >
            复制
          </Button>
        </p>
        <p className="ms-muted ms-xs">
          {Math.round((verifying?.expires_in ?? 0) / 60)} 分钟内有效，只能用一次。请不要发给其他人。
        </p>
      </Modal>
    </div>
  );
}
