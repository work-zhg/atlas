import type { paths } from "@atlas/api-types/kms";
import { typedHttp, webClient } from "@atlas/web-core";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/kms";

export const api = typedHttp<paths, "/v1">(webClient(`${API_BASE}/v1`));
