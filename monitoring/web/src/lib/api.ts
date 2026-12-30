import type { paths } from "@atlas/api-types/monitoring";
import { typedHttp, webClient } from "@atlas/web-core";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/monitoring";

export const api = typedHttp<paths, "/v1">(webClient(`${API_BASE}/v1`));
