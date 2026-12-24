/**
 * 按路径得到类型的请求：路径对着后端的接口说明（@atlas/api-types），返回值、请求体、查询参数的类型
 * 由它推出来，不用在调用处写。路径写错、字段写错、少传必填的，编译时就报错。
 *
 *     export const api = typedHttp<paths, "/v1">(webClient(`${API_BASE}/v1`));
 *     const key = await api.get(`/keys/${id}`);          // KeyDetailOut
 *     await api.post("/keys", { code, purpose });        // 缺字段、多字段都报错
 *
 * ★ 路径要直接写在调用处（或 as const 的变量）：先存进 string 变量，编译器就不知道是哪个接口了。
 * ★ 只有类型，运行时还是 makeHttp 那一个。
 */
import { makeHttp, type ClientConfig, type Query, type RequestOptions, type SavedFile, type WriteOptions } from "./http";

type Verb = "get" | "post" | "put" | "patch" | "delete";
/** 接口说明里的一个路径（openapi-typescript 的 paths） */
type Paths = object;

/** 后端的路径模板的一段，对上调用处的一段：{key_id} 对上任何一段 */
type SameSegment<Key, Used> = Key extends `{${string}}` ? true : Used extends Key ? true : false;

type SamePath<Key, Used> = Key extends `${infer KeyHead}/${infer KeyRest}`
  ? Used extends `${infer UsedHead}/${infer UsedRest}`
    ? SameSegment<KeyHead, UsedHead> extends true
      ? SamePath<KeyRest, UsedRest>
      : false
    : false
  : Used extends `${string}/${string}`
    ? false
    : SameSegment<Key, Used>;

/** 有这个方法的路径 */
type KeysWith<P extends Paths, M extends Verb> = {
  [K in keyof P]: P[K] extends { [_ in M]: { responses: unknown } } ? K : never;
}[keyof P];

/** 调用处写的路径 → 后端的哪一个。写死的优先：/keys/batch 不会被当成 /keys/{id} */
type Resolve<P extends Paths, M extends Verb, Used extends string> = Used extends KeysWith<P, M>
  ? Used
  : { [K in KeysWith<P, M>]: SamePath<K, Used> extends true ? K : never }[KeysWith<P, M>];

type Operation<P extends Paths, M extends Verb, Used extends string> =
  Resolve<P, M, Used> extends infer K extends keyof P ? P[K][M & keyof P[K]] : never;

/** 成功时返回什么；没有内容（204）是 undefined */
type Answer<Op> = Op extends { responses: infer R }
  ? { [Status in keyof R]: R[Status] extends { content: { "application/json": infer Body } } ? Body : undefined }[keyof R]
  : never;

/** 请求体：JSON 按接口说明；表单上传是 FormData；可以不给的多一个 undefined */
type Body<Op> = Op extends { requestBody?: infer R }
  ? NonNullable<R> extends { content: { "application/json": infer B } }
    ? B | (Op extends { requestBody: unknown } ? never : undefined)
    : NonNullable<R> extends { content: object }
      ? FormData
      : undefined
  : undefined;

/** 查询参数：接口说明里有的才能写；空的（null、undefined、空串）不发 */
type QueryOf<Op> = Op extends { parameters: { query?: infer Q } }
  ? [NonNullable<Q>] extends [never]
    ? undefined
    : { [K in keyof NonNullable<Q>]: NonNullable<Q>[K] | null | undefined }
  : undefined;

/** 路径对不上：把「写成了什么」亮在报错里 */
type Checked<P extends Paths, M extends Verb, Used extends string, Base extends string, Written> = [
  Resolve<P, M, `${Base}${Used}`>,
] extends [never]
  ? { 后端没有这个接口: `${Uppercase<M>} ${Base}${Used}` }
  : Written;

/** 必填的要给；接口说可以不给、或者字段全是可选的，就可以不给 */
type BodyArgs<B> = [B] extends [undefined]
  ? [body?: undefined]
  : undefined extends B
    ? [body?: B]
    : object extends B
      ? [body?: B]
      : [body: B];
type QueryArgs<Q> = [Q] extends [undefined] ? [query?: undefined] : object extends Q ? [query?: Q] : [query: Q];

export interface TypedHttp<P extends Paths, Base extends string = ""> {
  get: <const U extends string>(
    path: Checked<P, "get", U, Base, U>,
    ...rest: [...QueryArgs<QueryOf<Operation<P, "get", `${Base}${U}`>>>, signal?: AbortSignal]
  ) => Promise<Answer<Operation<P, "get", `${Base}${U}`>>>;
  post: Write<P, "post", Base>;
  put: Write<P, "put", Base>;
  patch: Write<P, "patch", Base>;
  del: <const U extends string>(
    path: Checked<P, "delete", U, Base, U>,
    ...rest: QueryArgs<QueryOf<Operation<P, "delete", `${Base}${U}`>>>
  ) => Promise<Answer<Operation<P, "delete", `${Base}${U}`>>>;
  /** 把一个文件原样传上去 */
  putFile: <const U extends string>(
    path: Checked<P, "put", U, Base, U>,
    file: Blob,
    ...rest: QueryArgs<QueryOf<Operation<P, "put", `${Base}${U}`>>>
  ) => Promise<Answer<Operation<P, "put", `${Base}${U}`>>>;
  /** 文本原文 */
  text: <const U extends string>(path: Checked<P, "get", U, Base, U>, query?: Query) => Promise<string>;
  /** 要存成文件的响应（配合 saveFile） */
  file: (path: string, opts?: RequestOptions) => Promise<SavedFile>;
}

type Write<P extends Paths, M extends Verb, Base extends string> = <const U extends string>(
  path: Checked<P, M, U, Base, U>,
  ...rest: [
    ...BodyArgs<Body<Operation<P, M, `${Base}${U}`>>>,
    opts?: Omit<WriteOptions, "query"> & { query?: QueryOf<Operation<P, M, `${Base}${U}`>> },
  ]
) => Promise<Answer<Operation<P, M, `${Base}${U}`>>>;

/** P：这个服务的 paths；Base：client 的地址里已经带上的那段路径。 */
export function typedHttp<P extends Paths, Base extends string = "">(client: ClientConfig): TypedHttp<P, Base> {
  return makeHttp(client) as unknown as TypedHttp<P, Base>;
}
