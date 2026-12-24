/**
 * 全平台的错误响应是一种格式（infra-platform/libs/servicekit 的 errors.py，API 网关自己的拒绝也一样）：
 *
 *   {"code": "REPORT_NAME_TAKEN", "message": "已经有同名的看板，换个名字", "details": {…}, "request_id": "7f3a…"}
 *
 * 页面按 code 决定怎么做，不匹配文字；message 直接给人看（用 @atlas/ui 的 errorText）。
 */

/** 没拿到我们自己格式的 5xx（中间某一层回的页面）也这样说：用户处理不了，状态码对他没有用。 */
export const SYSTEM_BUSY_TEXT = "系统忙不过来了，请稍后再试";

export class ApiError extends Error {
  readonly status: number;
  /** 大写，如 DRAFT_CONFLICT；没拿到我们自己格式的响应时是 HTTP_<状态码> */
  readonly code: string;
  readonly details: Record<string, unknown>;
  /** 这次请求的编号：服务端出错时显示给用户报修 */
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

/** 字段太多时只说前几个：改完再提交会看到剩下的 */
const FIELDS_SHOWN = 5;

/**
 * 请求参数没通过校验：说清是哪个字段，如「services[0].credential.type：Input should be 'none', 'apikey'…」。
 * 只说「请求参数不正确」，手写 JSON 的人不知道错在哪。
 */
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
