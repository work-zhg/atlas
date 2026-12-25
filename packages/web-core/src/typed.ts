import { makeHttp, type ClientConfig, type Query, type RequestOptions, type SavedFile, type WriteOptions } from "./http";

type Verb = "get" | "post" | "put" | "patch" | "delete";
type Paths = object;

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

type KeysWith<P extends Paths, M extends Verb> = {
  [K in keyof P]: P[K] extends { [_ in M]: { responses: unknown } } ? K : never;
}[keyof P];

type Resolve<P extends Paths, M extends Verb, Used extends string> = Used extends KeysWith<P, M>
  ? Used
  : { [K in KeysWith<P, M>]: SamePath<K, Used> extends true ? K : never }[KeysWith<P, M>];

type Operation<P extends Paths, M extends Verb, Used extends string> =
  Resolve<P, M, Used> extends infer K extends keyof P ? P[K][M & keyof P[K]] : never;

type Answer<Op> = Op extends { responses: infer R }
  ? { [Status in keyof R]: R[Status] extends { content: { "application/json": infer Body } } ? Body : undefined }[keyof R]
  : never;

type Body<Op> = Op extends { requestBody?: infer R }
  ? NonNullable<R> extends { content: { "application/json": infer B } }
    ? B | (Op extends { requestBody: unknown } ? never : undefined)
    : NonNullable<R> extends { content: object }
      ? FormData
      : undefined
  : undefined;

type QueryOf<Op> = Op extends { parameters: { query?: infer Q } }
  ? [NonNullable<Q>] extends [never]
    ? undefined
    : { [K in keyof NonNullable<Q>]: NonNullable<Q>[K] | null | undefined }
  : undefined;

type Checked<P extends Paths, M extends Verb, Used extends string, Base extends string, Written> = [
  Resolve<P, M, `${Base}${Used}`>,
] extends [never]
  ? { 后端没有这个接口: `${Uppercase<M>} ${Base}${Used}` }
  : Written;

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
  putFile: <const U extends string>(
    path: Checked<P, "put", U, Base, U>,
    file: Blob,
    ...rest: QueryArgs<QueryOf<Operation<P, "put", `${Base}${U}`>>>
  ) => Promise<Answer<Operation<P, "put", `${Base}${U}`>>>;
  text: <const U extends string>(path: Checked<P, "get", U, Base, U>, query?: Query) => Promise<string>;
  file: (path: string, opts?: RequestOptions) => Promise<SavedFile>;
}

type Write<P extends Paths, M extends Verb, Base extends string> = <const U extends string>(
  path: Checked<P, M, U, Base, U>,
  ...rest: [
    ...BodyArgs<Body<Operation<P, M, `${Base}${U}`>>>,
    opts?: Omit<WriteOptions, "query"> & { query?: QueryOf<Operation<P, M, `${Base}${U}`>> },
  ]
) => Promise<Answer<Operation<P, M, `${Base}${U}`>>>;

export function typedHttp<P extends Paths, Base extends string = "">(client: ClientConfig): TypedHttp<P, Base> {
  return makeHttp(client) as unknown as TypedHttp<P, Base>;
}
