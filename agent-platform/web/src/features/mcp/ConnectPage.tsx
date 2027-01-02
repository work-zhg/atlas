"use client";

import { Button } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { CredentialFields, credentialBody } from "@atlas/mcp-forms-ui";

import { type GwCredentialIn, type GwKind, useConnectService } from "@/api/mcp-gateway";
import { Block, Choices, Flow } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { type Address, addressBody, connectDetails, isFilled, NOWHERE } from "./address";
import { AddressFields } from "./AddressFields";
import { ConnectProblem } from "./ConnectProblem";
import styles from "./mcp.module.css";
import { CONNECT_STEPS, KINDS } from "./words";

const KIND_OPTIONS = Object.entries(KINDS).map(([value, { title, hint }]) => ({ value: value as GwKind, title, hint }));

export function ConnectPage() {
  const router = useRouter();
  const connect = useConnectService();
  const [kind, setKind] = useState<GwKind>("mcp");
  const [address, setAddress] = useState<Address>(NOWHERE);
  const [credential, setCredential] = useState<GwCredentialIn>();
  const details = connectDetails(connect.error);
  const busy = connect.isPending || connect.isSuccess;
  const needsSecret = !!credential && credential.type !== "none" && !credential.secret?.trim();
  const ready = isFilled(address, kind) && !needsSecret;

  const start = (to: GwKind) => {
    setKind(to);
    setAddress({ ...NOWHERE, url: address.url });
    setCredential(undefined);
    connect.reset();
  };
  const go = () => {
    if (!ready || busy) return;
    connect.mutate(
      { kind, ...addressBody(address), credential: credential && credentialBody(credential) },
      {
        onSuccess: (made) => router.replace(`/mcp/connect/${made.name}`),
        onError: (e) => {
          const asked = connectDetails(e);
          if (asked?.auth && !credential) setCredential({ ...asked.auth, secret: "" });
        },
      },
    );
  };

  return (
    <Flow title={t("mcp.addService")} back="/mcp" steps={{ names: CONNECT_STEPS, current: 0, hints: true }}>
      <Choices label={t("mcp.connectionType")} value={kind} options={KIND_OPTIONS} disabled={busy} onChange={start} />
      <Block>
        <AddressFields
          kind={kind}
          value={address}
          problem={details?.problem}
          disabled={busy}
          onChange={(next) => {
            setAddress(next);
            if (!details?.auth) connect.reset();
          }}
          onEnter={go}
        />
        {!busy && connect.error && (
          <div className={styles.result}>
            <ConnectProblem error={connect.error} />
          </div>
        )}
        {credential && <CredentialFields kind={kind} value={credential} onChange={setCredential} required />}
        <div className={styles.actions}>
          <Button type="primary" disabled={!ready} loading={busy} onClick={go}>
            {busy ? t("connect.connecting") : t("connect.go")}
          </Button>
        </div>
      </Block>
    </Flow>
  );
}
