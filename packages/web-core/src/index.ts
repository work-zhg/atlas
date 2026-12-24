/** 前端和手机 App 共用的底子。各应用只在自己的 lib/api.ts 里写：接口在哪、有没有自己的特殊情况。 */
export { ApiError, SYSTEM_BUSY_TEXT, toApiError } from "./errors";
export {
  apiUrl,
  makeHttp,
  retryServerError,
  send,
  type ClientConfig,
  type Http,
  type Query,
  type RequestOptions,
  type SavedFile,
  type WriteOptions,
} from "./http";
export { atLeast, higher, type Level } from "./level";
export { saveFile } from "./save";
export { typedHttp, type TypedHttp } from "./typed";
export { UC_API_BASE, csrfHeaders, loginUrl, logout, refreshSession, webClient } from "./session";
