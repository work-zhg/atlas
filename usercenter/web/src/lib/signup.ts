import { makeHttp } from "@atlas/web-core";

const OPS_API_BASE = process.env.NEXT_PUBLIC_OPS_API_BASE ?? "/opscenter";

const http = makeHttp({ apiBase: `${OPS_API_BASE}/api/v1/signup`, credentials: "omit", cache: "no-store" });

export type SignupStatus = "OPENING" | "READY" | "DONE" | "VOID";

export interface SignupForm {
  company_name: string;
  code: string;
  admin_name: string;
  account: string;
  password: string;
  accept_terms: boolean;
}

export interface SignupResult {
  status: SignupStatus;
  tenant_code: string;
  tenant_name: string;
  account: string;
  receipt: string;
}

export const signupApi = {
  status: () => http.get<{ enabled: boolean; terms_url: string | null }>("/status"),
  checkCode: (code: string) => http.get<{ code: string; available: boolean; reason: string | null }>(`/codes/${encodeURIComponent(code)}`),
  submit: (form: SignupForm) => http.post<SignupResult>("", form),
  result: (receipt: string) => http.post<{ status: SignupStatus; tenant_code: string }>("/result", { receipt }),
};
