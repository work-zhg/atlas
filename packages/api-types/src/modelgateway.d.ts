// 由 scripts/api_types.py 从后端的接口说明生成，不要手改。
// 后端改了接口：uv run python scripts/api_types.py write modelgateway

export interface paths {
    "/api/v1/providers": {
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
                        "application/json": components["schemas"]["ProviderOut"][];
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
    "/api/v1/accounts": {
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
                        "application/json": components["schemas"]["AccountOut"][];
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
                    "application/json": components["schemas"]["AccountIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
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
    "/api/v1/accounts/test": {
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
                    "application/json": components["schemas"]["AccountDraftTest"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProbeOut"];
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
    "/api/v1/accounts/{account_id}": {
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
                    account_id: string;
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
                        "application/json": components["schemas"]["AccountOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    account_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AccountIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["AccountOut"];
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
                    account_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/accounts/{account_id}/test": {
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
                    account_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AccountTestIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProbeOut"];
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
    "/api/v1/accounts/{account_id}/enable": {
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
                    account_id: string;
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
                        "application/json": components["schemas"]["AccountOut"];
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
    "/api/v1/accounts/{account_id}/disable": {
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
                    account_id: string;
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
                        "application/json": components["schemas"]["AccountOut"];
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
    "/api/v1/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description 同一个目录，按调用主体给不同的内容：受信任的应用拿可调用目录（含能力规格和此刻可不可用），
         *     管理员拿全部（含线路、冷却状态），普通员工拿自己能选的。
         *
         *     不分页：模型是管理员登记的，加上从市场添加的一共几十个；选择器和编辑器要整份。
         */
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
                        "application/json": components["schemas"]["ModelOut"][] | components["schemas"]["InternalModelOut"][];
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
                    "application/json": components["schemas"]["ModelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ModelOut"];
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
    "/api/v1/param-catalog": {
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
                        "application/json": components["schemas"]["ParamCatalogOut"];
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
    "/api/v1/models/{model_id}": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["ModelOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    model_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ModelUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ModelOut"];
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
                    model_id: string;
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
                        "application/json": components["schemas"]["ModelDeletedOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/models/{model_id}/enable": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["ModelOut"];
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
    "/api/v1/models/{model_id}/disable": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["ModelOut"];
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
    "/api/v1/models/{model_id}/grants": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["GrantOut"][];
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
                    model_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["GrantIn"][];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["GrantOut"][];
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
    "/api/v1/models/{model_id}/grants/{acl_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    model_id: string;
                    acl_id: string;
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
                        "application/json": components["schemas"]["GrantRevokedOut"];
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/me": {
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
    "/api/v1/keys/me": {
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
                        "application/json": components["schemas"]["KeyOut"][];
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
                    "application/json": components["schemas"]["KeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeySecretOut"];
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
    "/api/v1/keys/me/{key_id}": {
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
                    key_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["KeyUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
                    key_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/keys/me/{key_id}/reset": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeySecretOut"];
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
    "/api/v1/keys/me/{key_id}/block": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/me/{key_id}/unblock": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    key_type?: components["schemas"]["KeyType"] | null;
                    client_type?: string | null;
                    status?: components["schemas"]["KeyStatus"] | null;
                    q?: string | null;
                    limit?: number;
                    offset?: number;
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
                        "application/json": components["schemas"]["KeysPage"];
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
    "/api/v1/client-types": {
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
                        "application/json": components["schemas"]["ClientTypeOut"][];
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
    "/api/v1/client-keys": {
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
                    "application/json": components["schemas"]["ClientKeyIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/{key_id}": {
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
                    key_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["KeyUpdate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
                    key_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/keys/{key_id}/reset": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/{key_id}/block": {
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
                    key_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["BlockIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/{key_id}/unblock": {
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
                    key_id: string;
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
                        "application/json": components["schemas"]["KeyOut"];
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
    "/api/v1/keys/clients/{client_type}/{client_code}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** @description 没有就建（幂等）。新智能体默认分配全部公有对话模型（client_key_default_public），马上能用。 */
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    client_type: string;
                    client_code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ClientKeyName"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        post?: never;
        /** @description 对象删除时。没有也算成功。 */
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    client_type: string;
                    client_code: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        /** @description 对象改名时同步。 */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    client_type: string;
                    client_code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ClientKeyName"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/api/v1/keys/clients/{client_type}/{client_code}/credential": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * @description ★ 唯一返回客户端 Key 原文的地方（只有 active 时给）。只在内网：外网网关不转发
         *     /keys/clients/，经它来的请求 X-Caller-App 也只会是 gateway。
         */
        get: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    client_type: string;
                    client_code: string;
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
                        "application/json": components["schemas"]["InternalClientKeyOut"];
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
    "/api/v1/calls": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    scope?: "mine" | "all";
                    model?: string | null;
                    status?: components["schemas"]["CallStatus"] | null;
                    key_id?: string | null;
                    since?: string | null;
                    until?: string | null;
                    before?: string | null;
                    limit?: number;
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
                        "application/json": components["schemas"]["CallsPage"];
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
    "/api/v1/calls/summary": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: {
            parameters: {
                query?: {
                    by?: "model" | "key" | "day";
                    scope?: "mine" | "all";
                    since?: string | null;
                    until?: string | null;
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
                        "application/json": components["schemas"]["CallSummaryOut"][];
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
    "/internal/client-keys": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @deprecated */
        get: {
            parameters: {
                query: {
                    client_type: string;
                    client_code: string;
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
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        put?: never;
        /** @deprecated */
        post: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ClientKeyCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        /** @deprecated */
        delete: {
            parameters: {
                query: {
                    client_type: string;
                    client_code: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        /** @deprecated */
        patch: {
            parameters: {
                query?: never;
                header?: never;
                path?: never;
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["ClientKeyCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["InternalClientKeyOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/internal/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** @deprecated */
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
                        "application/json": components["schemas"]["InternalCatalogOut"];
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
    "/api/v1/market/models": {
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
                        "application/json": components["schemas"]["MarketModelOut"][];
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
    "/api/v1/market/adoptions": {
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
                    "application/json": components["schemas"]["AdoptIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketModelOut"];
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
    "/api/v1/market/adoptions/{adoption_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    adoption_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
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
                    adoption_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["AdoptionPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketModelOut"];
                    };
                };
            };
        };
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
    "/ops/v1/jobs": {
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
                        "application/json": components["schemas"]["JobsOut"];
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
    "/ops/v1/market/providers": {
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
                        "application/json": components["schemas"]["ProviderOut"][];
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
    "/ops/v1/market/models": {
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
                        "application/json": components["schemas"]["OpsMarketModelOut"][];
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
                    "application/json": components["schemas"]["MarketModelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
    "/ops/v1/market/models/probe": {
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
                    "application/json": components["schemas"]["MarketModelIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["ProbeOut"];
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
    "/ops/v1/market/models/{model_id}": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
                    model_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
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
                    model_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["MarketModelPatch"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpsMarketModelOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/market/models/{model_id}/probe": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["ProbeOut"];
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
    "/ops/v1/market/models/{model_id}/delist": {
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
                    model_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["DelistIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
    "/ops/v1/market/models/{model_id}/relist": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
    "/ops/v1/market/models/{model_id}/disable": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
    "/ops/v1/market/models/{model_id}/enable": {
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
                    model_id: string;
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
                        "application/json": components["schemas"]["OpsMarketModelOut"];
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
    "/ops/v1/market/models/{model_id}/offer": {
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
                    model_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["OfferIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["OfferedOut"];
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
    "/ops/v1/market/tenants/{tenant_id}/adoptions": {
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
                    tenant_id: string;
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
                        "application/json": components["schemas"]["MarketModelOut"][];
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
    "/ops/v1/market/tenants/{tenant_id}/adoptions/{adoption_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    tenant_id: string;
                    adoption_id: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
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
                    tenant_id: string;
                    adoption_id: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["LimitIOInput"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["MarketModelOut"];
                    };
                };
            };
        };
        trace?: never;
    };
    "/ops/v1/param-catalog": {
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
                        "application/json": components["schemas"]["ParamCatalogOut"];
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
    "/ops/v1/param-styles": {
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
                        "application/json": components["schemas"]["StyleOut"][];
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
                    "application/json": components["schemas"]["StyleCreate"];
                };
            };
            responses: {
                /** @description Successful Response */
                201: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["StyleOut"];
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
    "/ops/v1/param-styles/{code}": {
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
                    code: string;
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
                        "application/json": components["schemas"]["StyleOut"];
                    };
                };
            };
        };
        put: {
            parameters: {
                query?: never;
                header?: never;
                path: {
                    code: string;
                };
                cookie?: never;
            };
            requestBody: {
                content: {
                    "application/json": components["schemas"]["StyleIn"];
                };
            };
            responses: {
                /** @description Successful Response */
                200: {
                    headers: {
                        [name: string]: unknown;
                    };
                    content: {
                        "application/json": components["schemas"]["StyleOut"];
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
                    code: string;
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
                        "application/json": {
                            [key: string]: boolean;
                        };
                    };
                };
            };
        };
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        AccountDraftTest: {
            name: string;
            provider: string;
            endpoints: {
                [key: string]: string;
            };
            secret?: string | null;
            egress?: components["schemas"]["Egress"];
            first_content_timeout_s?: number | null;
            balance_alert?: number | string | null;
            remark?: string;
            enabled?: boolean;
            upstream_model?: string | null;
        };
        AccountIn: {
            name: string;
            provider: string;
            endpoints: {
                [key: string]: string;
            };
            secret?: string | null;
            egress?: components["schemas"]["Egress"];
            first_content_timeout_s?: number | null;
            balance_alert?: number | string | null;
            remark?: string;
            enabled?: boolean;
        };
        /** @enum {string} */
        AccountIssue: "auth_failed" | "no_balance";
        AccountOut: {
            /** Format: uuid */
            id: string;
            name: string;
            provider: string;
            provider_name: string;
            endpoints: {
                [key: string]: string;
            };
            secret_masked: string | null;
            egress: components["schemas"]["Egress"];
            first_content_timeout_s: number | null;
            balance_alert: string | null;
            balance: string | null;
            balance_at: string | null;
            remark: string;
            enabled: boolean;
            status: components["schemas"]["Health"];
            issue: components["schemas"]["IssueOut"] | null;
            cooling_routes: number;
            low_balance: boolean;
            routes: number;
            checked_at: string | null;
            check_error: string;
            created_by: string;
            /** Format: date-time */
            created_at: string;
        };
        AccountTestIn: {
            upstream_model?: string | null;
        };
        AdoptIn: {
            /** Format: uuid */
            market_model_id: string;
            visibility?: components["schemas"]["Visibility"];
        };
        AdoptionOut: {
            /** Format: uuid */
            id: string;
            visibility: components["schemas"]["Visibility"];
            enabled: boolean;
            source: components["schemas"]["AdoptionSource"];
            /** Format: date-time */
            created_at: string;
            limit: components["schemas"]["LimitIO"];
            limit_overridden: boolean;
        };
        AdoptionPatch: {
            visibility?: components["schemas"]["Visibility"] | null;
            enabled?: boolean | null;
        };
        /** @enum {string} */
        AdoptionSource: "OPEN_DEFAULT" | "TENANT" | "OPS_OFFER" | "MIGRATED";
        BlockIn: {
            reason?: string;
        };
        CallOut: {
            /** Format: uuid */
            id: string;
            /** Format: date-time */
            started_at: string;
            model: string;
            key_id: string | null;
            key_kind: string;
            session: string | null;
            entry_format: components["schemas"]["Entry"];
            status: components["schemas"]["CallStatus"];
            error_category: components["schemas"]["ErrorCategory"] | null;
            attempts: {
                [key: string]: unknown;
            }[];
            first_content_ms: number | null;
            duration_ms: number;
            input_tokens: number;
            cache_write_tokens: number;
            cache_hit_tokens: number;
            output_tokens: number;
            estimated: boolean;
            cost: string;
            notes: {
                [key: string]: unknown;
            };
        };
        /** @enum {string} */
        CallStatus: "ok" | "error" | "interrupted";
        CallSummaryOut: {
            group: string;
            label: string;
            calls: number;
            errors: number;
            input: number;
            cache_write: number;
            cache_hit: number;
            output: number;
            cost: string;
        };
        CallsPage: {
            data: components["schemas"]["CallOut"][];
            next_before: string | null;
        };
        CapsIO: {
            interfaces: components["schemas"]["Interface"][];
            vision: boolean;
            tools: boolean;
            thinking: components["schemas"]["ThinkingSupport"];
            context_window: number | null;
            max_output: number | null;
            params: components["schemas"]["ParamSpecIO"][];
            /** @enum {string} */
            history_thinking: "keep" | "strip";
            off_max_effort: components["schemas"]["EffortCap"] | null;
            inline_notes: boolean;
            inline_tools: boolean;
        };
        CapsIOInput: {
            interfaces?: components["schemas"]["Interface"][];
            vision?: boolean;
            tools?: boolean;
            thinking?: components["schemas"]["ThinkingSupport"];
            context_window?: number | null;
            max_output?: number | null;
            params?: components["schemas"]["ParamSpecIOInput"][];
            /** @enum {string} */
            history_thinking?: "keep" | "strip";
            off_max_effort?: components["schemas"]["EffortCap"] | null;
            inline_notes?: boolean;
            inline_tools?: boolean;
        };
        ClientKeyCreate: {
            client_type: string;
            client_code: string;
            name?: string;
        };
        ClientKeyIn: {
            label?: string;
            models?: string[];
            monthly_budget?: number | string | null;
            rpm?: number | null;
            expires_at?: string | null;
            client_type: string;
            client_code: string;
            name?: string;
        };
        /** @description translations：别的语言的名字，{"en-US": {"name": …}}；没有的显示 name。 */
        ClientKeyName: {
            name?: string;
            translations?: {
                [key: string]: {
                    [key: string]: string;
                };
            };
        };
        /** @enum {string} */
        ClientKeyStatus: "pending_models" | "active" | "blocked" | "no_models";
        ClientTypeOut: {
            code: string;
            apps: string[];
            default_public: boolean;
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
        DelistIn: {
            reason?: string;
        };
        /** @enum {string} */
        EffortCap: "low" | "medium" | "high" | "xhigh" | "max";
        /** @enum {string} */
        Egress: "direct" | "proxy";
        /**
         * @description 调用方进的入口：按哪种格式读请求、写回答，线路的账号没有这种格式时能不能转换。
         * @enum {string}
         */
        Entry: "anthropic" | "openai" | "universal";
        /**
         * @description 网关统一的错误类别（设计稿第 9 节）。
         * @enum {string}
         */
        ErrorCategory: "key_invalid" | "model_forbidden" | "beyond_capability" | "format_unsupported" | "bad_request" | "context_length_exceeded" | "key_limit" | "model_busy" | "no_route" | "upstream_error" | "upstream_timeout" | "interrupted";
        /**
         * @description 请求和回答的格式（协议）。
         * @enum {string}
         */
        Format: "anthropic" | "openai" | "google";
        /** @description 一个通用参数：含义固定的那一套（模型登记时只能在它的范围里收窄）。 */
        GenericKeyOut: {
            key: string;
            type: components["schemas"]["ValueType"];
            label: string;
            description: string;
            choices: string[] | null;
            choice_labels: components["schemas"]["Labels"] | null;
            minimum: number | null;
            maximum: number | null;
            placeholder_only: boolean;
        };
        GrantIn: {
            subject_type: components["schemas"]["GrantSubjectType"];
            subject_id: string;
            include_sub?: boolean;
        };
        /** @enum {string} */
        GrantLevel: "READ" | "WRITE" | "OWNER";
        GrantOut: {
            id: string;
            subject_type: components["schemas"]["GrantSubjectType"];
            subject_id: string;
            subject_name: string;
            include_sub: boolean;
            permission: components["schemas"]["GrantLevel"];
        };
        GrantRevokedOut: {
            revoked: string;
            keys_updated: number;
        };
        /** @enum {string} */
        GrantSubjectType: "user" | "dept";
        /** @enum {string} */
        Health: "ok" | "cooling" | "abnormal" | "disabled";
        InstanceJobOut: {
            type: string;
            description: string;
            /**
             * @description instance = 每个实例各跑一份
             * @constant
             */
            scope: "instance";
            /** @description 两轮之间隔多久（秒） */
            every: number;
            /** @description 每轮在 every 上随机加减的秒数 */
            jitter: number;
            running: boolean;
            /** @description 下一轮大约什么时候开始；正在跑时为空 */
            next_fire_at: string | null;
            runs: number;
            failures: number;
            /** @description 连续失败次数，成功一次就清零 */
            consecutive_failures: number;
            last_started_at: string | null;
            last_finished_at: string | null;
            last_duration_s: number | null;
            last_error: string | null;
        };
        InstanceOut: {
            instance: string;
            /**
             * Format: date-time
             * @description 下面的数是什么时候的
             */
            reported_at: string;
            jobs: components["schemas"]["InstanceJobOut"][];
        };
        /**
         * @description 调用方调的是哪个接口；模型登记时勾它支持哪些（登记了才能调，和参数同一条规则）。
         * @enum {string}
         */
        Interface: "chat" | "embedding" | "rerank";
        /** @description 已登记、可调用的全部模型（客户端 Key 还没分配时，编辑器先列它们）。 */
        InternalCatalogOut: {
            models: components["schemas"]["InternalModelOut"][];
        };
        InternalClientKeyOut: {
            client_type: string;
            client_code: string;
            name: string;
            status: components["schemas"]["ClientKeyStatus"];
            key: string | null;
            models: components["schemas"]["InternalModelOut"][];
        };
        InternalModelOut: {
            name: string;
            display_name: string;
            interfaces: components["schemas"]["Interface"][];
            params: components["schemas"]["ParamOut"][];
            provider: string;
            protocol: components["schemas"]["WireProtocol"] | null;
            max_input_tokens: number | null;
            max_output_tokens: number | null;
            supports_vision: boolean;
            capabilities: components["schemas"]["CapsIO"];
            visibility: components["schemas"]["Visibility"];
            source: components["schemas"]["ModelSource"];
            status: components["schemas"]["ModelStatus"];
        };
        IssueOut: {
            kind: components["schemas"]["AccountIssue"];
            /** Format: date-time */
            since: string;
            message: string;
        };
        JobsOut: {
            /** @description 回应这个请求的实例 */
            instance: string;
            /** @description 回应这个请求的实例上的情况 */
            jobs: components["schemas"]["InstanceJobOut"][];
            /** @description 全部实例，含回应这个请求的 */
            instances: components["schemas"]["InstanceOut"][];
        };
        /** @description 管理员给个人 Key 定的上限；空 = 没定。 */
        KeyCapsOut: {
            monthly_budget: string | null;
            rpm: number | null;
            expires_at: string | null;
        };
        KeyIn: {
            label?: string;
            models?: string[];
            monthly_budget?: number | string | null;
            rpm?: number | null;
            expires_at?: string | null;
        };
        KeyModelOut: {
            name: string;
            display_name: string;
            state: components["schemas"]["KeyModelState"];
        };
        /** @enum {string} */
        KeyModelState: "ok" | "disabled" | "revoked" | "missing";
        KeyOut: {
            /** Format: uuid */
            id: string;
            key_type: components["schemas"]["KeyType"];
            label: string;
            name: string;
            user_id: string | null;
            client_type: string | null;
            client_code: string | null;
            models: components["schemas"]["KeyModelOut"][];
            status: components["schemas"]["KeyStatus"];
            block_reason: string;
            masked: string | null;
            monthly_budget: string | null;
            rpm: number | null;
            expires_at: string | null;
            caps: components["schemas"]["KeyCapsOut"] | null;
            spent_this_month: string;
            last_used_at: string | null;
            /** Format: date-time */
            created_at: string;
            rotated_at: string | null;
        };
        KeySecretOut: {
            /** Format: uuid */
            id: string;
            key_type: components["schemas"]["KeyType"];
            label: string;
            name: string;
            user_id: string | null;
            client_type: string | null;
            client_code: string | null;
            models: components["schemas"]["KeyModelOut"][];
            status: components["schemas"]["KeyStatus"];
            block_reason: string;
            masked: string | null;
            monthly_budget: string | null;
            rpm: number | null;
            expires_at: string | null;
            caps: components["schemas"]["KeyCapsOut"] | null;
            spent_this_month: string;
            last_used_at: string | null;
            /** Format: date-time */
            created_at: string;
            rotated_at: string | null;
            secret: string | null;
        };
        /** @enum {string} */
        KeyStatus: "pending" | "active" | "blocked";
        /** @enum {string} */
        KeyType: "user" | "client";
        /** @description 只改传了的字段（显式传 null = 清掉这个限额）。 */
        KeyUpdate: {
            label?: string | null;
            models?: string[] | null;
            monthly_budget?: number | string | null;
            rpm?: number | null;
            expires_at?: string | null;
        };
        KeysPage: {
            data: components["schemas"]["KeyOut"][];
            total: number;
        };
        Labels: {
            [key: string]: string;
        };
        LimitIO: {
            rpm: number | null;
            concurrency: number | null;
        };
        LimitIOInput: {
            rpm?: number | null;
            concurrency?: number | null;
        };
        /** @description 从模型市场添加的模型在本企业的情况。 */
        MarketAdoptionInfo: {
            /** Format: uuid */
            adoption_id: string;
            market_status: components["schemas"]["MarketStatus"];
            delist_reason: string | null;
            adoption_enabled: boolean;
            adoption_source: components["schemas"]["AdoptionSource"];
            rpm: number | null;
            concurrency: number | null;
        };
        /** @description 上架、编辑。name 只在上架时给，之后不能改。 */
        MarketModelIn: {
            name?: string;
            display_name: string;
            description?: string;
            caps?: components["schemas"]["CapsIOInput"] | null;
            price?: components["schemas"]["PriceIOInput"];
            provider: string;
            endpoints: {
                [key: string]: string;
            };
            upstream_model: string;
            secret?: string | null;
            egress?: components["schemas"]["Egress"];
            first_content_timeout_s?: number | null;
            param_style?: string;
            default_adopt?: boolean;
            limit?: components["schemas"]["LimitIOInput"];
        };
        /** @description 企业看到的市场模型：没有上游。 */
        MarketModelOut: {
            /** Format: uuid */
            id: string;
            name: string;
            display_name: string;
            description: string;
            caps: components["schemas"]["CapsIO"];
            price: components["schemas"]["PriceIO"];
            status: components["schemas"]["MarketStatus"];
            status_text: string;
            delist_reason: string | null;
            limit: components["schemas"]["LimitIO"];
            adoption: components["schemas"]["AdoptionOut"] | null;
        };
        /** @description 编辑：只改传了的字段。名字不能改；secret 传空串 = 清掉。 */
        MarketModelPatch: {
            display_name?: string | null;
            description?: string | null;
            caps?: components["schemas"]["CapsIOInput"] | null;
            price?: components["schemas"]["PriceIOInput"] | null;
            provider?: string | null;
            endpoints?: {
                [key: string]: string;
            } | null;
            upstream_model?: string | null;
            secret?: string | null;
            egress?: components["schemas"]["Egress"] | null;
            first_content_timeout_s?: number | null;
            param_style?: string | null;
            default_adopt?: boolean | null;
            limit?: components["schemas"]["LimitIOInput"] | null;
        };
        /** @enum {string} */
        MarketStatus: "listed" | "delisted" | "disabled";
        /** @description 当前用户在模型页面上能做什么。 */
        MeOut: {
            uid: string;
            can_manage: boolean;
            gateway_url: string | null;
        };
        /** @enum {string} */
        ModelAccess: "public" | "granted";
        ModelDeletedOut: {
            deleted: string;
            keys_updated: number;
        };
        ModelIn: {
            display_name?: string;
            visibility?: components["schemas"]["Visibility"];
            description?: string;
            caps?: components["schemas"]["CapsIOInput"] | null;
            price?: components["schemas"]["PriceIOInput"];
            enabled?: boolean;
            routes: components["schemas"]["RouteIn"][];
            name: string;
            grants?: components["schemas"]["GrantIn"][];
        };
        ModelOut: {
            /** Format: uuid */
            id: string;
            name: string;
            display_name: string;
            visibility: components["schemas"]["Visibility"];
            description: string;
            caps: components["schemas"]["CapsIO"];
            price: components["schemas"]["PriceIO"];
            enabled: boolean;
            status: components["schemas"]["ModelStatus"];
            routes: components["schemas"]["RouteOut"][];
            access: components["schemas"]["ModelAccess"] | null;
            grants: components["schemas"]["GrantOut"][] | null;
            keys: number;
            source: components["schemas"]["ModelSource"];
            market: components["schemas"]["MarketAdoptionInfo"] | null;
        };
        /** @enum {string} */
        ModelSource: "own" | "market";
        /** @enum {string} */
        ModelStatus: "available" | "degraded" | "unavailable" | "disabled";
        ModelUpdate: {
            display_name?: string;
            visibility?: components["schemas"]["Visibility"];
            description?: string;
            caps?: components["schemas"]["CapsIOInput"] | null;
            price?: components["schemas"]["PriceIOInput"];
            enabled?: boolean;
            routes: components["schemas"]["RouteIn"][];
        };
        OfferIn: {
            tenants: string[];
        };
        /** @description 提供给了几个企业；skipped：已经添加过的。 */
        OfferedOut: {
            added: number;
            skipped: number;
        };
        /** @description 运营人员看到的：多了上游、开通时默认添加。 */
        OpsMarketModelOut: {
            /** Format: uuid */
            id: string;
            name: string;
            display_name: string;
            description: string;
            caps: components["schemas"]["CapsIO"];
            price: components["schemas"]["PriceIO"];
            status: components["schemas"]["MarketStatus"];
            status_text: string;
            delist_reason: string | null;
            limit: components["schemas"]["LimitIO"];
            adoption: components["schemas"]["AdoptionOut"] | null;
            default_adopt: boolean;
            upstream: components["schemas"]["UpstreamOut"];
            /** Format: date-time */
            created_at: string;
            updated_by: string;
        };
        /** @description 登记模型、加线路时要的：通用参数有哪些、有哪些参数映射可选。 */
        ParamCatalogOut: {
            generic: components["schemas"]["GenericKeyOut"][];
            styles: components["schemas"]["StyleOut"][];
        };
        /** @description 给调用方（Atlas 编辑器）看的参数：不带上游字段和账号。 */
        ParamOut: {
            key: string;
            custom: boolean;
            type: components["schemas"]["ValueType"];
            label: string;
            description: string;
            choices: components["schemas"]["ParamValue"][] | null;
            choice_labels: components["schemas"]["Labels"] | null;
            minimum: number | null;
            maximum: number | null;
            default: components["schemas"]["ParamValue"] | null;
        };
        /**
         * @description 模型登记的一个参数（shared/params.py 的 ParamSpec）。
         *
         *     通用参数只填 key 和要收窄的范围、默认值；自定义参数（custom=true）还要填类型、写到上游请求的
         *     字段（field），可以限定只用于哪些账号的线路。
         */
        ParamSpecIO: {
            key: string;
            custom: boolean;
            type: components["schemas"]["ValueType"];
            choices: components["schemas"]["ParamValue"][];
            minimum: number | null;
            maximum: number | null;
            default: components["schemas"]["ParamValue"] | null;
            label: string;
            description: string;
            field: string;
            accounts: string[];
        };
        /**
         * @description 模型登记的一个参数（shared/params.py 的 ParamSpec）。
         *
         *     通用参数只填 key 和要收窄的范围、默认值；自定义参数（custom=true）还要填类型、写到上游请求的
         *     字段（field），可以限定只用于哪些账号的线路。
         */
        ParamSpecIOInput: {
            key: string;
            custom?: boolean;
            type?: components["schemas"]["ValueType"];
            choices?: components["schemas"]["ParamValue"][];
            minimum?: number | null;
            maximum?: number | null;
            default?: components["schemas"]["ParamValue"] | null;
            label?: string;
            description?: string;
            field?: string;
            accounts?: string[];
        };
        ParamValue: string | number | boolean;
        /** @description 元 / 百万 token。都不填 = 不计费；cache_write 不填 = 按输入价算。 */
        PriceIO: {
            input: string;
            cache_hit: string;
            output: string;
            cache_write: string | null;
        };
        /** @description 元 / 百万 token。都不填 = 不计费；cache_write 不填 = 按输入价算。 */
        PriceIOInput: {
            input?: number | string;
            cache_hit?: number | string;
            output?: number | string;
            cache_write?: number | string | null;
        };
        ProbeOut: {
            ok: boolean;
            steps: components["schemas"]["ProbeStepOut"][];
            upstream_models: string[] | null;
            balance: string | null;
        };
        ProbeStepOut: {
            name: string;
            ok: boolean;
            message: string;
        };
        ProviderOut: {
            code: string;
            name: string;
            formats: components["schemas"]["Format"][];
            endpoints: {
                [key: string]: string;
            };
            can_balance: boolean;
            can_list_models: boolean;
            key_optional: boolean;
            needs_endpoint: boolean;
            overseas: boolean;
            hint: string;
            param_style: string;
        };
        RollbackIn: {
            to_version: number;
            expected_version: number;
        };
        RouteIn: {
            /** Format: uuid */
            account_id: string;
            upstream_model?: string;
            priority?: number;
            weight?: number;
            param_style?: string;
        };
        RouteOut: {
            /** Format: uuid */
            id: string;
            /** Format: uuid */
            account_id: string;
            account_name: string;
            provider: string;
            upstream_model: string;
            priority: number;
            weight: number;
            param_style: string;
            status: components["schemas"]["Health"];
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
        StyleCreate: {
            name: string;
            description?: string;
            base?: string | null;
            templates?: {
                [key: string]: unknown;
            };
            code: string;
        };
        StyleIn: {
            name: string;
            description?: string;
            base?: string | null;
            templates?: {
                [key: string]: unknown;
            };
        };
        StyleOut: {
            code: string;
            name: string;
            description: string;
            base: string | null;
            templates: {
                [key: string]: unknown;
            };
            builtin: boolean;
            updated_at: string | null;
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
        /** @enum {string} */
        ThinkingSupport: "none" | "optional" | "always_on";
        UpstreamOut: {
            provider: string;
            endpoints: {
                [key: string]: string;
            };
            upstream_model: string;
            egress: components["schemas"]["Egress"];
            first_content_timeout_s: number | null;
            param_style: string;
            secret_masked: string | null;
            checked_at: string | null;
            check_error: string;
        };
        /** @enum {string} */
        ValueType: "enum" | "int" | "float" | "bool" | "string";
        /** @enum {string} */
        Visibility: "public" | "private";
        /** @enum {string} */
        WireProtocol: "anthropic" | "openai";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type AccountDraftTest = components['schemas']['AccountDraftTest'];
export type AccountIn = components['schemas']['AccountIn'];
export type AccountIssue = components['schemas']['AccountIssue'];
export type AccountOut = components['schemas']['AccountOut'];
export type AccountTestIn = components['schemas']['AccountTestIn'];
export type AdoptIn = components['schemas']['AdoptIn'];
export type AdoptionOut = components['schemas']['AdoptionOut'];
export type AdoptionPatch = components['schemas']['AdoptionPatch'];
export type AdoptionSource = components['schemas']['AdoptionSource'];
export type BlockIn = components['schemas']['BlockIn'];
export type CallOut = components['schemas']['CallOut'];
export type CallStatus = components['schemas']['CallStatus'];
export type CallSummaryOut = components['schemas']['CallSummaryOut'];
export type CallsPage = components['schemas']['CallsPage'];
export type CapsIO = components['schemas']['CapsIO'];
export type CapsIOInput = components['schemas']['CapsIOInput'];
export type ClientKeyCreate = components['schemas']['ClientKeyCreate'];
export type ClientKeyIn = components['schemas']['ClientKeyIn'];
export type ClientKeyName = components['schemas']['ClientKeyName'];
export type ClientKeyStatus = components['schemas']['ClientKeyStatus'];
export type ClientTypeOut = components['schemas']['ClientTypeOut'];
export type ConfigOut = components['schemas']['ConfigOut'];
export type ConfigRevisionOut = components['schemas']['ConfigRevisionOut'];
export type DelistIn = components['schemas']['DelistIn'];
export type EffortCap = components['schemas']['EffortCap'];
export type Egress = components['schemas']['Egress'];
export type Entry = components['schemas']['Entry'];
export type ErrorCategory = components['schemas']['ErrorCategory'];
export type Format = components['schemas']['Format'];
export type GenericKeyOut = components['schemas']['GenericKeyOut'];
export type GrantIn = components['schemas']['GrantIn'];
export type GrantLevel = components['schemas']['GrantLevel'];
export type GrantOut = components['schemas']['GrantOut'];
export type GrantRevokedOut = components['schemas']['GrantRevokedOut'];
export type GrantSubjectType = components['schemas']['GrantSubjectType'];
export type Health = components['schemas']['Health'];
export type InstanceJobOut = components['schemas']['InstanceJobOut'];
export type InstanceOut = components['schemas']['InstanceOut'];
export type Interface = components['schemas']['Interface'];
export type InternalCatalogOut = components['schemas']['InternalCatalogOut'];
export type InternalClientKeyOut = components['schemas']['InternalClientKeyOut'];
export type InternalModelOut = components['schemas']['InternalModelOut'];
export type IssueOut = components['schemas']['IssueOut'];
export type JobsOut = components['schemas']['JobsOut'];
export type KeyCapsOut = components['schemas']['KeyCapsOut'];
export type KeyIn = components['schemas']['KeyIn'];
export type KeyModelOut = components['schemas']['KeyModelOut'];
export type KeyModelState = components['schemas']['KeyModelState'];
export type KeyOut = components['schemas']['KeyOut'];
export type KeySecretOut = components['schemas']['KeySecretOut'];
export type KeyStatus = components['schemas']['KeyStatus'];
export type KeyType = components['schemas']['KeyType'];
export type KeyUpdate = components['schemas']['KeyUpdate'];
export type KeysPage = components['schemas']['KeysPage'];
export type Labels = components['schemas']['Labels'];
export type LimitIO = components['schemas']['LimitIO'];
export type LimitIOInput = components['schemas']['LimitIOInput'];
export type MarketAdoptionInfo = components['schemas']['MarketAdoptionInfo'];
export type MarketModelIn = components['schemas']['MarketModelIn'];
export type MarketModelOut = components['schemas']['MarketModelOut'];
export type MarketModelPatch = components['schemas']['MarketModelPatch'];
export type MarketStatus = components['schemas']['MarketStatus'];
export type MeOut = components['schemas']['MeOut'];
export type ModelAccess = components['schemas']['ModelAccess'];
export type ModelDeletedOut = components['schemas']['ModelDeletedOut'];
export type ModelIn = components['schemas']['ModelIn'];
export type ModelOut = components['schemas']['ModelOut'];
export type ModelSource = components['schemas']['ModelSource'];
export type ModelStatus = components['schemas']['ModelStatus'];
export type ModelUpdate = components['schemas']['ModelUpdate'];
export type OfferIn = components['schemas']['OfferIn'];
export type OfferedOut = components['schemas']['OfferedOut'];
export type OpsMarketModelOut = components['schemas']['OpsMarketModelOut'];
export type ParamCatalogOut = components['schemas']['ParamCatalogOut'];
export type ParamOut = components['schemas']['ParamOut'];
export type ParamSpecIO = components['schemas']['ParamSpecIO'];
export type ParamSpecIOInput = components['schemas']['ParamSpecIOInput'];
export type ParamValue = components['schemas']['ParamValue'];
export type PriceIO = components['schemas']['PriceIO'];
export type PriceIOInput = components['schemas']['PriceIOInput'];
export type ProbeOut = components['schemas']['ProbeOut'];
export type ProbeStepOut = components['schemas']['ProbeStepOut'];
export type ProviderOut = components['schemas']['ProviderOut'];
export type RollbackIn = components['schemas']['RollbackIn'];
export type RouteIn = components['schemas']['RouteIn'];
export type RouteOut = components['schemas']['RouteOut'];
export type SetIn = components['schemas']['SetIn'];
export type SetupItemOut = components['schemas']['SetupItemOut'];
export type SetupOutcomeOut = components['schemas']['SetupOutcomeOut'];
export type SetupStatus = components['schemas']['SetupStatus'];
export type StyleCreate = components['schemas']['StyleCreate'];
export type StyleIn = components['schemas']['StyleIn'];
export type StyleOut = components['schemas']['StyleOut'];
export type TenantCreatedOut = components['schemas']['TenantCreatedOut'];
export type TenantPurgeOut = components['schemas']['TenantPurgeOut'];
export type ThinkingSupport = components['schemas']['ThinkingSupport'];
export type UpstreamOut = components['schemas']['UpstreamOut'];
export type ValueType = components['schemas']['ValueType'];
export type Visibility = components['schemas']['Visibility'];
export type WireProtocol = components['schemas']['WireProtocol'];
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
