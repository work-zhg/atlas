// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write memory

export interface paths {
    "/v1/scopes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopesOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/scopes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpsScopesOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ScopeCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/scopes/{scope}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ScopePatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ScopeOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/scopes/{scope}/instances": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 按部分关联主键列实例（例如删除某个用户的全部数据前，列出 uid=… 的全部实例）。
         *
         *     打开数据权限开关的作用域只列出调用用户至少能读的。
         */
        get: {
            parameters: {
                query?: {
                    limit?: number;
                };
                header?: never;
                path: {
                    scope: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InstancesOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/register": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 登记实例归属（§3.7）。幂等：已登记的直接返回；开关关闭的作用域只建实例，不碰用户中心。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RegisterIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RegisterOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** @description 彻底删除整个实例。打开开关的作用域先清用户中心里的授权（失败则整体不删，稍后重试）。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/topics": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 主题目录：每个主题的编码、描述、扩展属性、当前大小、版本号。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["CatalogOut"];
                    };
                };
            };
        };
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TopicCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TopicOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/topics/{code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 一个主题和它的全部有效条目（按编号排）。 */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LoadTopicOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                204: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content?: never;
                };
            };
        };
        options?: never;
        head?: never;
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TopicPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["UpdateTopicOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/topics/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 若干主题和它们的全部有效条目（客户端重建常驻内容时一次取完，不逐个加载）。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["TopicsLoadIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["LoadTopicsOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/topics/{code}/split": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SplitIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SplitTopicOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/writes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["WriteIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["WriteResult"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/moves": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MoveIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MoveOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/entries": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    status?: string;
                    topic?: string | null;
                    source?: string | null;
                    /** @description 出处过滤：JSON 对象，按包含关系匹配，如 {"thread": "…"} */
                    origin?: string | null;
                    q?: string | null;
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EntriesOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/entries/{number}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EntryChainOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["PurgeEntryOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/entries/{number}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    number: number;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["RestoreIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RestoreEntryOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    kind?: string | null;
                    source?: string | null;
                    /** @description 出处过滤：JSON 对象，按包含关系匹配，如 {"thread": "…"} */
                    origin?: string | null;
                    since?: string | null;
                    limit?: number;
                    offset?: number;
                };
                header?: never;
                path: {
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RevisionsOut"];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/v1/scopes/{scope}/instances/{key}/revisions/{revision_id}/undo": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    revision_id: string;
                    scope: string;
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["UndoIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["UndoOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenants/{tenant_uuid}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantCreatedOut"];
                    };
                };
            };
        };
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_uuid: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["TenantPurgeOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/tenant-setup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["SetupItemOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["SetIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}/revisions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody?: never;
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigRevisionOut"][];
                    };
                };
            };
        };
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/ops/v1/configs/{key}/rollback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    key: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["RollbackIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ConfigOut"];
                    };
                };
            };
        };
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        CatalogOut: {
            scope: string;
            key: {
                [key: string]: string;
            };
            id: string | null;
            version: number;
            topics: components["schemas"]["TopicOut"][];
        };
        ConfigOut: {
            key: string;
            type: string;
            /** @description system = 系统参数；tenant = 租户设置 */
            scope: string;
            description: string;
            default: unknown;
            /** @description 库里覆盖的值；null = 用默认值（租户设置：用系统值） */
            value: unknown | null;
            /** @description 租户设置的系统值（看某个租户的值时才有） */
            inherited: unknown | null;
            effective: unknown;
            overridden: boolean;
            restart: boolean;
            /** @description 含有密钥：value、inherited、effective 都是 null，设没设过看 overridden */
            secret: boolean;
            version: number;
            updated_by: string;
            /** Format: date-time */
            updated_at: string;
        };
        ConfigRevisionOut: {
            version: number;
            /** @description null = 默认值；含有密钥的参数一律是 null */
            value: unknown | null;
            /** @description 这一版设了值；false = 用默认值 */
            overridden: boolean;
            note: string;
            changed_by: string;
            /** Format: date-time */
            created_at: string;
        };
        EntriesOut: {
            data: components["schemas"]["EntryOut"][];
            total: number;
        };
        EntryChainOut: {
            entry: components["schemas"]["EntryOut"];
            chain: components["schemas"]["EntryOut"][];
        };
        /** @description 这次写入作废的原因：要删的条目已经有更新的信息。 */
        EntryConflict: {
            number: number;
            current: number | null;
            current_at: string;
        };
        EntryOut: {
            number: number;
            content: string;
            topic: string | null;
            occurred_at: string;
            source: string;
            origin: {
                [key: string]: unknown;
            } | null;
            status: string;
            superseded_by: number | null;
            retired_at: string | null;
            created_at: string;
        };
        InstanceRow: {
            key: {
                [key: string]: string;
            };
            id: string;
            version: number;
            registered: boolean;
        };
        InstancesOut: {
            data: components["schemas"]["InstanceRow"][];
        };
        LoadTopicOut: {
            topic: components["schemas"]["TopicOut"];
            entries: components["schemas"]["EntryOut"][];
        };
        LoadTopicsOut: {
            data: components["schemas"]["LoadTopicOut"][];
        };
        MoveIn: {
            entries: number[];
            to_topic: string;
        };
        MoveOut: {
            changed: components["schemas"]["TopicChangeOut"][];
        };
        OpsScopesOut: {
            data: components["schemas"]["ScopeOut"][];
        };
        PurgeEntryOut: {
            purged: number[];
            changed: components["schemas"]["TopicChangeOut"][];
        };
        RegisterIn: {
            owner_uid: string;
        };
        RegisterOut: {
            scope: string;
            key: {
                [key: string]: string;
            };
            id: string;
            check_permission: boolean;
            registered: boolean;
            owner_written: boolean;
        };
        RestoreEntryOut: {
            entry: components["schemas"]["EntryOut"];
            changed: components["schemas"]["TopicChangeOut"][];
        };
        RestoreIn: {
            topic?: string | null;
            source?: string;
            origin?: {
                [key: string]: unknown;
            } | null;
        };
        RevisionOut: {
            id: string;
            kind: string;
            topic: string | null;
            removed: number[];
            added: number[];
            occurred_at: string;
            source: string | null;
            origin: {
                [key: string]: unknown;
            } | null;
            detail: {
                [key: string]: unknown;
            } | null;
            undoes: string | null;
            undone_by: string | null;
            created_at: string;
        };
        RevisionsOut: {
            data: components["schemas"]["RevisionOut"][];
            total: number;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        ScopeCreate: {
            code: string;
            description?: string;
            key_fields: string[];
            check_permission?: boolean;
            data_code?: string | null;
        };
        ScopeOut: {
            code: string;
            description: string;
            key_fields: string[];
            check_permission: boolean;
            data_code: string | null;
            created_at: string;
            updated_at: string;
        };
        ScopePatch: {
            description?: string | null;
            check_permission?: boolean | null;
            data_code?: string | null;
        };
        ScopesOut: {
            data: components["schemas"]["ScopeOut"][];
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        SetupItemOut: {
            code: string;
            name: string;
            description: string;
            default_on: boolean;
        };
        SetupOutcomeOut: {
            item: string;
            status: components["schemas"]["SetupStatus"];
            note: string;
            translations: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        /** @enum {string} */
        SetupStatus: "DONE" | "SKIPPED" | "ALREADY";
        SplitGroupIn: {
            code: string;
            description?: string;
            attrs?: {
                [key: string]: unknown;
            };
            entries: number[];
        };
        SplitIn: {
            expected_version: number;
            groups: components["schemas"]["SplitGroupIn"][];
        };
        SplitTopicOut: {
            topics: components["schemas"]["TopicOut"][];
            changed: components["schemas"]["TopicChangeOut"][];
        };
        TenantCreatedOut: {
            tenant_uuid: string;
            setup: components["schemas"]["SetupOutcomeOut"][];
        };
        TenantPurgeOut: {
            deleted: {
                [key: string]: number;
            };
            remaining: boolean;
        };
        TopicChangeOut: {
            topic: string;
            version_before: number;
            version_after: number;
        };
        TopicCreate: {
            code: string;
            description?: string;
            attrs?: {
                [key: string]: unknown;
            };
        };
        TopicOut: {
            code: string;
            description: string;
            attrs: {
                [key: string]: unknown;
            };
            status: string;
            version: number;
            entry_count: number;
            char_count: number;
            split_into: string[] | null;
            created_at: string;
            updated_at: string;
        };
        TopicPatch: {
            description?: string | null;
            attrs?: {
                [key: string]: unknown;
            } | null;
        };
        TopicsLoadIn: {
            codes: string[];
        };
        UndoIn: {
            source?: string;
            origin?: {
                [key: string]: unknown;
            } | null;
        };
        UndoOut: {
            revision: components["schemas"]["RevisionOut"];
            changed: components["schemas"]["TopicChangeOut"][];
        };
        UpdateTopicOut: {
            topic: components["schemas"]["TopicOut"];
            changed: components["schemas"]["TopicChangeOut"][];
        };
        /** @description 一次写入：删除若干旧条目 + 至多新增一条，在一个事务里完成（§3.5）。 */
        WriteIn: {
            topic?: string | null;
            content?: string | null;
            remove?: number[];
            /** Format: date-time */
            occurred_at: string;
            source?: string;
            origin?: {
                [key: string]: unknown;
            } | null;
            idempotency_key?: string | null;
        };
        /** @description 一次写入的结果：接口原样返回，也原样存在修订上供幂等重放。 */
        WriteResult: {
            /** @enum {string} */
            outcome: "applied" | "discarded";
            revision: string | null;
            added: components["schemas"]["EntryOut"] | null;
            removed: number[];
            skipped: number[];
            changed: components["schemas"]["TopicChangeOut"][];
            conflicts: components["schemas"]["EntryConflict"][];
            /** @constant */
            reason?: "newer";
            replayed?: boolean;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type CatalogOut = components['schemas']['CatalogOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type EntriesOut = components['schemas']['EntriesOut'];
export type EntryChainOut = components['schemas']['EntryChainOut'];
export type EntryConflict = components['schemas']['EntryConflict'];
export type EntryOut = components['schemas']['EntryOut'];
export type InstanceRow = components['schemas']['InstanceRow'];
export type InstancesOut = components['schemas']['InstancesOut'];
export type LoadTopicOut = components['schemas']['LoadTopicOut'];
export type LoadTopicsOut = components['schemas']['LoadTopicsOut'];
export type MoveIn = components['schemas']['MoveIn'];
export type MoveOut = components['schemas']['MoveOut'];
export type OpsScopesOut = components['schemas']['OpsScopesOut'];
export type PurgeEntryOut = components['schemas']['PurgeEntryOut'];
export type RegisterIn = components['schemas']['RegisterIn'];
export type RegisterOut = components['schemas']['RegisterOut'];
export type RestoreEntryOut = components['schemas']['RestoreEntryOut'];
export type RestoreIn = components['schemas']['RestoreIn'];
export type RevisionOut = components['schemas']['RevisionOut'];
export type RevisionsOut = components['schemas']['RevisionsOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type ScopeCreate = components['schemas']['ScopeCreate'];
export type ScopeOut = components['schemas']['ScopeOut'];
export type ScopePatch = components['schemas']['ScopePatch'];
export type ScopesOut = components['schemas']['ScopesOut'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type SplitGroupIn = components['schemas']['SplitGroupIn'];
export type SplitIn = components['schemas']['SplitIn'];
export type SplitTopicOut = components['schemas']['SplitTopicOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type TopicChangeOut = components['schemas']['TopicChangeOut'];
export type TopicCreate = components['schemas']['TopicCreate'];
export type TopicOut = components['schemas']['TopicOut'];
export type TopicPatch = components['schemas']['TopicPatch'];
export type TopicsLoadIn = components['schemas']['TopicsLoadIn'];
export type UndoIn = components['schemas']['UndoIn'];
export type UndoOut = components['schemas']['UndoOut'];
export type UpdateTopicOut = components['schemas']['UpdateTopicOut'];
export type WriteIn = components['schemas']['WriteIn'];
export type WriteResult = components['schemas']['WriteResult'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
