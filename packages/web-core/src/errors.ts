export const SYSTEM_BUSY_TEXT = "系统忙不过来了，请稍后再试";
export const OFFLINE_TEXT = "连不上服务器，请检查网络后重试";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}, requestId = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

interface ErrorBody {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  request_id?: string;
}

export async function toApiError(res: Response): Promise<ApiError> {
  const body = (await res.json().catch(() => null)) as Partial<ErrorBody> | null;
  if (typeof body?.code !== "string" || typeof body.message !== "string") {
    return new ApiError(res.status, `HTTP_${res.status}`, fallbackText(res.status));
  }
  const details = body.details ?? {};
  const fields = body.code === "VALIDATION_FAILED" ? fieldText(details.errors) : "";
  const message = fields ? `${body.message}：${fields}` : body.message;
  return new ApiError(res.status, body.code, message, details, body.request_id ?? "");
}

function fallbackText(status: number): string {
  if (status >= 500) return SYSTEM_BUSY_TEXT;
  if (status === 413) return "文件太大，传不上去";
  return `请求失败（${status}）`;
}

const FIELDS_SHOWN = 5;

function fieldText(errors: unknown): string {
  if (!Array.isArray(errors)) return "";
  return (errors as { loc?: (string | number)[]; msg?: string }[])
    .slice(0, FIELDS_SHOWN)
    .map(({ loc = [], msg = "" }) => {
      const where = loc
        .filter((x) => x !== "body")
        .reduce<string>((path, x) => (typeof x === "number" ? `${path}[${x}]` : path ? `${path}.${x}` : x), "");
      return where ? `${where}：${msg}` : msg;
    })
    .join("；");
}
