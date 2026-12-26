import { type AppInfo, capacityOps, type Quota, uc, useSystems, withCapability } from "@atlas/ops-ui";
import { useQuery } from "@tanstack/react-query";

export function useApps() {
  const q = useQuery({ queryKey: ["apps"], queryFn: () => uc.get("/apps"), retry: false });
  const all: AppInfo[] = q.data ?? [];
  const home = all.find((a) => a.code === "usercenter")?.home_url ?? "/uc-ui";
  return {
    optional: all.filter((a) => !a.is_builtin && a.code && a.status === "active" && !a.system_only),
    ucOrigin: `${typeof window === "undefined" ? "" : window.location.origin}${home.replace(/\/+$/, "")}`,
  };
}

export function useDefaultQuotas() {
  const { data } = useSystems();
  const systems = withCapability(data, "capacity");
  const q = useQuery({
    queryKey: ["quota-defaults", systems.map((s) => s.code)],
    enabled: systems.length > 0,
    queryFn: async (): Promise<Record<string, Quota>> =>
      Object.fromEntries(await Promise.all(systems.map(async (s) => [s.code, (await capacityOps(s.code).get("/quotas")).default] as const))),
  });
  return { systems, data: q.data, error: q.error, isLoading: q.isLoading, refetch: q.refetch };
}
