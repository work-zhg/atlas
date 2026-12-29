"use client";

import { errorText, Icon, Rich } from "@atlas/ui";
import { Alert, Dropdown, Input, Modal, Spin } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { type DeviceChoice, useDeviceChoices, useDeviceProjects } from "@/api/devices";
import chat from "@atlas/chat-ui/src/chat/chat.module.css";

export interface DevicePick {
  deviceId?: string;
  dir?: string;
}

export function preferredDevice(choices: DeviceChoice[]): DeviceChoice | undefined {
  return choices.find((c) => c.is_default && c.selectable) ?? choices.find((c) => c.selectable);
}

function blocked(c: DeviceChoice, cliType: string): string {
  if (!c.online) return t("device.offline");
  if (!c.has_cli) return t("picker.cliMissing", { cli: cliType });
  return "";
}

function within(path: string, roots: string[]): boolean {
  const parts = (p: string) => p.trim().split("/").filter(Boolean);
  const target = parts(path);
  return roots.some((r) => {
    const root = parts(r);
    return root.length <= target.length && root.every((seg, i) => seg === target[i]);
  });
}

const MANAGE_DEVICES = "manage-devices";
const NEW_DIR = "new-dir";
const TYPE_DIR = "type-dir";

export function DevicePickers({
  cliType,
  defaultProjectDir,
  value,
  onChange,
}: {
  cliType: string;
  defaultProjectDir: string;
  value: DevicePick;
  onChange: (pick: DevicePick) => void;
}) {
  const router = useRouter();
  const choicesQ = useDeviceChoices(cliType);
  const choices = choicesQ.data ?? [];
  const device = choices.find((c) => c.id === value.deviceId);
  const [listing, setListing] = useState(false);
  const projectsQ = useDeviceProjects(device?.id, listing);
  const [typing, setTyping] = useState<string | null>(null);

  useEffect(() => {
    if (choicesQ.data && !device?.selectable) {
      const next = preferredDevice(choicesQ.data);
      if (next?.id !== value.deviceId) onChange({ deviceId: next?.id, dir: undefined });
    }
  }, [choicesQ.data, device?.selectable, value.deviceId, onChange]);

  if (choicesQ.isPending) return <Spin size="small" />;

  const roots = device?.allowed_roots ?? [];
  const projectPaths = new Set((projectsQ.data?.roots ?? []).flatMap((r) => r.entries.map((e) => e.path)));
  const typedOk = typing === null || !typing.trim() || within(typing, roots);

  return (
    <>
      <Dropdown
        trigger={["click"]}
        menu={{
          selectable: true,
          selectedKeys: device ? [device.id] : [],
          items: [
            { key: "title", type: "group", label: t("picker.whichComputer") },
            ...choices.map((c) => ({
              key: c.id,
              disabled: !c.selectable,
              label: (
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <Dot on={c.online} />
                  {c.name}
                  {c.is_default && <small style={{ color: "var(--fg-3)" }}>{t("agent.default")}</small>}
                  {!c.selectable && <small style={{ color: "var(--fg-3)" }}>{blocked(c, cliType)}</small>}
                </span>
              ),
            })),
            { type: "divider" },
            { key: MANAGE_DEVICES, icon: <Icon name="laptop" size={14} />, label: t("picker.manageDevices") },
          ],
          onClick: ({ key }) => {
            if (key === MANAGE_DEVICES) router.push("/devices");
            else onChange({ deviceId: key, dir: undefined });
          },
        }}
      >
        <button type="button" className={chat.pill} aria-label={t("picker.chooseComputer")}>
          <Icon name="laptop" size={14} />
          {device ? (
            <>
              <Dot on={device.online} />
              {device.name}
            </>
          ) : (
            t("picker.noComputer")
          )}
          <Icon name="down" size={13} />
        </button>
      </Dropdown>

      {device?.selectable && (
        <Dropdown
          trigger={["click"]}
          onOpenChange={(o) => o && setListing(true)}
          menu={{
            selectable: true,
            selectedKeys: [value.dir ?? NEW_DIR],
            items: [
              {
                key: NEW_DIR,
                icon: <Icon name="plus" size={14} />,
                label: (
                  <span>
                    <Rich>{t.rich("picker.newDirectoryIn", { path: <small style={{ color: "var(--fg-3)", fontFamily: "var(--mono)" }}>{t("picker.chatIdDirectory", { dir: defaultProjectDir })}</small> })}</Rich>
                  </span>
                ),
              },
              { type: "divider" },
              ...(projectsQ.isPending
                ? [{ key: "loading", disabled: true, label: t("picker.listingProjects") }]
                : projectsQ.error
                  ? [{ key: "error", disabled: true, label: errorText(projectsQ.error) }]
                  : (projectsQ.data?.roots ?? []).map((r) => ({
                      key: `root:${r.root}`,
                      type: "group" as const,
                      label: r.root + (r.exists ? "" : t("picker.missing")),
                      children: r.entries.map((e) => ({
                        key: e.path,
                        icon: <Icon name="folder" size={14} />,
                        label: (
                          <span>
                            {e.name}
                            {e.is_repo && <small style={{ color: "var(--fg-3)", marginLeft: 6 }}>git</small>}
                          </span>
                        ),
                      })),
                    }))),
              { type: "divider" },
              { key: TYPE_DIR, icon: <Icon name="pencil" size={14} />, label: t("picker.enterPath") },
            ],
            onClick: ({ key }) => {
              if (key === NEW_DIR) onChange({ ...value, dir: undefined });
              else if (key === TYPE_DIR) setTyping(value.dir ?? "");
              else if (projectPaths.has(key)) onChange({ ...value, dir: key });
            },
          }}
        >
          <button type="button" className={chat.pill} aria-label={t("picker.chooseDirectory")} title={value.dir ?? t("picker.chatIdDirectory", { dir: defaultProjectDir })}>
            <Icon name="folder" size={14} />
            <span style={{ fontFamily: "var(--mono)", maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis" }}>
              {value.dir ?? t("picker.newDirectory")}
            </span>
            <Icon name="down" size={13} />
          </button>
        </Dropdown>
      )}

      <Modal
        open={typing !== null}
        title={t("picker.enterDirectory")}
        okText={t("picker.use")}
        cancelText={t("common.cancel")}
        okButtonProps={{ disabled: !typing?.trim() || !typedOk }}
        onCancel={() => setTyping(null)}
        onOk={() => {
          onChange({ ...value, dir: typing?.trim().replace(/\/+$/, "") || undefined });
          setTyping(null);
        }}
      >
        <div style={{ fontSize: 12.5, color: "var(--fg-3)", marginBottom: 6 }}>{t("picker.pathOn", { name: device?.name })}</div>
        <Input
          autoFocus
          style={{ fontFamily: "var(--mono)" }}
          value={typing ?? ""}
          placeholder="~/code/my-project"
          onChange={(e) => setTyping(e.target.value)}
        />
        {!typedOk && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 10 }}
            message={t("picker.notAllowed", { roots: roots.join(t("common.listSeparator")) || t("common.notConfigured") })}
            description={t("picker.allowHint")}
          />
        )}
      </Modal>
    </>
  );
}

