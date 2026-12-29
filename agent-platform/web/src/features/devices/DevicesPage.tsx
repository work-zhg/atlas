"use client";

import { CardGrid, EmptyState, errorText, Icon, ItemCard, PageHead, Rich, RowActions } from "@atlas/ui";
import { cliModeLabel } from "@atlas/chat-ui/src/lib/labels";
import { Alert, App as AntdApp, Button, Input, Modal, Skeleton, Tag, Typography } from "antd";
import { useCallback, useEffect, useState } from "react";

import { t } from "@/i18n";
import {
  type Device,
  type PairingCode,
  deviceStatusText,
  useDeviceActions,
  useDevices,
  useStartPairing,
} from "@/api/devices";
import { PageFrame } from "@/components/PageFrame";
import pageStyles from "@/features/agents/agents.module.css";
import { relativeTime } from "@/lib/format";

export function DevicesPage() {
  const { modal, message } = AntdApp.useApp();
  const [pairing, setPairing] = useState(false);
  const devicesQ = useDevices({ pairing });
  const actions = useDeviceActions();
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null);
  const devices = devicesQ.data?.data ?? [];

  const revoke = (d: Device) =>
    modal.confirm({
      title: t("device.confirmRevoke", { name: d.name }),
      content:
        t("device.revokeWarning"),
      okText: t("device.revoke"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        actions.revoke.mutateAsync(d.id).then(
          () => message.success(t("device.revoked")),
          (e: Error) => {
            message.error(errorText(e));
          },
        ),
    });

  return (
    <PageFrame
      head={
        <PageHead
          title={t("nav.myDevices")}
          sub={t("device.intro")}
          extra={
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setPairing(true)}>
              {t("device.add")}
            </Button>
          }
        />
      }
    >
      {devicesQ.isPending && <Skeleton active paragraph={{ rows: 4 }} />}
      {devicesQ.error && <Alert type="error" showIcon message={errorText(devicesQ.error)} />}
      {devicesQ.data && devices.length === 0 && (
        <EmptyState
          action={
            <Button type="primary" onClick={() => setPairing(true)}>
              {t("device.add")}
            </Button>
          }
        >
          {t("device.empty")}
        </EmptyState>
      )}
      <CardGrid>
        {devices.map((d) => (
          <DeviceCard
            key={d.id}
            device={d}
            onRename={() => setRenaming({ id: d.id, name: d.name })}
            onDefault={() =>
              actions.setDefault.mutate(d.id, {
                onSuccess: () => message.success(t("device.madeDefault", { name: d.name })),
                onError: (e) => message.error(errorText(e)),
              })
            }
            onRevoke={() => revoke(d)}
          />
        ))}
      </CardGrid>

      {pairing && <PairingModal devices={devices} onClose={() => setPairing(false)} />}

      <Modal
        open={renaming !== null}
        title={t("device.rename")}
        okText={t("common.save")}
        cancelText={t("common.cancel")}
        confirmLoading={actions.rename.isPending}
        onCancel={() => setRenaming(null)}
        onOk={() =>
          renaming &&
          actions.rename.mutate(
            { id: renaming.id, name: renaming.name.trim() },
            { onSuccess: () => setRenaming(null), onError: (e) => message.error(errorText(e)) },
          )
        }
      >
        <Input
          value={renaming?.name ?? ""}
          maxLength={128}
          autoFocus
          onChange={(e) => renaming && setRenaming({ ...renaming, name: e.target.value })}
        />
      </Modal>
    </PageFrame>
  );
}

function DeviceCard({
  device: d,
  onRename,
  onDefault,
  onRevoke,
}: {
  device: Device;
  onRename: () => void;
  onDefault: () => void;
  onRevoke: () => void;
}) {
  const online = d.status === "online";
  const { policy, browser } = d;
  const clis = Object.entries(d.clis);
  return (
    <ItemCard
      icon={
        <span className={pageStyles.avatar} style={{ background: online ? "var(--primary)" : "var(--fg-4)" }}>
          <Icon name="laptop" size={20} />
        </span>
      }
      title={d.name}
      tags={d.is_default && <Tag color="purple">{t("agent.default")}</Tag>}
      sub={
        <>
          <StatusDot online={online} />
          {online ? deviceStatusText(d.status) : t("device.offlineSince", { time: relativeTime(d.last_seen_at) })}
        </>
      }
      foot={t("device.pairedAt", { time: relativeTime(d.paired_at), note: online ? t("device.policyNote") : "" })}
      actions={
        <RowActions
          items={[
            { key: "rename", label: t("common.rename"), onClick: onRename },
            !d.is_default && { key: "default", label: t("device.makeDefault"), onClick: onDefault },
            { key: "revoke", label: t("device.revoke"), danger: true, onClick: onRevoke },
          ]}
        />
      }
    >
      <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "84px 1fr", rowGap: 6, fontSize: 12.5 }}>
        <dt style={{ color: "var(--fg-3)" }}>{t("device.os")}</dt>
        <dd style={{ margin: 0 }}>{d.os || "—"}</dd>
        <dt style={{ color: "var(--fg-3)" }}>{t("device.connector")}</dt>
        <dd style={{ margin: 0 }}>{d.connector_version || "—"}</dd>
        <dt style={{ color: "var(--fg-3)" }}>{t("device.assistants")}</dt>
        <dd style={{ margin: 0 }}>
          {!online ? (
            <span style={{ color: "var(--fg-3)" }}>{t("device.shownWhenOnline")}</span>
          ) : clis.length ? (
            clis.map(([name, version]) => (
              <Tag key={name} style={{ marginBottom: 2 }}>
                {name} <span style={{ color: "var(--fg-3)" }}>{version}</span>
              </Tag>
            ))
          ) : (
            <span style={{ color: "var(--warning, #b45309)" }}>{t("device.noneInstalled")}</span>
          )}
        </dd>
        {online && (
          <>
            <dt style={{ color: "var(--fg-3)" }}>{t("device.allowedDirectories")}</dt>
            <dd style={{ margin: 0, fontFamily: "var(--mono)", wordBreak: "break-all" }}>
              {(policy.allowed_roots ?? []).join(t("common.listSeparator")) || "—"}
            </dd>
            <dt style={{ color: "var(--fg-3)" }}>{t("device.localLimits")}</dt>
            <dd style={{ margin: 0 }}>
              {t("device.limitsSummary", { mode: cliModeLabel(policy.max_mode, "—"), max: policy.max_sessions ?? "—", files: policy.remote_files === false ? t("device.remoteFilesOff") : t("device.remoteFilesOn") })}
            </dd>
            <dt style={{ color: "var(--fg-3)" }}>{t("device.browser")}</dt>
            <dd style={{ margin: 0 }}>
              {browser.installed === undefined ? (
                <span style={{ color: "var(--fg-3)" }}>{t("device.connectorTooOld")}</span>
              ) : browser.installed ? (
                <>
                  {t("device.browserSummary", { version: browser.version ?? "", state: browser.running ? t("device.browserRunning") : t("device.browserIdle"), view: browser.remote_view === false ? t("device.remoteViewOff") : t("device.remoteViewOn") })}
                </>
              ) : (
                <span style={{ color: "var(--fg-3)" }}>
                  {t("device.browserMissing")}
                </span>
              )}
            </dd>
          </>
        )}
      </dl>
    </ItemCard>
  );
}

