"use client";

import { dateTime, DataTable, errorText, RowActions } from "@atlas/ui";
import { Alert, App as AntdApp, Tag } from "antd";

import { type BrowserLogin, useBrowserLogins, useForgetLogin } from "@atlas/chat-ui/src/api/browser";
import { ApiError } from "@atlas/web-core";

import { t } from "@/i18n";

export function BrowserLogins() {
  const { modal, message } = AntdApp.useApp();
  const logins = useBrowserLogins();
  const forget = useForgetLogin();

  if (logins.error instanceof ApiError && logins.error.code === "BROWSER_DISABLED") {
    return <Alert type="info" showIcon message={t("logins.unavailable")} />;
  }

  const remove = (row: BrowserLogin) =>
    modal.confirm({
      title: t("logins.confirmDelete", { site: row.site }),
      content: t("logins.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        forget.mutateAsync(row.site).then(
          () => message.success(t("logins.deleted", { site: row.site })),
          (e: Error) => message.error(errorText(e, t("thread.deleteFailed"))),
        ),
    });

  return (
    <div style={{ maxWidth: 760 }}>
      <p style={{ margin: "0 0 10px", color: "var(--fg-2)" }}>
        {t("logins.intro")}
      </p>
      <p style={{ margin: "0 0 10px", color: "var(--fg-3)", fontSize: 12.5 }}>
        {t("logins.sandboxOnly")}
      </p>
      <DataTable<BrowserLogin>
        rowKey="site"
        loading={logins.isLoading}
        error={logins.error}
        onRetry={() => void logins.refetch()}
        dataSource={logins.data ?? []}
        empty={t("logins.empty")}
        columns={[
          {
            title: t("logins.site"),
            dataIndex: "site",
            render: (site: string, row) => (
              <span>
                {site}
                {row.expired && (
                  <Tag style={{ marginLeft: 8 }} color="default">
                    {t("logins.expired")}
                  </Tag>
                )}
              </span>
            ),
          },
          { title: t("logins.lastSaved"), dataIndex: "captured_at", width: 180, render: dateTime },
          {
            title: t("logins.expiresAt"),
            dataIndex: "expires_at",
            width: 180,
            render: (v: string | null | undefined) => (v ? dateTime(v) : t("logins.untilClosed")),
          },
          {
            title: t("common.actions"),
            width: 70,
            render: (_: unknown, row) => (
              <RowActions items={[{ key: "delete", label: t("common.delete"), danger: true, onClick: () => remove(row) }]} />
            ),
          },
        ]}
      />
    </div>
  );
}
