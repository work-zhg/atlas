import { useViews } from "@atlas/views-ui";

import { t } from "@/i18n";

import { ENDPOINT } from "./api";
import type { Places } from "./dataset";
import { useConnections, useMe } from "./hooks";
import type { Connection } from "./types";

export function usePlaces(enabled = true) {
  const { data: me } = useMe();
  const views = useViews(ENDPOINT);
  const conns = useConnections(enabled);
  const places: Places<Connection> | null =
    me && views.data && conns.data ? { views: views.data.data.filter((v) => v.readable), conns: conns.data, metrics: me.metrics } : null;
  const wrong = views.isLoadingError ? views : conns.isLoadingError ? conns : null;
  return { places, error: wrong?.error, retry: () => void wrong?.refetch() };
}

export function useNewDatasetHint(): string | undefined {
  const { data: me } = useMe();
  return me && !me.manager ? t("gate.noRole") : undefined;
}
