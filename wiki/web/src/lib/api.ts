import type { paths } from "@atlas/api-types/wiki";
import { apiUrl, typedHttp, webClient } from "@atlas/web-core";

const API_BASE = `${process.env.NEXT_PUBLIC_API_BASE ?? "/wiki"}/v1`;

export const api = typedHttp<paths, "/v1">(webClient(API_BASE));

export function rawUrl(project: string, path: string, commit: string | null, download = false): string {
  return apiUrl(`/projects/${project}/raw`, { path, commit, download: download || undefined }, API_BASE);
}
