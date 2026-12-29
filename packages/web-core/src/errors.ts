import { clauses, t } from "./translate";

export const SYSTEM_BUSY_TEXT = t("common.systemBusy");
export const OFFLINE_TEXT = t("common.offline");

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
  const message = fields ? t("request.withFields", { message: body.message, fields }) : body.message;
  return new ApiError(res.status, body.code, message, details, body.request_id ?? "");
}

function fallbackText(status: number): string {
  if (status >= 500) return SYSTEM_BUSY_TEXT;
  if (status === 413) return t("request.fileTooLarge");
  return t("request.failed", { status });
}

const FIELDS_SHOWN = 5;

function fieldText(errors: unknown): string {
  if (!Array.isArray(errors)) return "";
  const said = (errors as { loc?: (string | number)[]; msg?: string }[])
    .slice(0, FIELDS_SHOWN)
    .map(({ loc = [], msg = "" }) => {
      const where = loc
        .filter((x) => x !== "body")
        .reduce<string>((path, x) => (typeof x === "number" ? `${path}[${x}]` : path ? `${path}.${x}` : x), "");
      return where ? t("request.field", { where, message: msg }) : msg;
    });
  return clauses(said);
}
