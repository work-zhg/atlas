import type { ConnectDetails, GwConnect, GwConnectProblem, GwKind, GwMove } from "@/api/mcp-gateway";
import { ApiError } from "@atlas/web-core";

export type From = "url" | "file" | "manual";

export interface Address {
  from: From;
  url: string;
  baseUrl: string;
  file?: { name: string; content: string };
}

export const NOWHERE: Address = { from: "url", url: "", baseUrl: "" };

export const isFilled = ({ from, url, baseUrl, file }: Address, kind: GwKind) => {
  if (from === "manual") return !!baseUrl.trim();
  if (kind === "rest" && from === "file") return !!file;
  return !!url.trim();
};

export function addressBody({ from, url, baseUrl, file }: Address): GwMove & Pick<GwConnect, "address" | "base_url" | "file"> {
  return {
    address: from === "manual" ? "" : url.trim(),
    base_url: baseUrl.trim(),
    file: from === "file" ? (file?.content ?? null) : null,
  };
}

export async function readFile(file: File): Promise<Address["file"]> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (const one of bytes) binary += String.fromCharCode(one);
  return { name: file.name, content: btoa(binary) };
}

export function connectDetails(error: unknown): ConnectDetails | undefined {
  return error instanceof ApiError && error.code === "CONNECT_FAILED" ? (error.details as ConnectDetails) : undefined;
}

export const ABOUT_DESCRIPTOR: readonly GwConnectProblem[] = ["no_reflection", "bad_descriptor"];
