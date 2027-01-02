"use client";

import { errorText, NotFoundPage } from "@atlas/ui";
import { App as AntdApp, Button, Input } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { useAgents, useDefaultAgent } from "@/api/agents";
import { useServiceDescriptions } from "@/api/descriptions";
import {
  type GwScope,
  type GwServiceDetail,
  useDiscardDraft,
  useGwScope,
  useGwService,
  useServiceActions,
} from "@/api/mcp-gateway";
import { Block, Flow, Heading, Milestone, Notice, Said, Waiting } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { askHref } from "@/lib/chat-draft";
import { Field } from "./AddressFields";
import { DescriptionStrip } from "./DescriptionStrip";
import styles from "./mcp.module.css";
import { ScopeBox } from "./ScopeBox";
import { type Show, ToolTable } from "./ToolTable";
import { useExampleQuestion } from "./useExampleQuestion";
import { CONNECT_STEPS, hasScope, isOn, reachOf, scopeText } from "./words";

type StepName = "tools" | "scope";

const hrefOf = (name: string, step: StepName) => `/mcp/connect/${name}?step=${step}`;

export function DraftPage({ name }: { name: string }) {
  const router = useRouter();
  const serviceQ = useGwService(name);
  const scopeQ = useGwScope(name);
  const asked = useSearchParams().get("step");
  const [enabled, setEnabled] = useState(false);
  const service = serviceQ.data;
  const finished = !!service && service.status !== "draft" && !enabled;

  useEffect(() => {
    if (finished) router.replace(`/mcp/services/${name}`);
  }, [finished, router, name]);

  if (service && !service.can_manage) return <NotFoundPage />;
  if (!service || !scopeQ.data || finished)
    return (
      <Waiting
        title={t("mcp.addService")}
        back="/mcp"
        error={serviceQ.error ?? scopeQ.error}
        onRetry={() => void Promise.all([serviceQ.refetch(), scopeQ.refetch()])}
      />
    );
  if (enabled) return <Enabled service={service} scope={scopeQ.data} />;
  const step = asked ?? (hasScope(scopeQ.data) ? "scope" : "tools");
  return step === "scope" ? (
    <ScopeStep service={service} scope={scopeQ.data} onEnabled={() => setEnabled(true)} />
  ) : (
    <ToolsStep key={service.name} service={service} />
  );
}

function DiscardButton({ service }: { service: GwServiceDetail }) {
  const router = useRouter();
  const { modal, message } = AntdApp.useApp();
  const discard = useDiscardDraft();
  const ask = () =>
    modal.confirm({
      title: t("draft.deleteOf", { name: service.display_name }),
      content: t("connect.discardWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () =>
        discard.mutateAsync(service.name).then(
          () => {
            message.success(t("draft.deleted"));
            router.push("/mcp");
          },
          (e: Error) => void message.error(errorText(e)),
        ),
    });
  return <a onClick={ask}>{t("draft.delete")}</a>;
}

function ToolsStep({ service }: { service: GwServiceDetail }) {
  const router = useRouter();
  const { message } = AntdApp.useApp();
  const { patch } = useServiceActions(service.name);
  const [title, setTitle] = useState(service.display_name);
  const [name, setName] = useState(service.name);
  const [show, setShow] = useState<Show>("all");
  const count = service.tools.filter(isOn).length;
  const blank = !title.trim() || !name.trim();
  const renamed = patch.data && patch.data.name !== service.name;
  if (renamed) return <Waiting title={patch.data.display_name} back="/mcp" />;

  const next = async () => {
    const changes = {
      ...(title.trim() !== service.display_name && { display_name: title.trim() }),
      ...(name.trim() !== service.name && { name: name.trim() }),
    };
    try {
      const saved = Object.keys(changes).length > 0 ? await patch.mutateAsync(changes) : service;
      router.replace(hrefOf(saved.name, "scope"));
    } catch (e) {
      message.error(errorText(e as Error));
    }
  };

  return (
    <Flow
      title={service.display_name}
      back="/mcp"
      extra={<DiscardButton service={service} />}
      steps={{ names: CONNECT_STEPS, current: 1 }}
      foot={
        <>
          <span>{count > 0 ? t("connect.willEnable", { count }) : t("connect.enableOne")}</span>
          <Button type="primary" disabled={count === 0 || blank} loading={patch.isPending} onClick={() => void next()}>
            {t("connect.next")}
          </Button>
        </>
      }
    >
      <Notice tone="good" title={t("connect.connected", { count: service.tools.length })}>
        {service.skipped.length > 0 && (
          <span title={service.skipped.join("\n")}>{t("connect.skipped", { count: service.skipped.length })}</span>
        )}
      </Notice>
      <Block>
        <div className={styles.pairFields}>
          <Field label={t("mcp.serviceName")}>
            <Input value={title} maxLength={100} aria-label={t("mcp.serviceName")} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t("mcp.serviceId")}>
            <Input
              className={styles.mono}
              value={name}
              maxLength={24}
              aria-label={t("mcp.serviceId")}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
        </div>
        <div className={styles.hint}>{t("connect.idHint")}</div>
      </Block>
      <Heading>{t("common.description")}</Heading>
      <DescriptionStrip service={service} />
      <Heading>{t("studio.tools")}</Heading>
      <ToolTable service={service} show={show} onShow={setShow} />
    </Flow>
  );
}

