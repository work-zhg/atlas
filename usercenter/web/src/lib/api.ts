import type { paths } from "@atlas/api-types/usercenter";
import { typedHttp, webClient } from "@atlas/web-core";

export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const client = webClient(`${process.env.NEXT_PUBLIC_API_BASE ?? BASE_PATH}/api/v1`);

export const api = typedHttp<paths, "/api/v1">(client);

export const authApi = typedHttp<paths, "/api/v1">({ ...client, refresh: undefined });
