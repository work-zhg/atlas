"use client";

import { CountFilter, DataTable, errorText, ListToolbar, LOCAL_PAGING, NameCell, SearchInput } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { EffectTag } from "@atlas/mcp-forms-ui";
import { App as AntdApp, Button, Switch, Tag } from "antd";
import { useState } from "react";

import { type GwService, type GwServiceDetail, type GwTool, useServiceActions, useToolActions } from "@/api/mcp-gateway";
import { t } from "@/i18n";
import { relativeTime } from "@/lib/format";
import { ApiModal } from "./ApiModal";
import { isWeak, type Tested, useTested } from "./descriptions";
import { ImportModal } from "./ImportModal";
import styles from "./mcp.module.css";
import { ToolModal } from "./ToolModal";
import { TryModal } from "./TryModal";
import { aboutTool, isOn, reachOfService, scopeText, specUrlOf } from "./words";

const SEARCH_FROM = 10;

export type Show = "all" | "added" | GwTool["effect"];
type Opened = { as: "tool" | "try" | "edit"; name: string } | { as: "add" | "import" };

const shows = (show: Show) => (tool: GwTool) => show === "all" || (show === "added" ? tool.news === "added" : tool.effect === show);

function filters(tools: GwTool[]) {
  const options: { value: Show; label: string }[] = [
    { value: "all", label: t("common.all") },
    { value: "added", label: t("mcp.added") },
    { value: "read", label: t("common.readOnly") },
    { value: "write", label: t("mcp.changesData") },
    { value: "destructive", label: t("mcp.deletesData") },
  ];
  return options
    .map((one) => ({ ...one, count: tools.filter(shows(one.value)).length }))
    .filter((one) => one.value === "all" || one.count > 0);
}

interface ToolTableProps {
  service: GwServiceDetail;
  show: Show;
  onShow: (show: Show) => void;
}

export function ToolTable({ service, show: asked, onShow }: ToolTableProps) {
  const [q, setQ] = useState("");
  const [opened, setOpened] = useState<Opened>();
  const tested = useTested(service);
  const flip = useSwitch(service);
  const manage = service.can_manage && !service.platform;
  const options = filters(service.tools);
  const show = options.some((one) => one.value === asked) ? asked : "all";
  const needle = q.trim().toLowerCase();
  const list = service.tools.filter(shows(show)).filter((one) => `${one.name}\n${aboutTool(one)}`.toLowerCase().includes(needle));
  const off = list.filter((one) => !isOn(one));
  const on = list.filter(isOn);
  const bulk = manage && show !== "all" && list.length > 1;
  const tool = opened && "name" in opened ? service.tools.find((one) => one.name === opened.name) : undefined;
  const close = () => setOpened(undefined);

  return (
    <>
      <ListToolbar
        extra={
          <>
            {bulk && off.length > 0 && <a onClick={() => flip.ask(off, true)}>{t("mcp.enableAll")}</a>}
            {bulk && on.length > 0 && <a onClick={() => flip.ask(on, false)}>{t("mcp.disableAll")}</a>}
            {manage && <SourceActions service={service} onAdd={() => setOpened({ as: "add" })} onImport={() => setOpened({ as: "import" })} />}
          </>
        }
      >
        <CountFilter<Show> value={show} onChange={onShow} options={options} />
        {service.tools.length > SEARCH_FROM && <SearchInput value={q} onChange={setQ} placeholder={t("mcp.searchTools")} />}
      </ListToolbar>
      <DataTable<GwTool>
        rowKey="name"
        dataSource={list}
        pagination={LOCAL_PAGING}
        empty={q ? t("agent.noMatch") : t("mcp.noTools")}
        rowClassName={(one) => (isOn(one) || !manage ? "" : styles.off!)}
        onOpen={(one) => setOpened({ as: "tool", name: one.name })}
        columns={[
          {
            title: t("gateway.tool"),
            render: (_, one) => (
              <NameCell
                name={<span className={styles.toolName}>{one.name}</span>}
                tags={<ToolTags tool={one} weak={isWeak(tested.tool(one.name))} />}
                sub={<span className={styles.oneLine}>{aboutTool(one)}</span>}
              />
            ),
          },
          { title: t("mcp.impact"), width: 130, render: (_, one) => <EffectTag effect={one.effect} /> },
          ...(manage
            ? [
                {
                  title: "",
                  width: 150,
                  align: "right" as const,
                  render: (_: unknown, one: GwTool) => (
                    <ToolLinks
                      tool={one}
                      tested={tested}
                      onOpen={() => setOpened({ as: "tool", name: one.name })}
                      onTry={() => setOpened({ as: "try", name: one.name })}
                    />
                  ),
                },
                {
                  title: t("common.enable"),
                  width: 80,
                  render: (_: unknown, one: GwTool) => (
                    <Switch
                      size="small"
                      checked={isOn(one)}
                      loading={flip.busy.includes(one.name)}
                      aria-label={t("mcp.enableTool", { name: one.name })}
                      onChange={(active) => flip.ask([one], active)}
                    />
                  ),
                },
              ]
            : []),
        ]}
      />
      {tool && opened?.as === "tool" && (
        <ToolModal
          service={service}
          tool={tool}
          tested={tested}
          onTry={() => setOpened({ as: "try", name: tool.name })}
          onEdit={() => setOpened({ as: "edit", name: tool.name })}
          onClose={close}
        />
      )}
      {tool && opened?.as === "try" && <TryModal service={service} tool={tool} onClose={close} />}
      {tool && opened?.as === "edit" && <ApiModal service={service} tool={tool} onClose={close} />}
      {opened?.as === "add" && <ApiModal service={service} onClose={close} />}
      {opened?.as === "import" && <ImportModal service={service} onClose={close} />}
    </>
  );
}

