import type { paths } from "@atlas/api-types/message";
import { typedHttp, webClient } from "@atlas/web-core";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/message";

export const api = typedHttp<paths, "/v1">(webClient(`${API_BASE}/v1`));
