"use client";

import { copyText, DataTable, date, ErrorBox, errorText, ListToolbar, PAGE_SIZE, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { App as AntdApp, Button, Segmented, Skeleton, Tag } from "antd";
import { type ReactNode, useState } from "react";

import {
  type GwKey,
  type GwMe,
  useGwKeys,
  useGwMyKey,
  useKeyActions,
  useMyKeyActions,
} from "@/api/mcp-gateway";
import { Block, type Step, StepCards, Welcome } from "@/components/flow/Flow";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { KeyGuide } from "./KeyGuide";
import { McpGate } from "./McpGate";
import styles from "./mcp.module.css";

type Whose = "mine" | "all";

const KEY_STEPS: readonly Step[] = [
  { title: t("mcpKey.create"), hint: t("mcpKey.createHint") },
  { title: t("mcpKey.addToTool"), hint: t("mcpKey.addToToolHint") },
  { title: t("mcpKey.ask"), hint: t("mcpKey.askHint") },
];

const TITLE = "API Key";

export function KeysPage() {
  return <McpGate>{(me) => <Keys me={me} />}</McpGate>;
}

function Keys({ me }: { me: GwMe }) {
  const [whose, setWhose] = useState<Whose>("mine");
  return (
    <PageFrame
      head={
        <PageHead
          title={TITLE}
          extra={
            me.can_manage && (
              <Segmented<Whose>
                value={whose}
                onChange={setWhose}
                options={[
                  { value: "mine", label: t("mcpKey.mine") },
                  { value: "all", label: t("mcpKey.everyone") },
                ]}
              />
            )
          }
        />
      }
    >
      {whose === "all" ? <EveryonesKeys /> : <MyKey me={me} />}
    </PageFrame>
  );
}

function StatusTag({ one }: { one: GwKey }) {
  if (one.holder_active === false) return <Tag color="error">{t("mcpKey.holderInactive")}</Tag>;
  return one.status === "active" ? <Tag color="success">{t("common.normal")}</Tag> : <Tag>{t("common.disabled")}</Tag>;
}

export function CopyButton({ text, strong }: { text: string; strong?: boolean }) {
  const { message } = AntdApp.useApp();
  const copy = async () => {
    if (await copyText(text)) message.success(t("common.copied"));
    else message.error(t("workspace.copyFailed"));
  };
  return (
    <Button size="small" type={strong ? "primary" : "default"} ghost={strong} onClick={() => void copy()}>
      {t("common.copy")}
    </Button>
  );
}

function MyKey({ me }: { me: GwMe }) {
  const { modal, message } = AntdApp.useApp();
  const myQ = useGwMyKey();
  const { create, reset, block, unblock } = useMyKeyActions();
  const [secret, setSecret] = useState<string>();
  const failed = (e: Error) => void message.error(errorText(e));
  const key = myQ.data;

  if (myQ.error) return <ErrorBox error={myQ.error} onRetry={() => void myQ.refetch()} />;
  if (myQ.isPending) return <Skeleton active />;
  if (!key && !secret)
    return (
      <Column>
        <Welcome title={t("mcpKey.noneYet")}>
          <div>{t("mcpKey.whenNeeded")}</div>
          <StepCards names={KEY_STEPS} />
          <div className={styles.welcomeActions}>
            <Button
              type="primary"
              loading={create.isPending}
              onClick={() => create.mutate(undefined, { onSuccess: (made) => setSecret(made.secret), onError: failed })}
            >
              {t("mcpKey.create")}
            </Button>
          </div>
        </Welcome>
      </Column>
    );

  const askReset = () =>
    modal.confirm({
      title: t("mcpKey.reset"),
      content: t("mcpKey.resetWarning"),
      okText: t("common.reset"),
      onOk: () => reset.mutateAsync().then((made) => setSecret(made.secret), failed),
    });
  const askBlock = () =>
    modal.confirm({
      title: t("mcpKey.block"),
      content: t("mcpKey.blockWarning"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => block.mutateAsync().then(() => undefined, failed),
    });

  return (
    <Column>
      {secret && (
        <Block>
          <b>{t("mcpKey.save")}</b>
          <div className={styles.command}>
            <pre>{secret}</pre>
            <CopyButton text={secret} strong />
          </div>
          <div className={styles.once}>{t("mcpKey.shownOnce")}</div>
        </Block>
      )}
      {key && !secret && (
        <Block>
          <div className={styles.groupHead}>
            <div>
              <b className={styles.mono}>{key.masked}</b> <StatusTag one={key} />
              <div className={styles.hint}>{t("mcpKey.createdOn", { date: date(key.rotated_at) })}</div>
            </div>
            <Button loading={reset.isPending} onClick={askReset}>
              {t("common.reset")}
            </Button>
            {key.status === "active" ? (
              <Button onClick={askBlock}>{t("common.disable")}</Button>
            ) : (
              <Button loading={unblock.isPending} onClick={() => unblock.mutate(undefined, { onError: failed })}>
                {t("common.enable")}
              </Button>
            )}
          </div>
        </Block>
      )}
      <KeyGuide me={me} secret={secret} />
    </Column>
  );
}

function Column({ children }: { children: ReactNode }) {
  return <div className={styles.column}>{children}</div>;
}

const WAIT_MS = 300;

function EveryonesKeys() {
  const { modal, message } = AntdApp.useApp();
  const { block, unblock } = useKeyActions();
  const [q, setQ] = useState("");
  const needle = useDebounced(q.trim(), WAIT_MS);
  const { page, pagination } = usePaging(needle);
  const keysQ = useGwKeys({ q: needle || undefined, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }, true);
  const failed = (e: Error) => void message.error(errorText(e));
  const askBlock = (one: GwKey) =>
    modal.confirm({
      title: t("mcpKey.blockOf", { name: one.name }),
      content: t("mcpKey.blockWarning"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => block.mutateAsync(one.id).then(() => void message.success(t("common.disabled")), failed),
    });
  return (
    <>
      <ListToolbar>
        <SearchInput value={q} onChange={setQ} placeholder={t("mcpKey.searchPeople")} />
      </ListToolbar>
      <DataTable<GwKey>
        rowKey="id"
        dataSource={keysQ.data?.data}
        loading={keysQ.isPending}
        error={keysQ.error}
        onRetry={() => void keysQ.refetch()}
        empty={needle ? t("agent.noMatch") : t("mcpKey.noneAtAll")}
        pagination={pagination(keysQ.data?.total)}
        columns={[
          { title: t("scope.people"), render: (_, one) => <b>{one.name}</b> },
          { title: "Key", width: 160, render: (_, one) => <code>{one.masked}</code> },
          { title: t("common.createdAt"), width: 140, render: (_, one) => date(one.created_at) },
          { title: t("common.status"), width: 130, render: (_, one) => <StatusTag one={one} /> },
          {
            title: "",
            width: 90,
            align: "right",
            render: (_, one) => (
              <RowActions
                items={[
                  one.status === "active"
                    ? { key: "block", label: t("common.disable"), primary: true, onClick: () => askBlock(one) }
                    : {
                        key: "unblock",
                        label: t("common.enable"),
                        primary: true,
                        onClick: () => unblock.mutate(one.id, { onSuccess: () => message.success(t("common.enabled")), onError: failed }),
                      },
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
