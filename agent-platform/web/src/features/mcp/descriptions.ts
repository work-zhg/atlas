"use client";

import { errorText } from "@atlas/ui";
import { App as AntdApp } from "antd";

import { type Description, type ServiceDescriptions, useRetest, useServiceDescriptions } from "@/api/descriptions";
import { type GwServiceDetail, useServiceActions } from "@/api/mcp-gateway";
import { t } from "@/i18n";

export const isWeak = (one: Description | null | undefined) => !!one?.suggestion;
const isTesting = (one: Description) => !!one.progress && one.progress.step !== "suggesting";

export const keyOf = ({ kind, name }: Pick<Description, "kind" | "name">) => (kind === "service" ? "service" : `tool:${name}`);

export const allOf = (found: ServiceDescriptions | undefined): Description[] =>
  found ? [...(found.service ? [found.service] : []), ...found.tools] : [];

export function useTested(service: GwServiceDetail) {
  const { message } = AntdApp.useApp();
  const q = useServiceDescriptions(service.name, service.can_manage && service.status !== "disabled");
  const retest = useRetest().service;
  const { describe } = useServiceActions(service.name);
  const all = allOf(q.data);
  const weak = all.filter(isWeak);
  const save = ({ kind, name }: Pick<Description, "kind" | "name">, text: string) =>
    describe.mutateAsync(kind === "service" ? { description: text } : { scenes: { [name]: text } });
  return {
    all,
    weak,
    testing: all.filter(isTesting).length,
    problem: all.find((one) => one.problem)?.problem,
    error: q.error,
    loading: q.isPending && q.fetchStatus !== "idle",
    service: q.data?.service ?? undefined,
    tool: (name: string) => q.data?.tools.find((one) => one.name === name),
    save,
    adoptAll: {
      busy: describe.isPending,
      run: () => {
        const about = weak.find((one) => one.kind === "service")?.suggestion?.text;
        const scenes = weak.filter((one) => one.kind === "tool").map((one) => [one.name, one.suggestion?.text ?? ""]);
        describe.mutate(
          { description: about, scenes: Object.fromEntries(scenes) },
          {
            onSuccess: () => message.success(t("mcp.adopted", { count: weak.length })),
            onError: (e) => void message.error(errorText(e)),
          },
        );
      },
    },
    retry: () =>
      q.error ? void q.refetch() : retest.mutate(service.name, { onError: (e) => void message.error(errorText(e)) }),
  };
}

export type Tested = ReturnType<typeof useTested>;