interface ScopeStepProps {
  service: GwServiceDetail;
  scope: GwScope;
  onEnabled: () => void;
}

function ScopeStep({ service, scope, onEnabled }: ScopeStepProps) {
  const router = useRouter();
  const { message } = AntdApp.useApp();
  const { enable } = useServiceActions(service.name);
  const set = hasScope(scope);
  const go = () =>
    enable.mutate(undefined, { onSuccess: onEnabled, onError: (e) => void message.error(errorText(e)) });
  return (
    <Flow
      title={service.display_name}
      back="/mcp"
      extra={<DiscardButton service={service} />}
      steps={{ names: CONNECT_STEPS, current: 2 }}
      foot={
        <>
          <span>{set ? t("connect.whoCanUse", { scope: scopeText(reachOf(scope)) }) : t("connect.noneChosen")}</span>
          <Button onClick={() => router.replace(hrefOf(service.name, "tools"))}>{t("connect.previous")}</Button>
          <Button type="primary" disabled={!set} loading={enable.isPending} onClick={go}>
            {t("common.enable")}
          </Button>
        </>
      }
    >
      <ScopeBox service={service} scope={scope} />
    </Flow>
  );
}

function Enabled({ service, scope }: { service: GwServiceDetail; scope: GwScope }) {
  const general = useDefaultAgent().data;
  const agents = useAgents({ status: "enabled" }).data?.data ?? [];
  const agent = scope.everyone ? general : agents.find((one) => service.agents.includes(one.id));
  const question = useExampleQuestion(useServiceDescriptions(service.name).data);
  return (
    <Flow title={service.display_name} back="/mcp" steps={{ names: CONNECT_STEPS, current: CONNECT_STEPS.length }}>
      <Milestone icon="check" tone="good" title={t("connect.enabled", { name: service.display_name })}>
        <p className={styles.muted}>{t("connect.usableNow", { scope: scopeText(reachOf(scope)) })}</p>
        {agent && question && <Said label={t("connect.tryAsking", { agent: agent.name })}>{question}</Said>}
        <div className={styles.welcomeActions}>
          <Link href="/mcp">
            <Button>{t("connect.backToServices")}</Button>
          </Link>
          {agent && (
            <Link href={askHref(question, agent.id)}>
              <Button type="primary">{t("draft.tryInChat")}</Button>
            </Link>
          )}
        </div>
      </Milestone>
    </Flow>
  );
}
