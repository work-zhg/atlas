"use client";

import { errorText } from "@atlas/ui";
import { CredentialFields, credentialBody, credentialLabel, credentialOf } from "@atlas/mcp-forms-ui";
import { App as AntdApp, Button, Modal, Switch } from "antd";
import { useState } from "react";

import { type GwCredentialIn, type GwServiceDetail, useServiceActions } from "@/api/mcp-gateway";
import { Block, Facts, Fold } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { relativeTime } from "@/lib/format";
import { toMinute } from "@/lib/time";
import { type Address, addressBody, connectDetails, isFilled, NOWHERE } from "./address";
import { AddressFields } from "./AddressFields";
import { ConnectProblem } from "./ConnectProblem";
import styles from "./mcp.module.css";
import { addressOf, baseUrlOf, specUrlOf } from "./words";

export function ConnectionTab({ service }: { service: GwServiceDetail }) {
  const { message } = AntdApp.useApp();
  const { test, patch } = useServiceActions(service.name);
  const [editing, setEditing] = useState<"address" | "credential">();
  const { manage, failing, can_manage } = service;
  if (!manage) return null;

  const address = addressOf(service);
  const { credential, pass_identity } = manage;
  const failed = (e: Error) => void message.error(errorText(e));
  const last = () => {
    if (failing) return <span className={styles.bad}>{t("mcp.failedAt", { time: toMinute(failing.since) })}</span>;
    return service.fetched_at ? t("mcp.connectedAt", { time: relativeTime(service.fetched_at) }) : t("route.ok");
  };

  return (
    <>
      <Block>
        <Facts
          items={[
            { label: address.label, value: <code>{address.value}</code> },
            { label: t("mcp.credential"), value: credentialLabel(credential) },
            { label: t("mcp.lastConnection"), value: last() },
          ]}
        />
        {can_manage && (
          <div className={styles.actions}>
            <Button
              loading={test.isPending}
              onClick={() => test.mutate(undefined, { onSuccess: () => message.success(t("mcp.connectionOk")), onError: failed })}
            >
              {t("common.testConnection")}
            </Button>
            <Button onClick={() => setEditing("credential")}>{t("mcp.replaceCredential")}</Button>
            <Button onClick={() => setEditing("address")}>{t("mcp.changeAddress")}</Button>
          </div>
        )}
      </Block>
      <Fold title={t("mcp.advanced")} note={pass_identity ? t("mcp.identityPassed") : t("mcp.identityNotPassed")}>
        <div className={styles.groupHead}>
          <div>
            <b>{t("mcp.passIdentity")}</b>
            <div className={styles.hint}>{t("mcp.passIdentityHint")}</div>
          </div>
          <Switch
            checked={pass_identity}
            disabled={!can_manage}
            loading={patch.isPending}
            aria-label={t("mcp.passIdentity")}
            onChange={(on) => patch.mutate({ pass_identity: on }, { onSuccess: () => message.success(t("common.saved")), onError: failed })}
          />
        </div>
      </Fold>
      {editing === "address" && <AddressModal service={service} onClose={() => setEditing(undefined)} />}
      {editing === "credential" && <CredentialModal service={service} onClose={() => setEditing(undefined)} />}
    </>
  );
}

function savedAddress(service: GwServiceDetail): Address {
  const baseUrl = baseUrlOf(service);
  if (service.kind === "rest" && !specUrlOf(service)) return { ...NOWHERE, from: "manual", baseUrl };
  return { ...NOWHERE, url: addressOf(service).value, baseUrl };
}

function AddressModal({ service, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { move } = useServiceActions(service.name);
  const [address, setAddress] = useState(savedAddress(service));
  const save = () =>
    move.mutate(addressBody(address), {
      onSuccess: () => {
        message.success(t("common.saved"));
        onClose();
      },
    });
  return (
    <Modal
      open
      width={620}
      title={t("mcp.changeAddress")}
      okText={t("mcp.verifyAndSave")}
      okButtonProps={{ disabled: !isFilled(address, service.kind), loading: move.isPending }}
      onOk={save}
      onCancel={onClose}
    >
      <AddressFields
        kind={service.kind}
        value={address}
        problem={connectDetails(move.error)?.problem}
        disabled={move.isPending}
        onChange={setAddress}
        onEnter={save}
      />
      <div className={styles.result}>{!move.isPending && <ConnectProblem error={move.error} />}</div>
    </Modal>
  );
}

export function CredentialModal({ service, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const { credential: swap } = useServiceActions(service.name);
  const saved = service.manage?.credential;
  const [credential, setCredential] = useState<GwCredentialIn>(credentialOf(saved));
  const ready = credential.type === "none" || !!credential.secret?.trim();
  const save = () =>
    swap.mutate(credentialBody(credential), {
      onSuccess: () => {
        message.success(service.failing ? t("mcp.recovered") : t("mcp.credentialReplaced"));
        onClose();
      },
    });
  return (
    <Modal
      open
      width={620}
      title={t("mcp.replaceCredential")}
      okText={t("mcp.verifyAndReplace")}
      okButtonProps={{ disabled: !ready, loading: swap.isPending }}
      onOk={save}
      onCancel={onClose}
    >
      <CredentialFields kind={service.kind} value={credential} onChange={setCredential} />
      {!swap.isPending && <ConnectProblem error={swap.error} />}
    </Modal>
  );
}