function ToolTags({ tool, weak }: { tool: GwTool; weak: boolean }) {
  return (
    <>
      {tool.news === "added" && <Tag color="success">{t("mcp.added")}</Tag>}
      {tool.news === "changed" && <Tag color="processing">{t("mcp.changed")}</Tag>}
      {tool.news === "stopped" && <Tag color="warning">{t("mcp.stopped")}</Tag>}
      {tool.issues.length > 0 && (
        <Tag color="error" title={clauses(tool.issues)}>
          {t("mcp.invalidDefinition")}
        </Tag>
      )}
      {weak && <Tag color="warning">{t("mcp.unclear")}</Tag>}
    </>
  );
}

function ToolLinks({ tool, tested, onOpen, onTry }: { tool: GwTool; tested: Tested; onOpen: () => void; onTry: () => void }) {
  const weak = isWeak(tested.tool(tool.name));
  return (
    <span className={styles.toolLinks}>
      {isOn(tool) && <a onClick={onOpen}>{weak ? t("mcp.viewSuggestion") : t("description.improve")}</a>}
      <a onClick={onTry}>{t("mcp.try")}</a>
    </span>
  );
}

function SourceActions({ service, onAdd, onImport }: { service: GwServiceDetail; onAdd: () => void; onImport: () => void }) {
  const { message } = AntdApp.useApp();
  const { refresh } = useServiceActions(service.name);
  if (service.kind === "mcp")
    return (
      <>
        {service.fetched_at && <span className={styles.faint}>{t("mcp.syncedAt", { time: relativeTime(service.fetched_at) })}</span>}
        <Button
          size="small"
          loading={refresh.isPending}
          onClick={() =>
            refresh.mutate(undefined, {
              onSuccess: (now) => (now.failing ? message.error(now.failing.text) : message.success(t("mcp.synced"))),
              onError: (e) => void message.error(errorText(e)),
            })
          }
        >
          {t("mcp.sync")}
        </Button>
      </>
    );
  return (
    <>
      {(service.kind === "grpc" || specUrlOf(service)) && (
        <Button size="small" onClick={onImport}>
          {t("mcp.importMore")}
        </Button>
      )}
      {service.kind === "rest" && (
        <Button size="small" onClick={onAdd}>
          {t("service.addApi")}
        </Button>
      )}
    </>
  );
}

const reachText = (service: GwService) => scopeText(reachOfService(service)) || t("mcp.inScope");

function useSwitch(service: GwServiceDetail) {
  const { modal, message } = AntdApp.useApp();
  const { switch: change } = useToolActions(service.name);
  const run = (tools: string[], active: boolean) =>
    change.mutateAsync({ tools, active }).then(
      () => {
        if (service.status === "enabled")
          message.success(active ? t("mcp.toolsOn", { count: tools.length }) : t("mcp.toolsOff", { count: tools.length }));
      },
      (e: Error) => void message.error(errorText(e)),
    );
  return {
    busy: change.isPending ? change.variables.tools : [],
    ask: (tools: GwTool[], active: boolean) => {
      const names = tools.map((one) => one.name);
      const risky = tools.filter((one) => one.effect === "destructive");
      if (!active || risky.length === 0) return void run(names, active);
      const [first] = tools;
      modal.confirm({
        title: names.length === 1 ? t("mcp.enableTool", { name: names[0]! }) : t("mcp.enableCount", { count: names.length }),
        content: (
          <>
            {names.length === 1 && first && <p>{aboutTool(first)}</p>}
            <p>{t("mcp.riskyWarning", { count: risky.length, scope: reachText(service) })}</p>
          </>
        ),
        okText: t("common.enable"),
        onOk: () => run(names, true),
      });
    },
  };
}
