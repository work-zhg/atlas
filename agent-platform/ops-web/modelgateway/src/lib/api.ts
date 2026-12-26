import type { paths } from "@atlas/api-types/modelgateway";
import { NO_OWNER, NO_WRITE, opsOf, useAccess } from "@atlas/ops-ui";
import { errorText } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App } from "antd";

export const SYSTEM = "modelgateway";
export const gateway = opsOf<paths>(SYSTEM);

export const MODELS = ["model-market"];
export const CATALOG = ["param-catalog"];

export const useProviders = () =>
  useQuery({ queryKey: ["market-providers"], queryFn: () => gateway.get("/market/providers"), staleTime: 600_000 });

export const useCatalog = (enabled = true) =>
  useQuery({ queryKey: CATALOG, queryFn: () => gateway.get("/param-catalog"), staleTime: 60_000, enabled });

export function useCan() {
  const acc = useAccess();
  const module = acc.moduleOf(SYSTEM);
  const write = acc.write(module);
  const owner = acc.owner(module);
  return { write, owner, writeHint: write ? undefined : NO_WRITE, ownerHint: owner ? undefined : NO_OWNER };
}

export function useAct(key: string[]) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  return async (fn: () => Promise<unknown>, done: string) => {
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: key });
      message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  };
}