export function DeviceHint({ cliType, pick }: { cliType: string; pick: DevicePick }) {
  const choicesQ = useDeviceChoices(cliType);
  const choices = choicesQ.data ?? [];
  const device = choices.find((c) => c.id === pick.deviceId);
  if (choicesQ.isPending) return null;
  if (!choices.length)
    return (
      <Alert
        type="info"
        showIcon
        message={t("picker.needsPairing")}
        action={<Link href="/devices">{t("picker.goAdd")}</Link>}
      />
    );
  if (!device?.selectable)
    return (
      <Alert
        type="warning"
        showIcon
        message={
          choices.some((c) => c.online)
            ? t("picker.cliMissingOnAll", { cli: cliType })
            : t("picker.allOffline")
        }
        action={<Link href="/devices">{t("nav.myDevices")}</Link>}
      />
    );
  return (
    <span style={{ fontSize: 12, color: "var(--fg-3)", display: "inline-flex", gap: 6, alignItems: "center" }}>
      <Icon name="laptop" size={13} />
      {t("picker.cliIdentity", { name: device.name })}
    </span>
  );
}

function Dot({ on }: { on: boolean }) {
  return (
    <span
      aria-hidden="true"
      style={{
        width: 7,
        height: 7,
        borderRadius: "50%",
        display: "inline-block",
        background: on ? "var(--success, #16a34a)" : "var(--fg-4, #b5b5c3)",
      }}
    />
  );
}
