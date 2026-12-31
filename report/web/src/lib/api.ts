import type { paths } from "@atlas/api-types/report";
import { typedHttp, webClient } from "@atlas/web-core";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/report";

export const ENDPOINT = `${API_BASE}/v1`;

export const api = typedHttp<paths, "/v1">(webClient(ENDPOINT));
