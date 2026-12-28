// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write kms

export interface paths {
    "/v1/encrypt": {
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
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["EncryptIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["EncryptedOut"];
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
    "/v1/encrypt/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 用同一把密钥加密多条。逐条给结果。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["PlaintextsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BatchOut_EncryptedOut_"];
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
    "/v1/decrypt": {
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
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CiphertextIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DecryptedOut"];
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
    "/v1/decrypt/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一次解开多条（一个会话要用的全部凭据）。逐条给结果，一条解不开不影响别的。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CiphertextsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BatchOut_DecryptedOut_"];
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
    "/v1/rewrap": {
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
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CiphertextIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RewrappedOut"];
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
    "/v1/rewrap/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 一次换新多条（轮换以后，应用的维护任务分批换自己表里的密文）。逐条给结果。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CiphertextsIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["BatchOut_RewrappedOut_"];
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
    "/v1/data-keys": {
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
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DataKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["DataKeyOut"];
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
    "/v1/me": {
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
                        "application/json": components["schemas"]["MeOut"];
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
    "/v1/keys": {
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
                        "application/json": components["schemas"]["KeysOut"];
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
                    "application/json": components["schemas"]["KeyCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}": {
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
                    key_uuid: string;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
                    };
                };
            };
        };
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
                    key_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["KeyPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyDetailOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/v1/keys/{key_uuid}/rotate": {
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
                    key_uuid: string;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/disable": {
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
                    key_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["StatusIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/enable": {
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
                    key_uuid: string;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/callers": {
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
                    key_uuid: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["CallersPut"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/versions/{n}/disable": {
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
                    key_uuid: string;
                    n: number;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/versions/{n}/enable": {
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
                    key_uuid: string;
                    n: number;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/versions/{n}/schedule-destroy": {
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
                    key_uuid: string;
                    n: number;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DestroyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/versions/{n}/cancel-destroy": {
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
                    key_uuid: string;
                    n: number;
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
                        "application/json": components["schemas"]["KeyDetailOut"];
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
    "/v1/keys/{key_uuid}/usage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    days?: number;
                };
                header?: never;
                path: {
                    key_uuid: string;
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
                        "application/json": components["schemas"]["UsageOut"];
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
    "/v1/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    key?: string | null;
                    key_id?: string | null;
                    caller?: string | null;
                    actor_id?: string | null;
                    action?: string | null;
                    category?: string | null;
                    outcome?: string | null;
                    tenant_id?: string | null;
                    since?: string | null;
                    until?: string | null;
                    q?: string | null;
                    page?: number;
                    size?: number;
                };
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
                        "application/json": components["schemas"]["AuditPageOut"];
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
    "/v1/audit/callers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    days?: number;
                };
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
                        "application/json": string[];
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
    "/v1/audit/keys": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @description 按密钥筛选的选项：全部密钥的编码，不看有没有这把密钥的权限。 */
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
                        "application/json": string[];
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
    "/v1/root": {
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
                        "application/json": components["schemas"]["RootStatusOut"];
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
    "/v1/root/rewrap": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** @description 用当前根密钥重新加密。to = 页面显示的当前根密钥；落到还没重启的副本时回 409，可以重试。 */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody?: {
                content: {
                    "application/json": components["schemas"]["RewrapRootIn"] | null;
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["RewrapRootOut"];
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
    "/v1/configs": {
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
    "/v1/configs/{key}": {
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
    "/v1/configs/{key}/revisions": {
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
    "/v1/configs/{key}/rollback": {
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
        /** @enum {string} */
        AuditCategory: "crypto" | "admin";
        AuditEventOut: {
            id: string;
            at: string;
            category: components["schemas"]["AuditCategory"];
            action: string;
            key_id: string | null;
            key_code: string | null;
            version: number | null;
            caller: string | null;
            actor_id: string | null;
            actor_name: string | null;
            tenant_id: string | null;
            params: {
                [key: string]: unknown;
            } | null;
            outcome: components["schemas"]["Outcome"];
            reason: string | null;
            request_id: string | null;
            instance: string | null;
        };
        AuditPageOut: {
            items: components["schemas"]["AuditEventOut"][];
            total: number;
            since: string;
        };
        /** @description 和请求里的条目一一对应：每条要么是单条接口的响应，要么是 error。 */
        BatchOut_DecryptedOut_: {
            items: (components["schemas"]["DecryptedOut"] | components["schemas"]["ItemFailedOut"])[];
        };
        /** @description 和请求里的条目一一对应：每条要么是单条接口的响应，要么是 error。 */
        BatchOut_EncryptedOut_: {
            items: (components["schemas"]["EncryptedOut"] | components["schemas"]["ItemFailedOut"])[];
        };
        /** @description 和请求里的条目一一对应：每条要么是单条接口的响应，要么是 error。 */
        BatchOut_RewrappedOut_: {
            items: (components["schemas"]["RewrappedOut"] | components["schemas"]["ItemFailedOut"])[];
        };
        CallersPut: {
            callers: {
                [key: string]: components["schemas"]["Operation"][];
            };
        };
        CiphertextIn: {
            ciphertext: string;
        };
        CiphertextsIn: {
            ciphertexts: string[];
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
        DataKeyIn: {
            key: string;
        };
        DataKeyOut: {
            plaintext: string;
            ciphertext: string;
            version: number;
        };
        /** @description 一天里成功的次数。 */
        DayUsage: {
            date: string;
            encrypt: number;
            decrypt: number;
            rewrap: number;
            data_key: number;
        };
        DecryptedOut: {
            plaintext: string;
            key: string;
            version: number;
        };
        DestroyIn: {
            days?: number;
            confirm: string;
        };
        EncryptIn: {
            key: string;
            plaintext: string;
        };
        EncryptedOut: {
            ciphertext: string;
            key: string;
            version: number;
        };
        ItemFailedOut: {
            error: components["schemas"]["ItemFault"];
        };
        ItemFault: {
            status: number;
            code: string;
            message: string;
            details: {
                [key: string]: unknown;
            };
        };
        KeyCreate: {
            code: string;
            purpose?: string;
            callers: {
                [key: string]: components["schemas"]["Operation"][];
            };
        };
        KeyDetailCallerStat: {
            caller: string;
            ops: components["schemas"]["Operation"][];
            last_call: string | null;
            last24h: components["schemas"]["UsageCounts"];
        };
        KeyDetailDeniedCaller: {
            caller: string;
            count: number;
            last: string | null;
            action: string | null;
        };
        KeyDetailOut: {
            id: string;
            code: string;
            purpose: string;
            status: components["schemas"]["KeyStatus"];
            created_at: string;
            created_by: string | null;
            primary_version: number;
            primary_created_at: string;
            next_rotation: string;
            live_versions: number;
            pending_destroy: components["schemas"]["KeySummaryPendingDestroy"][];
            callers: {
                [key: string]: components["schemas"]["Operation"][];
            };
            last24h: components["schemas"]["UsageCounts"];
            level: components["schemas"]["LevelName"];
            rotation_days: number;
            versions: components["schemas"]["KeyDetailVersion"][];
            caller_stats: components["schemas"]["KeyDetailCallerStat"][];
            denied_callers: components["schemas"]["KeyDetailDeniedCaller"][];
        };
        KeyDetailVersion: {
            version: number;
            state: components["schemas"]["VersionState"];
            created_at: string;
            state_changed_at: string | null;
            destroy_after: string | null;
            destroyed_at: string | null;
            last_read: string | null;
            denied_since_disabled: number;
        };
        KeyPatch: {
            purpose: string;
        };
        /** @enum {string} */
        KeyStatus: "enabled" | "disabled";
        KeySummaryOut: {
            id: string;
            code: string;
            purpose: string;
            status: components["schemas"]["KeyStatus"];
            created_at: string;
            created_by: string | null;
            primary_version: number;
            primary_created_at: string;
            next_rotation: string;
            live_versions: number;
            pending_destroy: components["schemas"]["KeySummaryPendingDestroy"][];
            callers: {
                [key: string]: components["schemas"]["Operation"][];
            };
            last24h: components["schemas"]["UsageCounts"];
            level: components["schemas"]["LevelName"];
        };
        KeySummaryPendingDestroy: {
            version: number;
            destroy_after: string;
        };
        KeysOut: {
            items: components["schemas"]["KeySummaryOut"][];
            callers: string[];
            rotation_days: number;
        };
        /** @enum {string} */
        LevelName: "NONE" | "READ" | "WRITE" | "OWNER";
        MeOut: {
            id: string;
            name: string;
            account: string;
            tenant_id: string;
            key_all: components["schemas"]["LevelName"];
            key_levels: {
                [key: string]: components["schemas"]["LevelName"];
            };
            can_audit: boolean;
            rotation_days: number;
            destroy_days: [
                number,
                number
            ];
            max_plaintext: number;
        };
        /** @enum {string} */
        Operation: "encrypt" | "decrypt" | "rewrap" | "data_key";
        /** @enum {string} */
        Outcome: "ok" | "denied" | "failed";
        PlaintextsIn: {
            key: string;
            plaintexts: string[];
        };
        RewrapRootIn: {
            to?: string;
        };
        RewrapRootOut: {
            rewrapped: number;
            current: string;
            remaining: number;
        };
        RewrappedOut: {
            ciphertext: string;
            version: number;
            rewrapped: boolean;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RootStatusOut: {
            source: string;
            path: string;
            instance: string;
            current: string;
            materials: number;
            roots: components["schemas"]["RootStatusRoot"][];
            can_rewrap: boolean;
        };
        RootStatusRoot: {
            id: string;
            current: boolean;
            materials: number;
            missing: boolean;
        };
        SetIn: {
            value?: unknown | null;
            expected_version: number;
            note?: string;
        };
        StatusIn: {
            confirm?: string;
        };
        /** @description 一段时间里：各操作成功几次，被拒、失败几次。 */
        UsageCounts: {
            encrypt: number;
            decrypt: number;
            rewrap: number;
            data_key: number;
            denied: number;
            failed: number;
        };
        UsageOut: {
            key_id: string;
            days: components["schemas"]["DayUsage"][];
        };
        /** @enum {string} */
        VersionState: "primary" | "enabled" | "disabled" | "pending_destroy" | "destroyed";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AuditCategory = components['schemas']['AuditCategory'];
export type AuditEventOut = components['schemas']['AuditEventOut'];
export type AuditPageOut = components['schemas']['AuditPageOut'];
export type BatchOut_DecryptedOut_ = components['schemas']['BatchOut_DecryptedOut_'];
export type BatchOut_EncryptedOut_ = components['schemas']['BatchOut_EncryptedOut_'];
export type BatchOut_RewrappedOut_ = components['schemas']['BatchOut_RewrappedOut_'];
export type CallersPut = components['schemas']['CallersPut'];
export type CiphertextIn = components['schemas']['CiphertextIn'];
export type CiphertextsIn = components['schemas']['CiphertextsIn'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type DataKeyIn = components['schemas']['DataKeyIn'];
export type DataKeyOut = components['schemas']['DataKeyOut'];
export type DayUsage = components['schemas']['DayUsage'];
export type DecryptedOut = components['schemas']['DecryptedOut'];
export type DestroyIn = components['schemas']['DestroyIn'];
export type EncryptIn = components['schemas']['EncryptIn'];
export type EncryptedOut = components['schemas']['EncryptedOut'];
export type ItemFailedOut = components['schemas']['ItemFailedOut'];
export type ItemFault = components['schemas']['ItemFault'];
export type KeyCreate = components['schemas']['KeyCreate'];
export type KeyDetailCallerStat = components['schemas']['KeyDetailCallerStat'];
export type KeyDetailDeniedCaller = components['schemas']['KeyDetailDeniedCaller'];
export type KeyDetailOut = components['schemas']['KeyDetailOut'];
export type KeyDetailVersion = components['schemas']['KeyDetailVersion'];
export type KeyPatch = components['schemas']['KeyPatch'];
export type KeyStatus = components['schemas']['KeyStatus'];
export type KeySummaryOut = components['schemas']['KeySummaryOut'];
export type KeySummaryPendingDestroy = components['schemas']['KeySummaryPendingDestroy'];
export type KeysOut = components['schemas']['KeysOut'];
export type LevelName = components['schemas']['LevelName'];
export type MeOut = components['schemas']['MeOut'];
export type Operation = components['schemas']['Operation'];
export type Outcome = components['schemas']['Outcome'];
export type PlaintextsIn = components['schemas']['PlaintextsIn'];
export type RewrapRootIn = components['schemas']['RewrapRootIn'];
export type RewrapRootOut = components['schemas']['RewrapRootOut'];
export type RewrappedOut = components['schemas']['RewrappedOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RootStatusOut = components['schemas']['RootStatusOut'];
export type RootStatusRoot = components['schemas']['RootStatusRoot'];
export type SetIn = components['schemas']['SetIn'];
export type StatusIn = components['schemas']['StatusIn'];
export type UsageCounts = components['schemas']['UsageCounts'];
export type UsageOut = components['schemas']['UsageOut'];
export type VersionState = components['schemas']['VersionState'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
