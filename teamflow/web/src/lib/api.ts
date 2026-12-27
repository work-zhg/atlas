import type { paths } from "@atlas/api-types/teamflow";
import { goLogin, typedHttp, webClient } from "@atlas/web-core";

export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export const API_ROOT = `${process.env.NEXT_PUBLIC_API_BASE ?? BASE_PATH}/api/v1`;

export const client = webClient(API_ROOT, { onSignedOut: goLogin });
export const api = typedHttp<paths, "/api/v1">(client);

export const atlasClient = webClient(process.env.NEXT_PUBLIC_ATLAS_API_BASE ?? "/atlas", { onSignedOut: goLogin });

export const ATLAS_UI_BASE = process.env.NEXT_PUBLIC_ATLAS_UI_BASE ?? "/atlas-ui";
