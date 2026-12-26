"use client";

import type { AccountOut, CodeOut } from "@atlas/api-types/message";
import { copyText, DataTable, errorText, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Modal, Tag } from "antd";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { when } from "@/lib/format";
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
    message.success("验证成功");
  }, [verifying, target, message]);

  const unlink = (a: AccountOut) =>
    modal.confirm({
      title: `解除绑定${a.channel_name}账号？`,
      content: "解除后需重新验证，才能继续与机器人对话。",
      okText: "解除绑定",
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
    <>
      <PageHead title="我的渠道账号" />
      <DataTable<AccountOut>
        rowKey="channel"
        dataSource={accounts.data}
        loading={accounts.isLoading}
        error={accounts.error}
        onRetry={() => void accounts.refetch()}
        empty="暂无可用渠道"
        columns={[
          { title: "渠道", minWidth: 160, render: (_, a) => <NameCell name={a.channel_name} /> },
          { title: "账号", minWidth: 160, render: (_, a) => (a.linked && a.display_name) || "—" },
          { title: "状态", width: 120, render: (_, a) => (a.linked ? <Tag color="success">已验证</Tag> : <Tag>未验证</Tag>) },
          { title: "验证时间", width: 200, render: (_, a) => when(a.verified_at) },
          {
            title: "操作",
            width: 110,
            render: (_, a) => (
              <RowActions
                items={[
                  a.linked
                    ? { key: "unlink", label: "解除绑定", danger: true, onClick: () => unlink(a) }
                    : {
                        key: "verify",
                        label: "验证",
                        primary: true,
                        loading: begin.isPending && begin.variables === a.channel,
                        onClick: () => begin.mutate(a.channel),
                      },
                ]}
              />
            ),
          },
        ]}
      />
      <Modal open={verifying !== null} width={420} title={`验证${target?.channel_name ?? ""}账号`} footer={null} onCancel={() => setVerifying(null)}>
        <div className="ms-verify">
          在{target?.channel_name}中将验证码发送给机器人
          <div className="ms-code">{verifying?.code}</div>
          <Button
            onClick={async () => {
              if (verifying && (await copyText(verifying.code))) message.success("已复制");
            }}
          >
            复制验证码
          </Button>
          <span className="ms-sub">{Math.round((verifying?.expires_in ?? 0) / 60)} 分钟内有效</span>
        </div>
      </Modal>
    </>
  );
}