function StatusDot({ online }: { online: boolean }) {
  return (
    <span
      aria-hidden="true"
      style={{
        display: "inline-block",
        width: 7,
        height: 7,
        borderRadius: "50%",
        marginRight: 6,
        verticalAlign: "middle",
        background: online ? "var(--success, #16a34a)" : "var(--fg-4, #b5b5c3)",
      }}
    />
  );
}

function platformUrl(): string {
  return typeof window === "undefined" ? "" : window.location.origin;
}

function PairingModal({ devices, onClose }: { devices: Device[]; onClose: () => void }) {
  const start = useStartPairing();
  const [code, setCode] = useState<PairingCode>();
  const [now, setNow] = useState(() => Date.now());
  const [before] = useState(() => new Set(devices.map((d) => d.id)));
  const paired = devices.find((d) => !before.has(d.id));

  const { mutate } = start;
  const issue = useCallback(() => mutate(undefined, { onSuccess: setCode }), [mutate]);
  useEffect(() => issue(), [issue]);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const left = code ? Math.max(0, Math.round((new Date(code.expires_at).getTime() - now) / 1000)) : 0;
  const command = code ? `atlas-connect pair ${platformUrl()} --code ${code.code}` : "";

  return (
    <Modal open title={t("device.add")} footer={<Button onClick={onClose}>{paired ? t("device.done") : t("common.close")}</Button>} onCancel={onClose} width={560}>
      {paired ? (
        <Alert
          type="success"
          showIcon
          message={t("device.paired", { name: paired.name, note: paired.is_default ? t("device.alsoDefault") : "" })}
          description={
            paired.status === "online"
              ? t("device.connectedHint")
              : t("device.runHint")
          }
        />
      ) : (
        <ol style={{ paddingLeft: 18, margin: 0, display: "grid", gap: 14, fontSize: 13 }}>
          <li>
            <Rich>{t.rich("device.installStep", { b: <b>atlas-connect</b>, code: <code>atlas-connect doctor</code> })}</Rich>
          </li>
          <li>
            <Rich>{t.rich("device.pairStep", { code: <code>atlas-connect run</code> })}</Rich>
            {start.isPending && <Skeleton active paragraph={{ rows: 1 }} />}
            {start.error && <Alert type="error" showIcon message={errorText(start.error)} style={{ marginTop: 8 }} />}
            {code && (
              <>
                <Typography.Paragraph
                  copyable={{ text: command }}
                  style={{
                    margin: "8px 0 4px",
                    padding: "8px 10px",
                    background: "var(--bg-2)",
                    borderRadius: 8,
                    fontFamily: "var(--mono)",
                    fontSize: 12.5,
                  }}
                >
                  {command}
                </Typography.Paragraph>
                <div style={{ color: "var(--fg-3)", fontSize: 12 }}>
                  <Rich>{t.rich("device.pairingCode", { code: <b style={{ fontFamily: "var(--mono)", color: "var(--fg-1)" }}>{code.code}</b> })}</Rich>
                  {left > 0 ? (
                    <> {t("device.codeValidFor", { mins: Math.floor(left / 60), secs: left % 60 })}</>
                  ) : (
                    <>
                      {t("device.codeExpired")}
                      <Button size="small" type="link" onClick={issue}>
                        {t("device.newCode")}
                      </Button>
                    </>
                  )}
                </div>
              </>
            )}
          </li>
          <li style={{ color: "var(--fg-3)" }}>
            <Icon name="clock" size={13} style={{ verticalAlign: -2 }} /> {t("device.waitingForPairing")}
          </li>
        </ol>
      )}
    </Modal>
  );
}
