"use client";

import type { AccountOut, CodeOut } from "@atlas/api-types/message";
import { copyText, DataTable, errorText, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Modal, Tag } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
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
    message.success(t("my.verified"));
  }, [verifying, target, message]);

  const unlink = (a: AccountOut) =>
    modal.confirm({
      title: t("my.confirmUnbind", { channel: a.channel_name }),
      content: t("my.unbindEffect"),
      okText: t("my.unbind"),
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
      <PageHead title={t("my.title")} />
      <DataTable<AccountOut>
        rowKey="channel"
        dataSource={accounts.data}
        loading={accounts.isLoading}
        error={accounts.error}
        onRetry={() => void accounts.refetch()}
        empty={t("my.none")}
        columns={[
          { title: t("bot.channel"), minWidth: 160, render: (_, a) => <NameCell name={a.channel_name} /> },
          { title: t("common.account"), minWidth: 160, render: (_, a) => (a.linked && a.display_name) || "—" },
          { title: t("common.status"), width: 120, render: (_, a) => (a.linked ? <Tag color="success">{t("my.isVerified")}</Tag> : <Tag>{t("my.notVerified")}</Tag>) },
          { title: t("my.verifiedAt"), width: 200, render: (_, a) => when(a.verified_at) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, a) => (
              <RowActions
                items={[
                  a.linked
                    ? { key: "unlink", label: t("my.unbind"), danger: true, onClick: () => unlink(a) }
                    : {
                        key: "verify",
                        label: t("my.verify"),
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
      <Modal open={verifying !== null} width={420} title={t("my.verifyTitle", { channel: target?.channel_name ?? "" })} footer={null} onCancel={() => setVerifying(null)}>
        <div className="ms-verify">
          {t("my.sendCode", { channel: target?.channel_name })}
          <div className="ms-code">{verifying?.code}</div>
          <Button
            onClick={async () => {
              if (verifying && (await copyText(verifying.code))) message.success(t("common.copied"));
            }}
          >
            {t("my.copyCode")}
          </Button>
          <span className="ms-sub">{t("my.expiresIn", { count: Math.round((verifying?.expires_in ?? 0) / 60) })}</span>
        </div>
      </Modal>
    </>
  );
}
