import type { paths as Agent } from "@atlas/api-types/agent";
import type { paths as Knowledge } from "@atlas/api-types/knowledge";
import type { paths as Opscenter } from "@atlas/api-types/opscenter";
import type { paths as UserCenter } from "@atlas/api-types/usercenter";
import { typedHttp, webClient } from "@atlas/web-core";

const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/api`;

export const api = typedHttp<Opscenter, "/api">(webClient(API_ROOT));

export const opsEndpoint = (system: string) => `${API_ROOT}/systems/${system}/proxy`;

export const opsOf = <P extends object>(system: string) => typedHttp<P, "/ops/v1">(webClient(opsEndpoint(system)));

export const UC = "usercenter";
export const uc = opsOf<UserCenter>(UC);

export const capacityOps = (system: string) =>
  opsOf<{ [K in keyof Agent & keyof Knowledge]: Agent[K] | Knowledge[K] }>(system);
